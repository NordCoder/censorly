"""Evaluate the real offline pipeline; report defects instead of hiding them."""

from collections import Counter
from dataclasses import replace
from functools import lru_cache
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from ..disambiguation import ContextResolver, ResolverPolicy, resolve_document
from ..disambiguation.lemma_terms import LemmaTerms
from ..matching import MatchEngine, MatchTarget, MatchingPolicy
from ..morphology import analyze_document, load_pipeline
from ..morphology.english import EnglishMorphology
from ..morphology.russian import RussianMorphology
from ..normalization import normalize
from ..matching.contextual import ContextualMatcher
from .diagnostics import inspect_guess
from .metrics import matching_metrics, wsd_metrics, calibrate, apply_calibration, ratio, calibrate_matching


def read_cases(path: Path):
    rows = json.loads(path.read_text(encoding="utf-8"))
    ids = set()
    for row in rows:
        if row["id"] in ids or row["language"] not in {"ru","en"} or row["split"] not in {"dev","test"}:
            raise ValueError("invalid or duplicate quality case")
        ids.add(row["id"])
    return rows


def focus(doc, row):
    candidates = [t for t in doc.tokens if t.text == row["target"]]
    index = row.get("occurrence",0)
    if not 0 <= index < len(candidates):
        raise ValueError(f"focus token not found: {row['id']}")
    return candidates[index]


def context_for(doc, token, radius=24):
    i = token.id
    window = [t for t in doc.tokens[max(0,i-radius):i+radius+1] if t.sentence_id == token.sentence_id]
    text = "".join((f"[{t.text}]" if t.id == i else t.text) + t.whitespace_after for t in window).strip()
    lemmas = tuple(t.lemma for t in window if t.id != i and t.language == token.language)
    return text, lemmas


def gold_synsets(graph, language, token, anchors):
    # Human-authored synonym anchors are deliberately independent of scores.
    # No anchor in the target's synsets => unmapped (not a correct prediction).
    candidates = graph.lookup(language,token.lemma,token.pos)
    desired = {normalize(a) for a in anchors}
    return sorted({c["synset_id"] for c in candidates if
                   desired & {normalize(m["lemma"]) for m in graph.members(c["synset_id"])}})


