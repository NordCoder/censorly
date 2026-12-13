"""Research-only static versus lazy article matcher. No production imports."""
from collections import defaultdict, OrderedDict, Counter
from dataclasses import dataclass
from functools import lru_cache
import json
import re

from ..normalization import normalize
from ..matching import MatchTarget
from ..disambiguation.embeddings import cosine
from ..lexicon.rc5_neural import known_lemmas, parse_roots

ROOT_MIN=.70
GLOSS_MIN=.86
GRAPH_MIN=.78
SENSE_MARGIN=.025
POLICY="rc6-hybrid-v1"

@dataclass(frozen=True)
class Sense:
    record:int
    text:str
    links:frozenset
    vector:tuple

@dataclass(frozen=True)
class LexicalProfile:
    word:str
    keys:frozenset
    roots:tuple
    senses:tuple
    known:bool

@dataclass(frozen=True)
class Target:
    word:str
    context:str
    profile:LexicalProfile
    selected:int|None

@dataclass(frozen=True)
class Decision:
    accepted:bool
    reason:str

def context_choice(senses,vector):
    if len(senses)==1:
        return 0
    if not senses or vector is None:
        return None
    ranked=sorted(((cosine(s.vector,vector),i) for i,s in enumerate(senses)),reverse=True)
    return ranked[0][1] if ranked[0][0]-ranked[1][0]>=SENSE_MARGIN else None

def common_root(a,b):
    return max((min(x,y) for root,x in a.roots for other,y in b.roots if root==other),default=0.)

def relation(guess,target,*,exact=False,inflection=False,graph=False):
    """Fixed policy: uncertain sense evidence cannot override exact/inflection."""
    if exact:
        return Decision(True,"exact")
    if inflection:
        return Decision(True,"inflection")
    root=common_root(guess,target.profile)
    if not graph and root<ROOT_MIN:
        return Decision(False,"no_candidate")
    left,right=guess.senses,target.profile.senses
    if not left or not right:
        return Decision(graph,"graph_missing_gloss" if graph else "root_missing_gloss")
    # Links are per dictionary record and act only as a comparative bonus.
    # A record may contain multiple glosses, so do not equate it with a sense.
    scores=[]
    for sense in right:
        sim=max(cosine(s.vector,sense.vector) for s in left)
        link=bool(sense.links & guess.keys or any(
            s.links & target.profile.keys for s in left))
        scores.append((sim,sim+(.05 if link else 0.)))
    selected=target.selected
    if selected is not None:
        current=scores[selected]
        alternative=max((v[1] for i,v in enumerate(scores) if i!=selected),default=current[1])
        if alternative-current[1]>=SENSE_MARGIN:
            return Decision(False,"context_sense_veto")
        similarity=current[0]
    else:
        similarity=max(v[0] for v in scores)
    if graph:
        return Decision(similarity>=GRAPH_MIN,"graph_gloss" if similarity>=GRAPH_MIN else "graph_gloss_veto")
    return Decision(similarity>=GLOSS_MIN,"root_gloss" if similarity>=GLOSS_MIN else "root_gloss_veto")

