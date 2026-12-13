"""Acceptance of the actual family compiler, not a surrogate graph score."""
from collections import defaultdict
import hashlib
import math

from ..answer_index import factorize, expand_groups
from ..matching import MatchTarget
from ..normalization import normalize
from .publication import artifact_bytes, check_budget
from ..validation import validate_puzzle


def metrics(rows, field="actual"):
    positive = [r for r in rows if r["expected"] is True]
    negative = [r for r in rows if r["expected"] is False]
    return {"cases": len(rows), "positives": len(positive), "positive_hits": sum(r[field] for r in positive),
            "negatives": len(negative), "false_positives": sum(r[field] for r in negative),
            "ambiguous": sum(r["expected"] is None for r in rows)}


def assess_cases(matcher, cases):
    # Evaluate exactly the candidate relation used by compilation, with
    # intentionally uninformative contextual lemma/POS. Never infer WSD.
    rows = []
    grouped = defaultdict(list)
    for case in cases:
        if case.get("language", "ru") == "ru":
            grouped[case["target"]].append(case)
    if not grouped:
        raise ValueError("quality dataset has no Russian cases")
    for target, items in grouped.items():
        candidates = matcher.candidates(MatchTarget("ru", target, "", "X"))
        families = set(matcher.lexicon.families(target))
        for case in items:
            key = normalize(case["guess"])
            shared = families.intersection(matcher.lexicon.families(key))
            evidence = candidates.get(key)
            rows.append({**case, "actual": evidence is not None, "family_only": bool(shared) or key == normalize(target),
                         "evidence": evidence.kind if evidence else None,
                         "shared_family_count": len(shared), "candidate_count": len(candidates)})
    by_category = defaultdict(list)
    for row in rows:
        by_category[row.get("category", "required")].append(row)
    return {"matcher": metrics(rows), "family_only": metrics(rows, "family_only"),
            "categories": {k: metrics(v) for k,v in sorted(by_category.items())},
            "misses": [r for r in rows if r["expected"] is not None and r["actual"] != r["expected"]],
            "fallback_only_hits": [r["id"] for r in rows if r["actual"] and not r["family_only"]],
            "rows": rows}


def accepted(report):
    m = report["matcher"]
    return m["positives"] > 0 and m["negatives"] > 0 and m["positive_hits"] == m["positives"] and m["false_positives"] == 0


def _percentile(values, q):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered)*q)-1)] if ordered else 0


def index_digest(index):
    """Unambiguous UTF-8 framing shared with the Node decoder."""
    digest = hashlib.sha256()
    for key, ids in sorted(index.items()):
        digest.update((key+"\0"+",".join(map(str,sorted(ids)))+"\n").encode("utf-8"))
    return digest.hexdigest()


def assess_artifact(puzzle, schema):
    """No truncation; compare exact equivalent wire formats and actual bytes."""
    validate_puzzle(puzzle, schema)
    index = puzzle["answerIndex"]
    postings = sum(map(len,index.values()))
    by_token = [0]*len(puzzle["tokens"])
    for ids in index.values():
        for ident in ids:
            by_token[ident] += 1
    hidden = [by_token[t["id"]] for t in puzzle["tokens"] if not t["initiallyVisible"]]
    result = {"tokens": len(by_token), "hidden_tokens": len(hidden), "answers": len(index),
              "logical_postings": postings, "index_sha256": index_digest(index),
              "sections": len(puzzle.get("sections",[])),
              "hints": len(puzzle["hintEligibleTokenIds"]),
              "answers_per_hidden_token_p50": _percentile(hidden,.5),
              "answers_per_hidden_token_p95": _percentile(hidden,.95),
              "answers_per_hidden_token_max": max(hidden,default=0),
              "formats": {}}
    wire = {}
    for name in ("expanded","grouped"):
        try:
            candidate = puzzle if name=="expanded" else factorize(puzzle)
            validate_puzzle(candidate,schema)
            if name=="grouped" and expand_groups(candidate["answerGroups"])!=index:
                raise ValueError("grouped artifact differs")
            data = artifact_bytes(candidate,compact=True)
            result["formats"][name]={"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),"sites_ok":False}
            check_budget(data,postings,"sites")
            result["formats"][name]["sites_ok"]=True
            wire[name]=data
        except ValueError as exc:
            result["formats"].setdefault(name,{"sites_ok":False})["error"]=str(exc)
    result["recommended_format"]=min(wire,key=lambda k:len(wire[k])) if wire else None
    return result, wire
