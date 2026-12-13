"""Run real-source family topology diagnostics; no production artifacts."""
import argparse
import json
from pathlib import Path
import resource
import time

from censorly.lexicon import Lexicon
from censorly.lexicon.family_audit import (FamilyAudit, known_analyses, UDER, MORPHY, ASPECT,
                                           dictionary_probe, paradigm_probe)
from censorly.lexicon.family_candidates import category_neighborhoods, anchored_analyses, ambiguous_morphy_nodes, directed_fork_overlays, guarded_endpoint_families

POLICIES = {
    "uder": ((UDER,), False, False),
    "morphynet": ((MORPHY,), False, False),
    "separate": ((UDER, MORPHY), False, False),
    "unique_alignment": ((UDER, MORPHY), True, False),
    "unique_with_aspect": ((UDER, MORPHY, ASPECT), True, False),
    "guarded_with_aspect": ((UDER, MORPHY, ASPECT), True, True),
}
CONTROL = ("пингвин", "помнить", "полагать", "наука", "учить", "солнце",
           "город", "вода", "лук", "мир", "образ", "страна")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--holdout", type=Path, action="append", default=[])
    args = parser.parse_args()
    if args.output.resolve() in {args.db.resolve(), args.data.resolve(), *(p.resolve() for p in args.holdout)}:
        parser.error("output must be separate")
    started = time.perf_counter()
    cases = json.loads(args.data.read_text(encoding="utf-8"))
    if not cases or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("missing or duplicate diagnostic cases")
    with Lexicon(args.db) as graph:
        audit = FamilyAudit(graph.db)
    for source in (UDER, MORPHY, ASPECT):
        if not audit.by_source[source] or not audit.edge_counts[source]:
            raise ValueError("missing required real source: " + source)
    analyses = known_analyses()
    report = {"version": "family-audit-v1", "sources": audit.provenance,
              "database_bytes": args.db.stat().st_size, "policies": {}}
    report["version"] = "family-audit-v4"
    holdouts = {p.name: [c for c in json.loads(p.read_text(encoding="utf-8"))
                         if c.get("language","ru") == "ru"] for p in args.holdout}
    expanded = anchored_analyses(audit, analyses)
    report["anchored_analyses"] = {w: expanded(w) for w in
        ("пингвин", "пингвиновый", "пингвиновые", "пингвиновыми")}
    print("FAMILY ANCHORED", json.dumps(report["anchored_analyses"], ensure_ascii=False), flush=True)
    report["witnesses"] = {
        guess + " / " + target: {
            source: audit.native_witness(guess, target, analyses, source)
            for source in (UDER, MORPHY)
        } for guess,target in (("вода","водитель"), ("помнить","упоминание"),
                               ("помнить","воспоминания"), ("наука","учёный"),
                               ("полагать","предположение"), ("пингвин","пингвиновый"))
    }
    report["dictionary_probe"] = dictionary_probe(("пингвин","пингвиновый","пингвиновая",
                                                    "пингвиновые","пингвиновыми"))
    report["paradigm_probe"] = paradigm_probe(audit, "пингвин",
                                              ("пингвиновые","пингвиновыми"), analyses)
    for key in ("witnesses","dictionary_probe","paradigm_probe"):
        print("FAMILY EVIDENCE", key, json.dumps(report[key], ensure_ascii=False), flush=True)
    for name, (sources, align, guarded) in POLICIES.items():
        membership, families, stats = audit.build(sources, align=align, guarded=guarded)
        quality = audit.evaluate(cases, analyses, membership)
        stats["controls"] = {
            word: [{"family": family, "size": len(families[family]),
                    "sample": sorted({audit.nodes[i].lemma for i in families[family]})[:35]}
                   for family in sorted(audit.lookup(word, analyses(word), membership))]
            for word in CONTROL
        }
        report["policies"][name] = {"topology": stats, "quality": quality}
        print("FAMILY AUDIT", name, json.dumps({
            **{k: stats[k] for k in ("nodes", "edges", "components", "singletons", "median", "p95", "p99", "max", "seconds", "merge_counts")},
            **{k: v for k, v in quality.items() if k != "cases"},
        }, ensure_ascii=False), flush=True)
        print("FAMILY MISSES", name, json.dumps([
            [r["guess"], r["target"], r["reason"]] for r in quality["cases"]
            if r["expected"] is not None and r["actual"] != r["expected"]
        ], ensure_ascii=False), flush=True)
        print("FAMILY LARGEST", name, json.dumps(stats["largest_components"][:3], ensure_ascii=False), flush=True)
        print("FAMILY CONTROLS", name, json.dumps({
            word: [x["size"] for x in groups] for word, groups in stats["controls"].items()
        }, ensure_ascii=False), flush=True)
        del membership, families
    membership, families, _ = audit.build((UDER, MORPHY))
    multi, overlays, overlay_stats = audit.aspect_overlays(membership, families)
    quality = audit.evaluate(cases, analyses, multi)
    report["policies"]["independent_aspect_overlays"] = {"topology": overlay_stats, "quality": quality}
    print("FAMILY OVERLAYS", json.dumps({
        **overlay_stats, **{k:v for k,v in quality.items() if k != "cases"},
        "misses": [[r["guess"],r["target"],r["reason"]] for r in quality["cases"]
                   if r["expected"] is not None and r["actual"] != r["expected"]],
    }, ensure_ascii=False), flush=True)
    del multi, overlays, membership, families
    experiments = {
        "independent_known": (None, False, analyses),
        "independent_anchored": (None, False, expanded),
        "uder_pair_anchored": ((UDER,), False, expanded),
        "uder_star_anchored": ((UDER,), True, expanded),
        "all_pair_anchored": ((UDER,MORPHY), False, expanded),
        "all_star_anchored": ((UDER,MORPHY), True, expanded),
    }
    experiments["guarded_star_anchored"] = ((UDER,MORPHY),True,expanded)
    experiments["guarded_pair_anchored"] = ((UDER,MORPHY),False,expanded)
    experiments["guarded_star_directed_forks"] = ((UDER,MORPHY),True,expanded)
    for mode in ("none","consensus","any"):
        experiments["endpoints_"+mode]=((UDER,MORPHY),False,expanded)
    # All mismatches get evidence, not just selected illustrative cases.
    # Cache paths once per pair and source across candidate policies.
    witness_cache = {}
    pivots = ambiguous_morphy_nodes(audit)
    for name,(split,star,lookup) in experiments.items():
        tick = time.perf_counter()
        if name.startswith("endpoints_"):
            try:
                multi,families,topology=guarded_endpoint_families(audit,same_pos=name.removeprefix("endpoints_"))
            except ValueError as exc:
                report["policies"][name]={"candidate_error":str(exc)}
                print("FAMILY CANDIDATE ERROR",name,str(exc),flush=True)
                continue
        elif split is None:
            multi, families, topology = audit.build((UDER,MORPHY))
        else:
            multi, families, topology = category_neighborhoods(audit, split_sources=split, star=star,
                                                              guard_homonyms=name.startswith("guarded_"))
        if name=="guarded_star_directed_forks":
            try:
                multi,families,fork_stats=directed_fork_overlays(audit,multi,families)
                topology.update(fork_stats)
            except ValueError as exc:
                # A research candidate cannot suppress the baseline report
                # or silently bypass its bounded resource budget.
                report["policies"][name]={"candidate_error":str(exc)}
                print("FAMILY CANDIDATE ERROR",name,str(exc),flush=True)
                del multi,families
                continue
        quality = audit.evaluate(cases,lookup,multi)
        held = {label:audit.evaluate(items,lookup,multi) for label,items in holdouts.items()}
        topology["experiment_seconds"] = time.perf_counter() - tick
        report["policies"][name] = {"topology":topology,"quality":quality,"holdout":held}
        if name in {"all_star_anchored","guarded_star_anchored","guarded_pair_anchored","guarded_star_directed_forks","endpoints_consensus"}:
            diagnostics=[]
            for label, score in {"required":quality,**held}.items():
                for row in score["cases"]:
                    if row["expected"] is None or row["actual"]==row["expected"]:
                        continue
                    key=(row["guess"],row["target"])
                    if key not in witness_cache:
                        witness_cache[key]={source:audit.native_witness(*key,expanded,source)
                                            for source in (UDER,MORPHY)}
                    paths=witness_cache[key]
                    # Report shortest native path as evidence, not proof
                    # that it is the exact overlay that accepted the pair.
                    diagnostics.append({"dataset":label,"id":row["id"],
                        "guess":key[0],"target":key[1],"expected":row["expected"],"actual":row["actual"],
                        "shared_families":row["shared_families"],
                        "shared_family_sources":[audit.nodes[families[f][0]].source for f in row["shared_families"]],
                        "native_paths":paths,
                        "ambiguous_morphy_pivots":sorted({n[2] for edge in paths[MORPHY] or []
                            for n in (edge["from"],edge["to"]) if audit.ids[n[0],n[1]] in pivots})})
            report["policies"][name]["mismatch_diagnostics"]=diagnostics
            for row in diagnostics:
                print("FAMILY MISMATCH",name,json.dumps(row,ensure_ascii=False),flush=True)
        compact = lambda q: {k:v for k,v in q.items() if k != "cases"}
        print("FAMILY CANDIDATE", name, json.dumps({
            "max":topology["max"], "quality":compact(quality),
            "holdout":{label:compact(q) for label,q in held.items()},
            "misses":[[r["guess"],r["target"],r["reason"]] for r in quality["cases"]
                      if r["expected"] is not None and r["actual"] != r["expected"]],
            "holdout_misses":{label:[[r["guess"],r["target"],r["reason"]] for r in q["cases"]
                              if r["expected"] is not None and r["actual"] != r["expected"]]
                              for label,q in held.items()},
        }, ensure_ascii=False), flush=True)
        del multi, families
    report["seconds"] = time.perf_counter() - started
    report["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("FAMILY RESOURCES", report["seconds"], report["peak_rss_kib"], report["database_bytes"])


if __name__ == "__main__":
    main()
