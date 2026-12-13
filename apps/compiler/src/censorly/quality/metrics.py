"""Transparent metrics: undefined denominators are null, not perfect scores."""

from collections import Counter


def ratio(a, b):
    return a / b if b else None


def matching_metrics(rows):
    counts = Counter(("tp" if r["actual"] else "fn") if r["expected"]
                     else ("fp" if r["actual"] else "tn") for r in rows)
    tp, tn, fp, fn = (counts[k] for k in ("tp", "tn", "fp", "fn"))
    return {"count": len(rows), "tp": tp, "tn": tn, "fp": fp, "fn": fn,
            "precision": ratio(tp,tp+fp), "recall": ratio(tp,tp+fn),
            "f1": ratio(2*tp,2*tp+fp+fn), "false_positive_rate": ratio(fp,fp+tn),
            "accuracy": ratio(tp+tn,len(rows))}


def wsd_metrics(rows):
    evaluated = [r for r in rows if r["gold"]]
    selected = [r for r in evaluated if r["chosen"]]
    correct = sum(set(r["chosen"]) <= set(r["gold"]) for r in selected)
    return {"count": len(rows), "gold_available": len(evaluated),
            "unmapped_gold": len(rows)-len(evaluated), "selected": len(selected),
            "correct": correct, "wrong": len(selected)-correct,
            "coverage": ratio(len(selected),len(evaluated)),
            "precision": ratio(correct,len(selected)),
            "accuracy_with_abstention": ratio(correct,len(evaluated))}


def calibrate(rows, *, minimum_precision=0.90):
    # Only development examples. Candidate ordering is immutable; adjust
    # thresholds over saved scores, without recomputing model vectors.
    evaluated = [r for r in rows if r["gold"] and r["split"] == "dev"
                 and len(r["scores"]) >= 2]
    candidates = []
    for score in (0.65,0.70,0.75,0.80,0.85,0.90):
        for margin in (0.005,0.01,0.015,0.025,0.035,0.05,0.07):
            predictions = []
            for row in evaluated:
                first, second = sorted(row["scores"],
                    key=lambda s: (-s["score"],s["synset"]))[:2]
                chosen = [first["synset"]] if first["score"] >= score and (
                    first["score"]-second["score"] >= margin) else []
                predictions.append(dict(row,chosen=chosen))
            metric = wsd_metrics(predictions)
            candidates.append({"min_score":score,"min_margin":margin,**metric})
    eligible = [r for r in candidates if r["selected"] >= 3 and
                r["precision"] is not None and r["precision"] >= minimum_precision]
    best = max(eligible,key=lambda r:(r["coverage"],r["precision"],r["min_margin"],r["min_score"])) if eligible else None
    return {"development_cases":len(evaluated),"minimum_precision":minimum_precision,
            "recommended":best,"grid":candidates}


def apply_calibration(rows, selected):
    if not selected:
        return None
    predictions = []
    for row in rows:
        if row["split"] != "test" or not row["gold"] or len(row["scores"]) < 2:
            continue
        first,second = sorted(row["scores"],key=lambda s:(-s["score"],s["synset"]))[:2]
        chosen = [first["synset"]] if first["score"] >= selected["min_score"] and (
            first["score"]-second["score"] >= selected["min_margin"]) else []
        predictions.append(dict(row,chosen=chosen))
    return wsd_metrics(predictions)


def replay_matching(rows, score, margin):
    result = []
    activated = 0
    for row in rows:
        top = row.get("e5_top")
        active = top is not None and top["score"] >= score and top["margin"] >= margin
        activated += int(active)
        result.append(dict(row,actual=top["actual"] if active else row["base_actual"]))
    return matching_metrics(result) | {"activated":activated}


def calibrate_matching(rows):
    dev = [r for r in rows if r["split"]=="dev"]
    test = [r for r in rows if r["split"]=="test"]
    baseline = matching_metrics([dict(r,actual=r["base_actual"]) for r in dev])
    grid = []
    for score in (0.65,0.70,0.75,0.80,0.85,0.90):
        for margin in (0.005,0.01,0.015,0.025,0.035,0.05,0.07):
            m = replay_matching(dev,score,margin)
            grid.append({"min_score":score,"min_margin":margin,**m})
    eligible = [r for r in grid if r["activated"]>=3 and r["fp"]==0 and
                r["tp"]>baseline["tp"]]
    best = max(eligible,key=lambda r:(r["tp"],r["min_margin"],r["min_score"])) if eligible else None
    return {"baseline_dev":baseline,"recommended":best,"grid":grid,
            "heldout":replay_matching(test,best["min_score"],best["min_margin"]) if best else None,
            "baseline_test":matching_metrics([dict(r,actual=r["base_actual"]) for r in test])}
