"""Research-only neural evidence and conservative policy grid."""
from collections import defaultdict
from functools import lru_cache
import math

from ..normalization import normalize
from ..disambiguation.embeddings import cosine

SEMANTIC_THRESHOLDS=(.65,.70,.75,.80,.85,.90)
ROOT_THRESHOLDS=(0.,.70,.85)

def parse_roots(record,word):
    """Check that the model output covers the exact lemma, not a prefix."""
    if normalize(record["word"])!=normalize(word):
        raise ValueError("unexpected Slovorez word")
    parts=record["morphemes"]
    if not parts or any(len(p)!=3 for p in parts):
        raise ValueError("unexpected Slovorez morpheme structure")
    if normalize("".join(p[0] for p in parts))!=normalize(word):
        raise ValueError("segmentation does not reconstruct word")
    roots=[]
    for text,kind,score in parts:
        score=float(score)
        if not math.isfinite(score) or not 0<=score<=1:
            raise ValueError("invalid morpheme confidence")
        if kind=="ROOT" and normalize(text):
            roots.append((normalize(text),score))
    return roots

def known_lemmas(analyzer,word):
    """Retain all known dictionary analyses, not predicted unknown stems."""
    parses=[p for spelling in {word.lower(),normalize(word)}
            for p in analyzer.parse(spelling) if p.is_known]
    return tuple(sorted({normalize(p.normal_form) for p in parses if normalize(p.normal_form)}))

def pair_features(left,right,roots,vectors):
    left,right=tuple(left),tuple(right)
    lroots=defaultdict(float)
    rroots=defaultdict(float)
    for words,dst in ((left,lroots),(right,rroots)):
        for word in words:
            for root,score in roots.get(word,()):
                dst[root]=max(dst[root],score)
    common=lroots.keys() & rroots.keys()
    root_score=max((min(lroots[x],rroots[x]) for x in common),default=None)
    similarities=[cosine(vectors[a],vectors[b]) for a in left for b in right
                  if a in vectors and b in vectors]
    return {"root_score":root_score,"semantic":max(similarities,default=None),
            "semantic_min":min(similarities,default=None),
            "left_analyses":len(left),"right_analyses":len(right),
            "root_covered":bool(lroots and rroots),"semantic_covered":bool(similarities)}

def predict(row,baseline,semantic=.80,root=.70):
    p=row["predictions"]
    f=row["neural"]
    k=p["known_only"]
    base=p[baseline]
    graph=p["derivbase_tree"] or p["derinet_direct"] or p["morphynet_direct"]
    pool=base or graph or k
    direct=p["derinet_direct"] or p["morphynet_direct"]
    rooted=f["root_score"] is not None and f["root_score"]>=root
    sem=f["semantic"] is not None and f["semantic"]>=semantic
    return {
        "baseline":base,
        "known_only":k,
        "candidate_pool":pool,
        "base_plus_direct":base or direct,
        "root_only":k or rooted,
        "semantic_only":k or sem,
        "pool_root":k or (pool and rooted),
        "pool_semantic":k or (pool and sem),
        "pool_both":k or (pool and rooted and sem),
        "pool_either":k or (pool and (rooted or sem)),
        "pool_direct_or_both":k or direct or (pool and rooted and sem),
        "base_add_root":base or k or (graph and rooted),
        "base_add_semantic":base or k or (graph and sem),
        "base_add_both":base or k or (graph and rooted and sem),
        "base_add_direct_or_both":base or k or direct or (graph and rooted and sem),
        "base_add_root_semantic_outside_graph":base or k or (rooted and sem),
    }

def confusion(rows,pred):
    tp=fp=tn=fn=optional=optional_hits=0
    for row,value in zip(rows,pred,strict=True):
        expected=row["expected"]
        if expected is None:
            optional+=1
            optional_hits+=value
        elif expected:
            tp+=value
            fn+=not value
        else:
            fp+=value
            tn+=not value
    ratio=lambda a,b:a/b if b else None
    return dict(tp=tp,fp=fp,tn=tn,fn=fn,optional=optional,optional_hits=optional_hits,
                precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),
                specificity=ratio(tn,tn+fp),f1=ratio(2*tp,2*tp+fp+fn))

def calibrate(rows,baseline):
    """Thresholds selected on wave1 dev only; one policy per family."""
    if not rows or any(r.get("split")!="dev" for r in rows):
        raise ValueError("calibration requires development rows only")
    ref=confusion(rows,[r["predictions"][baseline] for r in rows])
    modes=("pool_root","pool_semantic","pool_both","pool_either",
           "pool_direct_or_both","base_add_root","base_add_semantic",
           "base_add_both","base_add_direct_or_both","base_add_root_semantic_outside_graph")
    chosen={}
    for mode in modes:
        options=[]
        for sem in SEMANTIC_THRESHOLDS:
            for root in ROOT_THRESHOLDS:
                m=confusion(rows,[predict(r,baseline,sem,root)[mode] for r in rows])
                if m["fp"]<=ref["fp"]:
                    options.append((m["tp"],-m["fp"],sem,root,m))
        if options:
            best=max(options,key=lambda x:x[:4])
            chosen[mode]={"semantic":best[2],"root":best[3],"dev":best[4]}
        else:
            chosen[mode]=None
    return chosen

def predictions(row,baseline,chosen):
    result={("fixed_"+mode):v for mode,v in predict(row,baseline).items()}
    for mode,threshold in chosen.items():
        if threshold is not None:
            result["calibrated_"+mode]=predict(row,baseline,threshold["semantic"],threshold["root"])[mode]
    return result

def grouped_bootstrap(rows,values,*,iterations=1000,seed=174):
    """Cluster intervals: resample groups, not correlated directions."""
    import random
    groups=defaultdict(list)
    for i,r in enumerate(rows):
        groups[r["group"]].append(i)
    rng=random.Random(seed)
    keys=sorted(groups)
    metrics=defaultdict(list)
    for _ in range(iterations):
        ids=[i for k in rng.choices(keys,k=len(keys)) for i in groups[k]]
        m=confusion([rows[i] for i in ids],[values[i] for i in ids])
        for key in ("recall","specificity","f1"):
            if m[key] is not None:
                metrics[key].append(m[key])
    return {k:[sorted(v)[int((len(v)-1)*q)] for q in (.025,.975)]
            for k,v in metrics.items() if v}
