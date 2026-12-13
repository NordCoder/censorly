"""Lossless private posting dictionary. Never infer new lexical relationships."""
from collections import defaultdict

from .normalization import normalize

MAX_GROUPED_POSTINGS = 1_000_000


def group_index(index):
    """Deduplicate identical token sets, not overlapping word families."""
    groups = defaultdict(list)
    for surface, ids in sorted(index.items()):
        groups[tuple(sorted(ids))].append(surface)
    return [{"surfaces":surfaces,"tokenIds":list(ids)}
            for ids,surfaces in sorted(groups.items())]


def expand_groups(groups):
    """Share posting arrays and bound logical size before expansion."""
    if not isinstance(groups,list) or not 1<=len(groups)<=MAX_GROUPED_POSTINGS:
        raise ValueError("invalid answer groups")
    result = {}
    total = 0
    for group in groups:
        if not isinstance(group,dict) or set(group)!={"surfaces","tokenIds"}:
            raise ValueError("invalid answer group")
        surfaces, ids = group["surfaces"], group["tokenIds"]
        if not isinstance(surfaces,list) or not surfaces or not isinstance(ids,list) or not ids:
            raise ValueError("empty answer group")
        total += len(surfaces)*len(ids)
        if total>MAX_GROUPED_POSTINGS:
            raise ValueError("grouped logical posting limit exceeded")
        if any(type(i) is not int or i<0 for i in ids) or len(set(ids))!=len(ids):
            raise ValueError("invalid grouped token IDs")
        for surface in surfaces:
            if (not isinstance(surface,str) or not surface or len(surface)>512
                    or normalize(surface)!=surface or surface in result):
                raise ValueError("duplicate or invalid grouped answer")
            result[surface]=ids
    return result


def factorize(puzzle):
    if puzzle.get("schemaVersion")!=1 or "answerGroups" in puzzle:
        raise ValueError("factorization requires v1 puzzle")
    groups=group_index(puzzle["answerIndex"])
    expanded=expand_groups(groups)
    if expanded!={key:sorted(ids) for key,ids in puzzle["answerIndex"].items()}:
        raise ValueError("factorization changed answer relation")
    return {**{k:v for k,v in puzzle.items() if k!="answerIndex"},
            "schemaVersion":2,"answerGroups":groups}
