"""Deterministic RC6 workload; no model predictions or matcher labels used."""
import argparse
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
import hashlib
import itertools
import json
from pathlib import Path
import random
import re

from censorly.lexicon.derivbase import parse
from censorly.morphology.russian import RussianMorphology
from censorly.normalization import normalize

ROOT=Path(__file__).resolve().parents[1]
QUALITY=ROOT/"datasets/quality"
CORPORA=("family-v4.json","family-v4-boundary.json","native-derivation-v3.json",
         "native-derivation-holdout-v4.json","family-stress-v1.json",
         "family-rc4-holdout-v1.json","rc5-wave1-v1.json","rc5-wave2-v1.json")
SEED=6182026
UDER_SHA="960c5f5ca0af8410223722ec9a34007d59c7ab3caf34c2cfbdbc3efadbbb7bed"

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def word_ok(w):
    return bool(re.fullmatch(r"[а-яё]{2,40}",w.lower()))

class Generator:
    def __init__(self,morph):
        self.morph=morph
        self.rng=random.Random(SEED)
        self.rows=[]
        self.seen={}
        self.conflicts=set()
        self.counters=Counter()
    @lru_cache(maxsize=40000)
    def analyses(self,w):
        return frozenset(normalize(p.normal_form) for p in self.morph.analyzer.parse(w)
                         if p.is_known)
    @lru_cache(maxsize=20000)
    def variants(self,w):
        # Only expand an unambiguous known dictionary lemma. Every produced
        # form must independently round-trip to that same single lemma.
        lemmas=self.analyses(w)
        if len(lemmas)!=1:
            return (w,)
        lemma=next(iter(lemmas))
        values={w}
        for p in self.morph.analyzer.parse(w):
            if not p.is_known or normalize(p.normal_form)!=lemma:
                continue
            for form in p.lexeme:
                x=form.word
                if word_ok(x) and self.analyses(x)==lemmas:
                    values.add(x)
        return tuple(sorted(values))
    def add(self,pack,g,t,y,group,context="",source=""):
        if type(y) not in (bool,type(None)):
            raise ValueError("invalid label")
        key=(pack,normalize(g),normalize(t),context)
        if key in self.conflicts:
            return False
        if key in self.seen:
            if self.seen[key]["expected"]!=y:
                self.conflicts.add(key)
            return False
        row=dict(pack=pack,guess=g,target=t,expected=y,group=group,context=context,source=source)
        self.seen[key]=row
        self.rows.append((key,row))
        return True
    def pairs(self,pack,a,b,y,group,source=""):
        self.add(pack,a,b,y,group,source=source)
        self.add(pack,b,a,y,group,source=source)

    def authored(self):
        for name in CORPORA:
            for i,row in enumerate(json.loads((QUALITY/name).read_text())):
                if row.get("language","ru")!="ru":
                    continue
                g,t=row["guess"],row["target"]
                group="|".join(sorted((normalize(g),normalize(t))))
                self.add("authored",g,t,row["expected"],group,
                         source=name+":"+str(row.get("id",i)))
        seeds=[r for k,r in self.rows if k not in self.conflicts and r["expected"] is not None]
        unique={}
        for r in seeds:
            key=tuple(sorted((normalize(r["guess"]),normalize(r["target"]))))
            if key in unique and (unique[key] is None or unique[key]["expected"]!=r["expected"]):
                unique[key]=None
            elif key not in unique:
                unique[key]=r
        for key,row in sorted(unique.items()):
            if row is None:
                continue
            a,b=row["guess"],row["target"]
            # Generate both directions only if the source pair is symmetric
            # or if both original directions explicitly agree.
            reverse=self.seen.get(("authored",normalize(b),normalize(a),""))
            if (not reverse or ("authored",normalize(b),normalize(a),"") in self.conflicts
                    or reverse["expected"] is not row["expected"]):
                continue
            candidates=sorted({(x,y) for x in self.variants(a) for y in self.variants(b)
                               if normalize(x)!=normalize(y) and (normalize(x),normalize(y))
                               not in {(normalize(a),normalize(b)),(normalize(b),normalize(a))}})
            self.rng.shuffle(candidates)
            added=0
            for x,y in candidates:
                if added>=6:
                    break
                before=len(self.rows)
                self.pairs("paradigm_expansion",x,y,row["expected"],row["group"],row["source"])
                if len(self.rows)>before:
                    added+=1

    def silver_inflection(self,uder):
        nodes,_=parse(uder)
        lemmas=sorted({n.original_lemma or n.lemma for n in nodes.values()
                       if n.pos in ("NOUN","ADJ","VERB") and word_ok(n.original_lemma or n.lemma)})
        self.rng.shuffle(lemmas)
        used=set()
        for word in lemmas:
            key=normalize(word)
            if key in used or self.analyses(word)!=frozenset({key}):
                continue
            forms=sorted({w for w in self.variants(word) if normalize(w)!=key})
            if len(forms)<2:
                continue
            used.add(key)
            for form in self.rng.sample(forms,2):
                self.pairs("silver_inflection",word,form,True,key,"UDer + OpenCorpora paradigm")
            if len(used)==600:
                break
        if len(used)!=600:
            raise ValueError("not enough silver paradigms")

    def contrast(self):
        rows=json.loads((QUALITY/"rc5-wave2-v1.json").read_text())
        groups=defaultdict(set)
        for r in rows:
            if r["expected"] is True:
                groups[r["group"]].update((r["guess"],r["target"]))
        candidates=[]
        for (ga,aa),(gb,bb) in itertools.combinations(sorted(groups.items()),2):
            for a,b in itertools.product(sorted(aa),sorted(bb)):
                x,y=normalize(a),normalize(b)
                if x==y or self.analyses(a)&self.analyses(b):
                    continue
                score=SequenceMatcher(None,x,y,autojunk=False).ratio()
                if score>=.43:
                    candidates.append((a,b,ga+"|"+gb))
        self.rng.shuffle(candidates)
        for a,b,group in candidates[:600]:
            self.pairs("silver_contrast",a,b,False,group,"distinct authored groups")
            variants=sorted({(x,y) for x in self.variants(a) for y in self.variants(b)
                             if (x,y)!=(a,b) and normalize(x)!=normalize(y)})
            if variants:
                x,y=self.rng.choice(variants)
                self.pairs("silver_contrast",x,y,False,group,"distinct authored groups; inflected")
    def context(self):
        for item in json.loads((QUALITY/"rc6-context-seeds.json").read_text()):
            target=item["word"]
            for i,context in enumerate(item["contexts"]):
                self.add("context",target,target,True,target,context,"exact homonym")
                for j,guess in enumerate(item["guesses"]):
                    if guess:
                        self.add("context",guess,target,i==j,target,context,"authored sense contrast")
    def finish(self):
        rows=[r for k,r in self.rows if k not in self.conflicts]
        for i,r in enumerate(rows):
            r["id"]=f"rc6-{i+1:06d}"
        return rows