class Profiles:
    """Immutable lexical evidence + bounded caches, isolated per model instance."""
    def __init__(self,morph,store,segmenter,encoder):
        self.morph=morph
        self.store=store
        self.segmenter=segmenter
        self.encoder=encoder
        self.vectors=OrderedDict()
        self.stats=Counter()

    @lru_cache(maxsize=16384)
    def segmentation(self,word):
        if not re.fullmatch(r"[а-яё]{2,64}",word):
            return ()
        self.stats["segmentation_calls"]+=1
        result=self.segmenter.predict(word)
        if not result:
            return ()
        if len(result)!=1 or result[0].get("model")!="slovorez-flash":
            raise ValueError("unexpected Slovorez response")
        return tuple(parse_roots(result[0],word))

    @lru_cache(maxsize=16384)
    def describe(self,word):
        lemmas=known_lemmas(self.morph.analyzer,word)
        # OOV uses the actual surface, not a speculative normal form.
        spellings=lemmas or (word.lower(),)
        keys=frozenset({normalize(word),*(normalize(w) for w in spellings)})
        roots=defaultdict(float)
        for lemma in spellings:
            for root,conf in self.segmentation(lemma):
                roots[root]=max(roots[root],conf)
        glosses=[]
        seen=set()
        records=set()
        for key in sorted(keys):
            # Headword only. Form-of entries are not semantic definitions.
            entries=self.store.db.execute(
                "SELECT id,data FROM entries WHERE lookup=? ORDER BY id",(key,))
            for rec in entries:
                if rec["id"] in records:
                    continue
                records.add(rec["id"])
                data=json.loads(rec["data"])
                links=frozenset(r["lookup"] for r in self.store.links(rec["id"])
                                if r["kind"] in ("related","derived"))
                for sense in data.get("senses",[]):
                    if sense.get("form_of"):
                        continue
                    for gloss in sense.get("glosses",[]):
                        if not isinstance(gloss,str):
                            continue
                        text=" ".join(gloss.split())[:600]
                        if len(text)<8 or (rec["id"],text) in seen:
                            continue
                        seen.add((rec["id"],text))
                        glosses.append((rec["id"],text,links))
                        if len(glosses)>=8:
                            self.stats["gloss_cap"]+=1
                            return keys,tuple(sorted(roots.items())),tuple(glosses),bool(lemmas)
        return keys,tuple(sorted(roots.items())),tuple(glosses),bool(lemmas)

    def prime_vectors(self,texts):
        missing=sorted(set(texts)-self.vectors.keys())
        for offset in range(0,len(missing),256):
            batch=missing[offset:offset+256]
            self.stats["encoder_batches"]+=1
            self.stats["encoded_texts"]+=len(batch)
            for text,vector in zip(batch,self.encoder.encode(batch,role="passage"),strict=True):
                self.vectors[text]=vector
                self.vectors.move_to_end(text)
                while len(self.vectors)>32768:
                    self.vectors.popitem(last=False)

    def vector(self,text):
        if text not in self.vectors:
            self.prime_vectors([text])
        self.vectors.move_to_end(text)
        return self.vectors[text]

    @lru_cache(maxsize=16384)
    def profile(self,word):
        keys,roots,glosses,known=self.describe(word)
        self.prime_vectors(g[1] for g in glosses)
        senses=tuple(Sense(record,text,links,self.vector(text)) for record,text,links in glosses)
        return LexicalProfile(word,keys,roots,senses,known)

    @staticmethod
    def mask(word,context):
        return re.sub(r"(?<!\w)"+re.escape(word)+r"(?!\w)","[MASK]",context,flags=re.IGNORECASE).strip()

    def prepare(self,items):
        unique=sorted(set(items))
        # Batch target glosses/context; guess embeddings remain lazy.
        for offset in range(0,len(unique),256):
            chunk=unique[offset:offset+256]
            texts=[]
            for word,context in chunk:
                texts.extend(g[1] for g in self.describe(word)[2])
                if context:
                    texts.append(self.mask(word,context))
            self.prime_vectors(texts)
        return {key:self.target(*key) for key in unique}

    @lru_cache(maxsize=16384)
    def target(self,word,context):
        p=self.profile(word)
        masked=self.mask(word,context)
        vector=self.vector(masked) if masked and len(p.senses)>1 else None
        return Target(word,context,p,context_choice(p.senses,vector))

class StaticIndex:
    def __init__(self,items,matcher):
        self.postings=defaultdict(list)
        self.size=len(items)
        by_word=defaultdict(list)
        for pos,(word,_) in enumerate(items):
            by_word[word].append(pos)
        for word,positions in sorted(by_word.items()):
            answers=matcher.candidates(MatchTarget("ru",word,"","X"))
            for answer in answers:
                self.postings[answer].extend(positions)
        self.postings={k:tuple(sorted(v)) for k,v in self.postings.items()}
        self.stats=Counter()
    def query(self,word):
        self.stats["queries"]+=1
        return self.postings.get(normalize(word),())
    def storage(self):
        return {"keys":len(self.postings),"postings":sum(map(len,self.postings.values())),
                "json_bytes":len(json.dumps(self.postings,ensure_ascii=False,separators=(",",":")).encode())}

