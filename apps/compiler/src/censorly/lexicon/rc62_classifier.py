"""RC6.2: relation evidence and candidate-restricted classifier (research only)."""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
import math
import re

from ..normalization import normalize
from ..disambiguation.embeddings import cosine
from ..morphology.russian import compatible
from .rc5_neural import known_lemmas, confusion
from .rc6_dynamic import common_root, relation

ROOT_MIN=.40
SOURCE_NAMES=("derinet","derivbase","morphynet")
SOURCE_FLAGS=("covered","same","direct","chain2","siblings","radius2","tree")

def ratio(a,b):
    return a/b if b else 0.

def maximum(values,default=0.):
    return max(values,default=default)

def mean(values):
    return sum(values)/len(values) if values else 0.

def tokens(text):
    return frozenset(normalize(w) for w in re.findall(r"[а-яё]+",text.lower()) if len(w)>=3)

def overlap(a,b):
    return ratio(len(a&b),len(a|b))

class SourceEvidence:
    def __init__(self,graphs,morph):
        self.graphs=graphs
        self.morph=morph

    @lru_cache(maxsize=16384)
    def endpoints(self,word):
        parses={(p.normal_form,pos) for spelling in {word.lower(),normalize(word)}
                for p in self.morph.analyzer.parse(spelling) if p.is_known
                for pos in ("NOUN","VERB","ADJ","ADV","NUM") if compatible(p,pos)}
        return tuple(g.endpoints(word,parses) for g in self.graphs)

    def pair(self,a,b):
        return {name:g.evidence(x,y) for name,g,x,y in
                zip(SOURCE_NAMES,self.graphs,self.endpoints(a),self.endpoints(b),strict=True)}

def evidence_features(guess,target,source,*,graph):
    """No literal word or source-native identifier is passed into a model."""
    a,b=guess,target.profile
    common={r for r,_ in a.roots}&{r for r,_ in b.roots}
    root=common_root(a,b)
    all_a={r for r,_ in a.roots}
    all_b={r for r,_ in b.roots}
    lexical={"lex_edit":maximum(SequenceMatcher(None,x,y,autojunk=False).ratio()
                                for x in a.keys for y in b.keys),
             "lex_length_ratio":ratio(min(len(normalize(a.word)),len(normalize(b.word))),
                                       max(len(normalize(a.word)),len(normalize(b.word)))),
             "lex_known_both":float(a.known and b.known),
             "lex_known_one":float(a.known or b.known),
             "lex_keys_min":min(len(a.keys),len(b.keys)),
             "lex_keys_max":max(len(a.keys),len(b.keys))}
    root_features={"root_score":root,"root_shared_count":len(common),
                   "root_max_length":maximum(map(len,common)),
                   "root_overlap":overlap(all_a,all_b),
                   "root_count_min":min(len(all_a),len(all_b)),
                   "root_count_max":max(len(all_a),len(all_b)),
                   "root_covered":float(bool(all_a and all_b))}
    graph_features={"graph_rc4":float(graph)}
    for name in SOURCE_NAMES:
        for flag in SOURCE_FLAGS:
            graph_features["graph_"+name+"_"+flag]=float(source[name][flag])
    left,right=a.senses,b.senses
    # Keep direction-sensitive context features, otherwise aggregate symmetrically.
    table=[[cosine(x.vector,y.vector) for y in right] for x in left] if left and right else []
    values=[v for row in table for v in row]
    left_best=[max(row) for row in table]
    right_best=[max(col) for col in zip(*table)] if table else []
    direct_left=[bool(s.links & b.keys) for s in left]
    direct_right=[bool(s.links & a.keys) for s in right]
    linked=any(direct_left) or any(direct_right)
    lexical.update({"lex_gloss_mentions_either":float(any(tokens(s.text)&b.keys for s in left)
                                                   or any(tokens(s.text)&a.keys for s in right)),
                    "lex_gloss_mentions_both":float(any(tokens(s.text)&b.keys for s in left)
                                                 and any(tokens(s.text)&a.keys for s in right)),
                    "lex_gloss_token_overlap":maximum(overlap(tokens(x.text),tokens(y.text))
                                                      for x in left for y in right),
                    "lex_wiki_link_either":float(linked),
                    "lex_wiki_link_both":float(any(direct_left) and any(direct_right))})
    ranked=sorted(right_best,reverse=True)
    selected=target.selected if target.context else None
    selected_score=right_best[selected] if selected is not None and right_best else 0.
    alt=maximum((v for i,v in enumerate(right_best) if i!=selected),selected_score)
    semantic={"sem_covered":float(bool(values)),
              "sem_max":maximum(values),"sem_mean":mean(values),"sem_min":min(values,default=0.),
              "sem_reciprocal_best":(mean(left_best)+mean(right_best))/2,
              "sem_range":maximum(values)-min(values,default=0.),
              "sem_best_minus_mean":maximum(values)-mean(values),
              "sem_sense_count_min":min(len(left),len(right)),
              "sem_sense_count_max":max(len(left),len(right)),
              "sem_context_present":float(bool(target.context)),
              "sem_context_selected":float(selected is not None),
              "sem_context_score":selected_score,
              "sem_context_gap":selected_score-alt if selected is not None else 0.,
              "sem_context_link":float(selected is not None and bool(right)
                                       and direct_right[selected]),
              "sem_context_top_gap":ranked[0]-ranked[1] if target.context and len(ranked)>1 else 0.}
    features={**lexical,**root_features,**graph_features,**semantic}
    if not all(math.isfinite(v) for v in features.values()):
        raise ValueError("nonfinite relation feature")
    candidate=graph or root>=ROOT_MIN or linked or any(v["tree"] or v["direct"] or v["same"] for v in source.values())
    return features,bool(candidate)