def workload(rows):
    # Same actual queries and occurrences in both jobs; no labels provided to engines.
    # Contextual profiles are sampled separately from ordinary corpus rows.
    rng=random.Random(SEED+1)
    profiles=sorted({(r["target"],r["context"]) for r in rows})
    ordinary=[p for p in profiles if not p[1]]
    context=[p for p in profiles if p[1]]
    rng.shuffle(ordinary)
    result=[]
    for size in (100,500,1200):
        chosen=(ordinary[:size-min(12,len(context))]+context[:min(12,len(context))])
        if len(chosen)!=size:
            raise ValueError("not enough unique profiles")
        occurrences=[{"word":w,"context":c} for w,c in chosen for _ in range(3)]
        rng.shuffle(occurrences)
        wanted=set(chosen)
        related=sorted({r["guess"] for r in rows if (r["target"],r["context"]) in wanted})
        unrelated=sorted({r["guess"] for r in rows if (r["target"],r["context"]) not in wanted}
                         -set(related))
        rng.shuffle(related)
        rng.shuffle(unrelated)
        cold=list(dict.fromkeys(related[:200]+unrelated[:200]))
        rng.shuffle(cold)
        if len(cold)<100:
            raise ValueError("not enough cold guesses")
        warm=[rng.choice(cold) for _ in range(1000)]
        result.append(dict(id=f"synthetic-{size}",profiles=size,occurrences=occurrences,
                           cold=cold,warm=warm))
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--uder",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    if digest(args.uder)!=UDER_SHA:
        raise ValueError("UDer source changed")
    g=Generator(RussianMorphology())
    g.authored()
    g.silver_inflection(args.uder)
    g.contrast()
    g.context()
    rows=g.finish()
    counts=Counter(r["pack"] for r in rows)
    if len(rows)<5000 or counts["paradigm_expansion"]<1000 or counts["silver_contrast"]<300:
        raise ValueError("insufficient workload: "+str(counts))
    # Count distinct directed and undirected normalized pairs across packs
    # separately from generated observations and context-sensitive cases.
    meta={"seed":SEED,"cases":len(rows),"packs":dict(counts),
          "distinct_directed":len({(normalize(r["guess"]),normalize(r["target"])) for r in rows}),
          "distinct_unordered":len({tuple(sorted((normalize(r["guess"]),normalize(r["target"])))) for r in rows}),
          "groups":dict(Counter({p:len({r["group"] for r in rows if r["pack"]==p}) for p in counts})),
          "conflicting_keys_excluded":len(g.conflicts),
          "inputs":{n:digest(QUALITY/n) for n in (*CORPORA,"rc6-context-seeds.json")},
          "uder_sha256":UDER_SHA}
    payload={"metadata":meta,"cases":rows,"workloads":workload(rows)}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("xb") as f:
        f.write(canonical(payload))
    print("RC6 CORPUS",json.dumps({**meta,"sha256":digest(args.output)},ensure_ascii=False),flush=True)

if __name__=="__main__":
    main()