class HybridMatcher:
    def __init__(self,lexicon,morph,profiles):
        self.lexicon=lexicon
        self.morph=morph
        self.profiles=profiles
        self.stats=Counter()

    @lru_cache(maxsize=512)
    def neighbors(self,word):
        # RC4 relation is symmetric at the surface-family layer. The
        # asymmetric known-form fallback is handled from target separately.
        self.stats["graph_queries"]+=1
        return frozenset(self.lexicon.family_surfaces(normalize(word)))

    @lru_cache(maxsize=16384)
    def forms(self,word):
        return frozenset(normalize(w) for w in self.morph.known_surface_forms(word))

    def pair(self,guess,target):
        key=normalize(guess)
        if key==normalize(target.word):
            return Decision(True,"exact")
        if key in self.forms(target.word):
            return Decision(True,"inflection")
        graph=normalize(target.word) in self.neighbors(guess)
        return relation(self.profiles.profile(guess),target,graph=graph)

class HybridIndex:
    """No full answer expansion during preparation; candidates at request."""
    def __init__(self,items,matcher):
        self.matcher=matcher
        self.stats=Counter()
        self.items=tuple(items)
        self.targets=matcher.profiles.prepare(items)
        self.exact=defaultdict(set)
        self.forms=defaultdict(set)
        self.roots=defaultdict(set)
        self.positions=defaultdict(list)
        for i,key in enumerate(items):
            self.positions[key].append(i)
        for key,target in self.targets.items():
            self.exact[normalize(target.word)].add(key)
            for f in matcher.forms(target.word):
                self.forms[f].add(key)
            for root,confidence in target.profile.roots:
                if confidence>=ROOT_MIN:
                    self.roots[root].add(key)
        self.query_cached=lru_cache(maxsize=2048)(self._query)
    def query(self,word):
        self.stats["queries"]+=1
        return self.query_cached(word.lower())
    def _query(self,word):
        self.stats["cache_misses"]+=1
        key=normalize(word)
        accepted=set(self.exact.get(key,())) | set(self.forms.get(key,()))
        guess=self.matcher.profiles.profile(word)
        graph=set()
        neighbors=self.matcher.neighbors(word)
        # Iterate the smaller side; never create a full answer index.
        for surface in self.exact.keys() & neighbors:
            graph.update(self.exact[surface])
        candidates=set(graph)
        for root,confidence in guess.roots:
            if confidence>=ROOT_MIN:
                candidates.update(self.roots.get(root,()))
        candidates-=accepted
        self.stats["validated_candidates"]+=len(candidates)
        for target_key in sorted(candidates):
            decision=relation(guess,self.targets[target_key],graph=target_key in graph)
            self.stats[decision.reason]+=1
            if decision.accepted:
                accepted.add(target_key)
        return tuple(sorted(i for k in accepted for i in self.positions[k]))
    def storage(self):
        # A compact serializable article index proxy, counting vector payload
        # separately at float32. Not a wire protocol or actual disk format.
        value={"items":self.items,"targets":[[w,c,t.selected,t.profile.roots,
                    [[s.record,sorted(s.links)] for s in t.profile.senses]]
                    for (w,c),t in sorted(self.targets.items())],
               "forms":{k:sorted(v) for k,v in self.forms.items()},
               "roots":{k:sorted(v) for k,v in self.roots.items()},
               "exact":{k:sorted(v) for k,v in self.exact.items()}}
        vectors={s.text:s.vector for t in self.targets.values() for s in t.profile.senses}
        return {"keys":len(self.forms)+len(self.roots)+len(self.exact),
                "postings":sum(map(len,self.forms.values()))+sum(map(len,self.roots.values()))+sum(map(len,self.exact.values())),
                "json_bytes":len(json.dumps(value,ensure_ascii=False,separators=(",",":")).encode()),
                "vector_float32_bytes":sum(len(v)*4 for v in vectors.values())}