def extract(matcher,source,rows):
    """Reuse exact RC6.1 evidence and produce candidate/feature rows."""
    targets=matcher.profiles.prepare([(r["target"],r["context"]) for r in rows])
    out=[]
    # Stable grouping permits a graph-cache hit across all variants of a guess.
    by_guess=defaultdict(list)
    for i,r in enumerate(rows):
        by_guess[r["guess"]].append((i,r))
    result=[None]*len(rows)
    for guess,items in sorted(by_guess.items()):
        g=matcher.profiles.profile(guess)
        neighbors=matcher.neighbors(guess)
        for i,r in items:
            t=targets[r["target"],r["context"]]
            exact=normalize(guess)==normalize(t.word)
            inflection=normalize(guess) in matcher.forms(t.word)
            graph=normalize(t.word) in neighbors
            v1=relation(g,t,exact=exact,inflection=inflection,graph=graph)
            source_pair=source.pair(guess,t.word)
            features,candidate=evidence_features(g,t,source_pair,graph=graph)
            result[i]={**r,"protected":bool(exact or inflection),
                       "candidate":bool(candidate or exact or inflection),
                       "graph":bool(graph),"v1":v1.accepted,
                       "v1_reason":v1.reason,"features":features}
    return result

def identities(morph,word):
    return frozenset({normalize(word),*(normalize(w) for w in known_lemmas(morph.analyzer,word))})

class Union:
    def __init__(self):
        self.parent={}
    def find(self,key):
        self.parent.setdefault(key,key)
        root=key
        while self.parent[root]!=root:
            root=self.parent[root]
        while self.parent[key]!=key:
            nxt=self.parent[key]
            self.parent[key]=root
            key=nxt
        return root
    def union(self,a,b):
        a,b=self.find(a),self.find(b)
        if a!=b:
            self.parent[max(a,b)]=min(a,b)

def group_folds(rows,morph,fold_count=5):
    """Group shared normalized endpoints/lemmas and authored expansion seeds."""
    u=Union()
    cache={}
    for r in rows:
        words=[]
        for key in ("guess","target"):
            word=r[key]
            if word not in cache:
                cache[word]=identities(morph,word)
            words.extend("w:"+x for x in sorted(cache[word]))
        if r["pack"] in ("authored","paradigm_expansion"):
            words.append("g:"+r["group"])
        for word in words[1:]:
            u.union(words[0],word)
        u.find(words[0])
    groups=defaultdict(list)
    for i,r in enumerate(rows):
        groups[u.find("w:"+normalize(r["guess"]))].append(i)
    # Balance by eligible labeled examples first, total row count second.
    counts=[0]*fold_count
    totals=[0]*fold_count
    folds=[-1]*len(rows)
    def eligible(i):
        return trainable(rows[i])
    components=sorted(groups.values(),key=lambda g:(-sum(eligible(i) for i in g),-len(g),g[0]))
    for group in components:
        f=min(range(fold_count),key=lambda j:(counts[j],totals[j],j))
        for i in group:
            folds[i]=f
        counts[f]+=sum(eligible(i) for i in group)
        totals[f]+=len(group)
    if -1 in folds or min(counts)==0:
        raise ValueError("cannot make nonempty group folds")
    # Explicit postcondition: no normalized surface/lemma crosses a fold.
    ownership={}
    for r,f in zip(rows,folds,strict=True):
        for word in (r["guess"],r["target"]):
            for identity in cache[word]:
                if ownership.setdefault(identity,f)!=f:
                    raise ValueError("lexical identity leakage")
    return folds,{"components":len(groups),"largest_component":max(map(len,groups.values())),
                  "trainable_per_fold":counts,"rows_per_fold":totals},frozenset(ownership)

def trainable(r):
    return (r["pack"] in ("authored","paradigm_expansion") and r["expected"] is not None
            and r["candidate"] and not r["protected"])

def training_weights(rows):
    # Prevent a family of inflection variants from dominating the objective.
    counts=Counter((r["pack"],r["group"]) for r in rows)
    return [1./counts[r["pack"],r["group"]] for r in rows]

def decide(row,score,threshold,additive=False):
    if row["protected"]:
        return True
    if additive and row["static"]:
        return True
    return bool(row["candidate"] and score>=threshold)

THRESHOLDS=(.5,.6,.7,.8,.9,.95,.98,.99,1.01)

def calibrate(rows,scores,additive=False):
    if not rows:
        raise ValueError("empty calibration data")
    base=confusion(rows,[r["static"] for r in rows])
    allowed=base["fp"]
    choices=[]
    for threshold in THRESHOLDS:
        values=[decide(r,s,threshold,additive) for r,s in zip(rows,scores,strict=True)]
        m=confusion(rows,values)
        if m["fp"]<=allowed:
            choices.append((m["tp"],-m["fp"],threshold,m))
    if not choices:
        raise ValueError("no threshold meets static FP budget")
    best=max(choices,key=lambda x:x[:3])
    return {"threshold":best[2],"calibration":best[3],"fp_budget":allowed}

FEATURE_SETS={
    "full":("graph_","root_","lex_","sem_"),
    "no_semantic":("graph_","root_","lex_"),
    "graph_only":("graph_",),
    "root_only":("root_",),
}
