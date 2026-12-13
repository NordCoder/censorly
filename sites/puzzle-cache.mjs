// Estimated retained object weight, not a measurement of V8 heap bytes.
// Count shared posting arrays once (v2), but charge every surface key.
export function puzzleWeight(p,wireBytes){
  let weight=wireBytes+1024;
  for(const t of p.tokens){
    weight+=192+2*(t.text.length+(t.lemma?.length??0)+t.pos.length+t.whitespaceAfter.length);
    weight+=48+48*t.visibleRanges.length;
    // Public mask/letter metadata and protection-cache overhead.
    weight+=128+2*t.text.length;
  }
  weight+=64*(p.sections?.length??0)+16*p.hintEligibleTokenIds.length+16*p.titleTokenIds.length;
  const arrays=new Set();
  for(const [key,ids] of Object.entries(p.answerIndex)){
    weight+=96+2*key.length;
    if(!arrays.has(ids)){
      arrays.add(ids);
      weight+=64+8*ids.length;
    }
  }
  return weight;
}

export class PuzzleCache{
  constructor({maxEntries=4,maxWire=4*1024*1024,maxWeight=16*1024*1024}={}){
    this.maxEntries=maxEntries;this.maxWire=maxWire;this.maxWeight=maxWeight;
    this.entries=new Map();this.wire=0;this.weight=0;
  }
  get(key){
    const hit=this.entries.get(key);
    if(hit){this.entries.delete(key);this.entries.set(key,hit);}
    return hit?.p;
  }
  put(key,p,size){
    if(size>this.maxWire||this.entries.has(key))return false;
    const weight=puzzleWeight(p,size);
    if(weight>this.maxWeight)return false;
    while(this.entries.size&&(this.entries.size>=this.maxEntries||this.wire+size>this.maxWire||this.weight+weight>this.maxWeight)){
      const oldest=this.entries.keys().next().value;
      const item=this.entries.get(oldest);
      this.wire-=item.size;this.weight-=item.weight;this.entries.delete(oldest);
    }
    if(this.maxEntries<1)return false;
    this.entries.set(key,{p,size,weight});
    this.wire+=size;this.weight+=weight;
    return true;
  }
}
