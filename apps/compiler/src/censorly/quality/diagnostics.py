"""Separate dictionary coverage from context selection errors."""

from dataclasses import replace
from ..matching.contextual import sense_groups


def inspect_guess(engine, target, guess):
    all_pos = engine.graph.lookup(target.language,target.lemma)
    groups = sense_groups(engine,target)
    supported = []
    for ident,senses in groups.items():
        evidence = engine.match(guess,replace(target,sense_ids=senses))
        if evidence is not None:
            supported.append({"synset":ident,"kind":evidence.kind,
                              "label":next((r["label"] for r in all_pos if r["synset_id"]==ident),"")})
    return {"target_pos":target.pos,"available_pos":sorted({r["pos"] for r in all_pos}),
            "candidate_synsets":len(groups),"supported_synsets":supported}