def evaluate(graph, cases, language, *, policy=None, encoder=None, cache=None, nlp=None, supplemental_derivations=False, supplemental_synonyms=False, lemmatized_lesk=False):
    rows = [r for r in cases if r["language"] == language]
    if not rows:
        raise ValueError(f"no cases for {language}")
    nlp = nlp if nlp is not None else load_pipeline(language)
    morphology = RussianMorphology() if language == "ru" else EnglishMorphology()
    engine = MatchEngine(graph, policy or MatchingPolicy(), lambda lang,word,pos:
                         morphology.forms(word,pos) if lang == language else (),
                         supplemental_derivations=supplemental_derivations,
                         supplemental_synonyms=supplemental_synonyms)
    contrast = ContextualMatcher(engine)
    terms = LemmaTerms(nlp,language) if lemmatized_lesk else None
    resolver = ContextResolver(graph,encoder=encoder,cache=cache,term_expander=terms)
    lexical_resolver = ContextResolver(graph,term_expander=terms)
    # Force score computation for ambiguous cases in the calibration study.
    ranker = ContextResolver(graph,encoder=encoder,cache=cache,
        policy=ResolverPolicy(lesk_min_hits=10**6,e5_min_score=-1,e5_min_margin=1e-9),term_expander=terms)
    matches, masks, senses, timings = [], [], [], []

    @lru_cache(maxsize=256)
    def analyze(text):
        start = perf_counter()
        doc = analyze_document(text,language,nlp=nlp)
        timings.append(perf_counter()-start)
        return doc

    for row in rows:
        doc = analyze(row["text"])
        token = focus(doc,row)
        target = MatchTarget(language,token.text,token.lemma,token.pos,token.forms,
                             entity_id=row.get("entity"))
        if "mask" in row:
            masks.append({"id":row["id"],"split":row["split"],"expected":row["mask"],
                          "actual":token.masked(),"correct":token.masked()==row["mask"],
                          "pos":token.pos,"lemma":token.lemma})
        if "guess" not in row and "anchors" not in row:
            continue
        context,lemmas = context_for(doc,token)
        resolution = resolver.resolve(target,context,context_lemmas=lemmas)
        base = lexical_resolver.resolve(target,context,context_lemmas=lemmas) if encoder else resolution
        ranked = ranker.resolve(target,context,context_lemmas=lemmas) if encoder and base.method == "abstain" else None
        target = replace(target,sense_ids=resolution.sense_ids)
        if "guess" in row:
            evidence = engine.match(row["guess"],target)
            baseline = engine.match(row["guess"],replace(target,sense_ids=base.sense_ids))
            alternative = contrast.match(row["guess"],target,resolution)
            coverage = inspect_guess(engine,target,row["guess"]) if row["expected"] and evidence is None else None
            e5_top = None
            ranked_scores = sorted((s for s in ranked.scores if s.e5_score is not None),
                                   key=lambda s:(-s.e5_score,s.synset_id)) if ranked else []
            if len(ranked_scores)>=2:
                first,second=ranked_scores[:2]
                top = engine.match(row["guess"],replace(target,sense_ids=first.sense_ids))
                e5_top = {"synset":first.synset_id,"score":first.e5_score,
                          "margin":first.e5_score-second.e5_score,"actual":top is not None}
            matches.append({"id":row["id"],"split":row["split"],"category":row["category"],
                            "guess":row["guess"],"target":token.text,"lemma":token.lemma,
                            "expected":row["expected"],"actual":evidence is not None,
                            "kind":evidence.kind if evidence else None,
                            "wsd":resolution.method,"base_actual":baseline is not None,"e5_top":e5_top,
                            "contrast_actual":alternative is not None,"coverage":coverage})
        if "anchors" in row:
            gold = gold_synsets(graph,language,token,row["anchors"])
            chosen = sorted({c["synset_id"] for c in graph.lookup(language,token.lemma,token.pos)
                             if c["sense_id"] in resolution.sense_ids})
            scores = []
            if encoder:
                ranked = ranked or ranker.resolve(target,context,context_lemmas=lemmas)
                scores = [{"synset":s.synset_id,"score":s.e5_score} for s in ranked.scores
                          if s.e5_score is not None]
            senses.append({"id":row["id"],"split":row["split"],"gold":gold,"chosen":chosen,
                           "method":resolution.method,"scores":scores})

    # A bounded article-shaped performance probe, not a production load test.
    sample = " ".join(dict.fromkeys(r["text"] for r in rows))[:12000]
    start = perf_counter()
    doc = analyze_document(sample,language,nlp=nlp)
    morphology_seconds = perf_counter()-start
    start = perf_counter()
    resolved = resolve_document(doc,resolver)
    context_seconds = perf_counter()-start
    start = perf_counter()
    candidate_count = sum(len(engine.candidates(r.target)) for r in resolved)
    matching_seconds = perf_counter()-start
    fit = calibrate(senses) if encoder else None
    categories = sorted({r["category"] for r in matches})
    return {"language":language,"mode":"lesk+e5" if encoder else "lesk",
            "model":encoder.fingerprint if encoder else None,
            "supplemental_derivations":supplemental_derivations,
            "supplemental_synonyms":supplemental_synonyms,
            "lemmatized_lesk":lemmatized_lesk,
            "matching":matching_metrics(matches),
            "answer_contrast":{s:matching_metrics([dict(r,actual=r["contrast_actual"])
                 for r in matches if s=="all" or r["split"]==s]) for s in ("all","dev","test")},
            "missed_positive_causes":dict(Counter(
                "no_compatible_sense" if not r["coverage"]["candidate_synsets"] else
                "no_permitted_path" if not r["coverage"]["supported_synsets"] else
                "context_rejection" for r in matches if r["coverage"] is not None)),
            "by_split":{s:matching_metrics([r for r in matches if r["split"]==s])
                        for s in ("dev","test")},
            "by_category":{c:matching_metrics([r for r in matches if r["category"]==c])
                           for c in categories},
            "masks":{"count":len(masks),"correct":sum(r["correct"] for r in masks),
                     "accuracy":ratio(sum(r["correct"] for r in masks),len(masks))},
            "wsd":wsd_metrics(senses),"wsd_methods":dict(Counter(r["method"] for r in senses)),
            "calibration":fit,
            "matching_calibration":calibrate_matching(matches) if encoder else None,
            "calibrated_test":apply_calibration(senses,fit["recommended"]) if fit else None,
            "performance":{"tokens":len(doc.tokens),"morphology_s":morphology_seconds,
                           "context_s":context_seconds,"matching_s":matching_seconds,
                           "answer_candidates":candidate_count,
                           "median_sentence_morphology_s":median(timings)},
            "matching_cases":matches,"mask_cases":masks,"wsd_cases":senses}


def summarize(report):
    """Compact CI output; retain per-case failures in the JSON report."""
    return {k:v for k,v in report.items()
            if k not in {"matching_cases","mask_cases","wsd_cases","calibration","matching_calibration"}} | {
        "recommendation":report["calibration"]["recommended"] if report["calibration"] else None,
        "matching_threshold_study":{k:v for k,v in report["matching_calibration"].items() if k!="grid"} if report["matching_calibration"] else None,
        "failed_matches":[{k:r[k] for k in ("id","guess","target","lemma","wsd","expected","actual","e5_top","contrast_actual","coverage")} for r in report["matching_cases"] if r["actual"]!=r["expected"]],
        "failed_masks":[r["id"] for r in report["mask_cases"] if not r["correct"]],
    }
