"""Compile private artifacts with explicit lexical matching policies."""

from collections import Counter,defaultdict
from dataclasses import dataclass,replace,asdict
from pathlib import Path
import hashlib
import json

from .. import __version__
from ..articles import Article
from ..disambiguation import resolve_document
from ..matching import MatchTarget
from ..matching import word_families
from ..matching.derivational import VERSION as DERIVATION_VERSION
from ..lexicon.wordformation import UDER,ASPECT,morph_source
from ..matching.contextual import ContextualMatcher
from ..morphology import analyze_document,VisibilityPolicy
from ..normalization import normalize
from ..validation import validate_puzzle
from .entities import alias_postings


@dataclass(frozen=True)
class CompileOptions:
    min_body_tokens: int = 20
    max_tokens: int = 5000
    max_postings: int = 1000000
    answer_contrast: bool = False
    entity_aliases: bool = True
    show_endings: bool = True
    show_postfixes: bool = True

    def __post_init__(self):
        if not 1<=self.min_body_tokens<self.max_tokens<=10000 or not 1<=self.max_postings<=5000000:
            raise ValueError("invalid compile limits")


def compile_article(article: Article, graph, engine, resolver, schema: dict, *,
                    options=None,nlp=None,slovorez_path: Path|None=None,analyzer=analyze_document,
                    derivation_matcher=None,family_matcher=None,russian_morphology=None):
    options=options or CompileOptions()
    if derivation_matcher is not None and family_matcher is not None:
        raise ValueError("choose exactly one native matcher")
    native_matcher=family_matcher if family_matcher is not None else derivation_matcher
    if native_matcher is not None:
        native_matcher.require_language(article.language)
        if options.answer_contrast:
            raise ValueError("answer contrast is unavailable in native mode")
    visibility=VisibilityPolicy(show_endings=options.show_endings,show_postfixes=options.show_postfixes)
    kw=dict(policy=visibility,nlp=nlp,slovorez_path=slovorez_path)
    if family_matcher is not None:
        kw["generate_forms"]=False
        if russian_morphology is not None:
            kw["russian_morphology"]=russian_morphology

    def family_answers(token):
        if token.language!=article.language:
            return (normalize(token.text),)
        target=MatchTarget(token.language,token.text,token.lemma,token.pos,token.forms)
        return tuple(family_matcher.candidates(target))

    title=analyzer(article.title,article.language,**(kw | {"policy":replace(visibility,show_generic_modifiers=False)}))
    if family_matcher is not None:
        # Exact set of answers to hidden title tokens; do not seed families
        # through a guessed lemma or an answer that belongs to another family.
        title_answers={t.id:family_answers(t) for t in title.tokens if not t.initially_visible}
        protected=frozenset(v for answers in title_answers.values() for v in answers)
    else:
        protected=frozenset(normalize(v) for t in title.tokens if not t.initially_visible
                            for v in (t.text,t.lemma,*t.forms) if v)
    body=analyzer(article.body,article.language,**(kw | {"policy":replace(visibility,force_hidden=protected)}))
    def protect_body(token):
        if not token.initially_visible:
            return token
        if normalize(token.text) in protected:
            return replace(token,initially_visible=False,visible_ranges=(),ending_source="none")
        if family_matcher is not None and protected.intersection(family_answers(token)):
            return replace(token,initially_visible=False,visible_ranges=(),ending_source="none")
        return token
    # Also enforce the invariant for injected/custom analyzers and check
    # direct answer-set intersections even when the visible surface itself
    # is not an accepted title answer (overlapping, nontransitive families).
    body=replace(body,tokens=tuple(protect_body(t) for t in body.tokens))
    if title.reconstruct()!=article.title or body.reconstruct()!=article.body:
        raise ValueError("morphological analysis changed article text")
    if not title.tokens or len(body.tokens)<options.min_body_tokens:
        raise ValueError("article body too short")
    count=len(title.tokens)
    if count+len(body.tokens)>options.max_tokens:
        raise ValueError("article exceeds token limit")
    if all(t.initially_visible for t in title.tokens):
        raise ValueError("title contains no hidden token")
    if not any(not t.initially_visible for t in body.tokens):
        raise ValueError("article body contains no hidden token")
    # Title context is intentionally title-only.
    contrast=ContextualMatcher(engine) if options.answer_contrast else None
    index=defaultdict(set)
    methods=Counter()
    postings=0
    def add(guess,ident):
        nonlocal postings
        key=normalize(guess)
        if not key:
            return
        if ident not in index[key]:
            index[key].add(ident)
            postings+=1
            if postings>options.max_postings:
                raise ValueError("answer index exceeds posting limit")

    for document,offset in ((title,0),(body,count)):
        resolved={} if native_matcher is not None else {r.token_id:r for r in resolve_document(document,resolver)}
        for token in document.tokens:
            if token.initially_visible:
                continue
            add(token.text,token.id+offset)
            if token.language!=article.language:
                methods["foreign_exact"]+=1
                continue
            if native_matcher is not None:
                if family_matcher is not None:
                    candidates=title_answers[token.id] if offset==0 else family_answers(token)
                else:
                    target=MatchTarget(token.language,token.text,token.lemma,token.pos,token.forms)
                    candidates=native_matcher.candidates(target)
                methods["family_only" if family_matcher is not None else "derivation_only"]+=1
                for guess in candidates:
                    add(guess,token.id+offset)
                continue
            item=resolved.get(token.id)
            if item is None:
                methods["exact_only"]+=1
                continue
            methods[item.resolution.method]+=1
            candidates=(contrast.candidates(item.target,item.resolution)
                        if contrast else engine.candidates(item.target))
            for guess in candidates:
                add(guess,token.id+offset)
    title_tokens=list(title.tokens)
    title_tokens[-1]=replace(title_tokens[-1],whitespace_after="\n\n")
    tokens=title_tokens+[replace(t,id=t.id+count) for t in body.tokens]
    sections=[]
    for heading in article.headings:
        members=[t for t in body.tokens if t.start<heading["end"] and t.end>heading["start"]]
        if not members or members[0].start!=heading["start"] or members[-1].end!=heading["end"]:
            raise ValueError("heading does not align with token boundaries")
        sections.append({"startTokenId":members[0].id+count,"endTokenId":members[-1].id+count+1,"level":heading["level"]})
    if options.entity_aliases and native_matcher is None:
        for guess,ids in alias_postings(graph,tokens,article.language,count).items():
            for ident in ids:
                add(guess,ident)
    # No leading whitespace in Article; token texts and gaps are lossless.
    if "".join(t.text+t.whitespace_after for t in tokens)!=article.title+"\n\n"+article.body:
        raise ValueError("artifact reconstruction mismatch")
    # Record only data actually consulted in the native mode. Do not scan
    # millions of semantic rows or create a semantic engine just for metadata.
    sources=(family_matcher.lexicon.lexical_sources() if family_matcher is not None else
             [dict(row) for row in graph.db.execute(
                 "SELECT id,version,license,sha256,language FROM sources ORDER BY id")])
    if family_matcher is not None:
        meta=family_matcher.lexicon.metadata
        policy_data={"version":meta["policy"],"lexiconFingerprint":meta["fingerprint"],
                     "native_sources":sorted(s["id"] for s in sources),
                     "synonyms":False,"manual_pairs":False,"entity_aliases":False,
                     "known_inflection_fallback":family_matcher.known_forms is not None}
    elif derivation_matcher is not None:
        sources=[{k:v for k,v in row.items() if k!="language"} for row in sources
                 if row["language"]==article.language and row["id"] in ({UDER,ASPECT,morph_source("ru")} if article.language=="ru" else {morph_source("en")})]
        policy_data={"version":DERIVATION_VERSION,"max_depth":derivation_matcher.max_depth,
                     "native_sources":sorted(s["id"] for s in sources),
                     "synonyms":False,"manual_pairs":False,"entity_aliases":False}
    else:
        sources=[{k:v for k,v in row.items() if k!="language"} for row in sources]
        policy_data={"version":engine.policy.version,"direct":sorted(engine.policy.direct),
                     "composite":sorted(engine.policy.composite),
                     "overrides":[asdict(o) for o in engine.policy.overrides],
                     "reviewed_derivations":engine.policy.reviewed_derivations,
                     "derivation_agreement":engine.policy.derivation_agreement,
                     "reviewed_families":(word_families.REVISION,word_families.PAIRS) if engine.policy.reviewed_derivations else None}
    policy_data["visibilityVersion"]="family-answer-protection-v1" if family_matcher is not None else "closed-class-v3"
    policy_hash=hashlib.sha256(json.dumps(policy_data,ensure_ascii=False,sort_keys=True,
                                          separators=(",",":")).encode()).hexdigest()
    matching_options={"matchingMode":"semantic-legacy"}
    if family_matcher is not None:
        matching_options={"matchingMode":"family","lexiconFingerprint":meta["fingerprint"],
                          "entity_aliases":False,"knownInflectionFallback":family_matcher.known_forms is not None,
                          "visibilityVersion":"family-answer-protection-v1","tokenFormGeneration":False}
    elif derivation_matcher is not None:
        matching_options={"matchingMode":"derivation","derivationDepth":derivation_matcher.max_depth,
                          "entity_aliases":False}
    hint_ids={t.id for t in tokens[count:] if not t.initially_visible}
    if family_matcher is not None:
        # A hint must not reveal a token that shares any accepted guess with a
        # hidden title token. Direct intersection only, no transitive closure.
        hidden_title={t.id for t in title_tokens if not t.initially_visible}
        for ids in index.values():
            if ids & hidden_title:
                hint_ids.difference_update(ids)
    artifact={
        "schemaVersion":1,"engineVersion":__version__,"language":article.language,
        "source":article.source(),"titleTokenIds":list(range(count)),
        "tokens":[t.artifact_fields() for t in tokens],
        "answerIndex":{k:sorted(v) for k,v in sorted(index.items())},
        "hintEligibleTokenIds":sorted(hint_ids),
        "compilation":{"sourceTextSha256":article.text_hash,
                       "policyVersion":policy_data["version"],
                       "policySha256":policy_hash,
                       "models":title.models|body.models,
                       "lexicalSources":sources,
                       "contextModel":resolver.encoder.fingerprint if native_matcher is None and resolver is not None and resolver.encoder else None,
                       "options":asdict(options) | matching_options,
                       "resolutionCounts":dict(sorted(methods.items()))},
    }
    if sections:
        artifact["sections"]=sections
    validate_puzzle(artifact,schema)
    return artifact
