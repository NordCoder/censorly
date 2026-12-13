// Sites port of apps/server/internal/game. No NLP in the runtime.
export class GameError extends Error {
  constructor(code,status=400){super(code);this.code=code;this.status=status}
}
export const fail=(code,status)=>{throw new GameError(code,status)};
export const languageOK=v=>v==="ru"||v==="en";
export function dateOK(v){
  if(typeof v!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(v)||v<"1900-01-01")return false;
  const d=new Date(v+"T00:00:00Z");
  return Number.isFinite(+d)&&d.toISOString().slice(0,10)===v;
}
export function normalize(value){
  return value.replace(/[Ёё]/g,"е").replace(/[A-ZА-Я]/g,c=>String.fromCharCode(c.charCodeAt(0)+32))
    .replace(/[\u2010\u2011\u2013\u2014]/g,"-").replace(/[ \t\n\r\v\f\u00a0]+/g," ").replace(/^ | $/g,"");
}
export const MAX_ARTIFACT=8*1024*1024;
export const MAX_HINTS=3;
export const MAX_ACTIONS=1000;
const encoder=new TextEncoder();
export const hex=bytes=>Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
export async function sha256(value){
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256",typeof value==="string"?encoder.encode(value):value)));
}
export const randomID=()=>hex(crypto.getRandomValues(new Uint8Array(32)));
export const tokenOK=v=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
const object=v=>v!==null&&typeof v==="object"&&!Array.isArray(v);
const own=(o,k)=>Object.hasOwn(o,k);
const text=v=>typeof v==="string"&&v.length>0;
const codepoints=v=>Array.from(v).length;
const int=Number.isSafeInteger;
const ensure=(v,code="invalid_artifact")=>{if(!v)fail(code,400)};
const only=(o,keys)=>object(o)&&Object.keys(o).every(k=>keys.includes(k));
const space=/^[\t\n\v\f\r\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]*$/u;
const noSpaceOrControl=/[\p{White_Space}\p{Cc}\p{Cs}]/u;
const noControl=/[\p{Cc}\p{Cs}]/u;
const digestOK=v=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
export async function decodePuzzle(bytes){
  ensure(bytes instanceof Uint8Array&&bytes.byteLength<=MAX_ARTIFACT&&bytes.byteLength>0);
  let p;
  try{p=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes))}catch{fail("invalid_artifact")}
  ensure(only(p,["schemaVersion","engineVersion","language","source","titleTokenIds","tokens","answerIndex","answerGroups","hintEligibleTokenIds","compilation","sections"]));
  ensure((p.schemaVersion===1||p.schemaVersion===2)&&text(p.engineVersion)&&languageOK(p.language));
  if(p.schemaVersion===2){
    ensure(!own(p,"answerIndex")&&Array.isArray(p.answerGroups)&&p.answerGroups.length>0&&p.answerGroups.length<=1000000);
    const index=Object.create(null);
    let total=0;
    for(const group of p.answerGroups){
      ensure(only(group,["surfaces","tokenIds"])&&Array.isArray(group.surfaces)&&group.surfaces.length>0&&Array.isArray(group.tokenIds)&&group.tokenIds.length>0);
      total+=group.surfaces.length*group.tokenIds.length;
      ensure(total<=1000000);
      for(const surface of group.surfaces){
        ensure(text(surface)&&!own(index,surface));
        index[surface]=group.tokenIds;
      }
    }
    p.answerIndex=index;delete p.answerGroups;p.schemaVersion=1;
  }else ensure(!own(p,"answerGroups"));
  const s=p.source;
  ensure(only(s,["provider","article","revisionId","license","url"])&&text(s.provider)&&text(s.article)&&text(s.license)&&int(s.revisionId)&&s.revisionId>0&&(!own(s,"url")||typeof s.url==="string"));
  const ts=p.tokens, title=p.titleTokenIds, hints=p.hintEligibleTokenIds;
  ensure(Array.isArray(ts)&&ts.length>=2&&ts.length<=10000&&Array.isArray(title)&&title.length>0&&title.length<ts.length&&title.every((id,i)=>id===i)&&Array.isArray(hints));
  let titleHidden=false,bodyHidden=false;
  for(let i=0;i<ts.length;i++){
    const t=ts[i];
    ensure(only(t,["id","text","lemma","pos","initiallyVisible","visibleRanges","whitespaceAfter"])&&t.id===i&&text(t.text)&&codepoints(t.text)<=512&&!noSpaceOrControl.test(t.text)&&text(t.pos)&&typeof t.initiallyVisible==="boolean"&&(!own(t,"lemma")||typeof t.lemma==="string")&&typeof t.whitespaceAfter==="string"&&space.test(t.whitespaceAfter)&&Array.isArray(t.visibleRanges));
    let end=0,visible=0;
    for(const span of t.visibleRanges){
      ensure(only(span,["start","end"])&&int(span.start)&&int(span.end)&&span.start>=end&&span.end>span.start&&span.end<=codepoints(t.text));
      end=span.end;visible+=span.end-span.start;
    }
    if(!t.initiallyVisible){
      ensure(visible<codepoints(t.text));
      if(i<title.length)titleHidden=true;else bodyHidden=true;
    }
  }
  if(own(p,"sections")){
    ensure(Array.isArray(p.sections));
    let previous=title.length;
    for(const section of p.sections){
      ensure(only(section,["startTokenId","endTokenId","level"]));
      const {startTokenId:start,endTokenId:end,level}=section;
      ensure(int(start)&&int(end)&&int(level)&&previous<=start&&start<end&&end<ts.length&&level>=2&&level<=6);
      ensure(ts[start-1].whitespaceAfter.includes("\n\n")&&ts[end-1].whitespaceAfter.includes("\n\n"));
      ensure(ts.slice(start,end-1).every(t=>!t.whitespaceAfter.includes("\n")));
      previous=end;
    }
  }
  ensure(titleHidden&&bodyHidden&&new Set(hints).size===hints.length&&hints.every(id=>int(id)&&id>=title.length&&id<ts.length&&!ts[id].initiallyVisible));
  ensure(object(p.answerIndex));
  const entries=Object.entries(p.answerIndex);
  ensure(entries.length>0&&entries.length<=1000000);
  let postings=0;const exact=new Set();
  for(const [key,ids] of entries){
    ensure(text(key)&&normalize(key)===key&&codepoints(key)<=512&&!noControl.test(key)&&Array.isArray(ids)&&ids.length>0&&new Set(ids).size===ids.length);
    for(const id of ids){
      ensure(++postings<=1000000&&int(id)&&id>=0&&id<ts.length&&!ts[id].initiallyVisible);
      if(key===normalize(ts[id].text))exact.add(id);
    }
  }
  ensure(ts.every(t=>t.initiallyVisible||exact.has(t.id)));
  if(own(p,"compilation")){
    const m=p.compilation;
    ensure(object(m)&&digestOK(m.sourceTextSha256)&&digestOK(m.policySha256));
    const join=items=>items.map(t=>t.text+t.whitespaceAfter).join("");
    ensure(ts[title.length-1].whitespaceAfter==="\n\n"&&join(ts.slice(0,title.length))===s.article+"\n\n");
    ensure(await sha256(join(ts))===m.sourceTextSha256);
    if(m.options?.visibilityVersion==="family-answer-protection-v1"){
      const hiddenTitle=new Set(title.filter(id=>!ts[id].initiallyVisible));
      const hintSet=new Set(hints);
      const visibleBody=new Set(ts.slice(title.length).filter(t=>t.initiallyVisible).map(t=>normalize(t.text)));
      for(const [guess,ids] of entries){
        if(ids.some(id=>hiddenTitle.has(id)))ensure(!visibleBody.has(guess)&&!ids.some(id=>hintSet.has(id)));
      }
    }
  }
  // Null prototype prevents accidental inherited answer keys (constructor, etc.).
  p.answerIndex=Object.assign(Object.create(null),p.answerIndex);
  return p;
}
// Protect title occurrences and every word sharing a permitted title answer.
const protectionCache=new WeakMap();
export function protectedTokens(p){
  let locked=protectionCache.get(p);
  if(locked)return locked;
  const title=new Set(p.titleTokenIds.filter(id=>!p.tokens[id].initiallyVisible));
  locked=new Set(title);
  const titleWords=new Set([...title].flatMap(id=>[p.tokens[id].text,p.tokens[id].lemma].filter(Boolean).map(normalize)));
  for(const t of p.tokens){
    if(!t.initiallyVisible&&[t.text,t.lemma].filter(Boolean).some(word=>titleWords.has(normalize(word))))locked.add(t.id);
  }
  for(const ids of Object.values(p.answerIndex)){
    if(ids.some(id=>title.has(id)))for(const id of ids)locked.add(id);
  }
  protectionCache.set(p,locked);
  return locked;
}
export function normalizeAction(kind,req){
  if(!only(req,kind==="guess"?["requestId","guess"]:["requestId","tokenId"])||typeof req.requestId!=="string"||!/^[a-zA-Z0-9_-]{8,80}$/.test(req.requestId))fail("invalid_request");
  let guess="";
  if(kind==="guess"){
    if(typeof req.guess!=="string"||codepoints(req.guess)>512)fail("invalid_request");
    guess=normalize(req.guess);
    if(!guess||noControl.test(guess))fail("invalid_request");
  }else if(kind!=="hint"||!int(req.tokenId)||req.tokenId<0)fail("invalid_request");
  return {requestId:req.requestId,kind,...(kind==="hint"?{tokenId:req.tokenId}:{guess})};
}
export const initialState=()=>({revealed:[],events:[],won:false});
export function counts(state){
  return {guesses:state.events.filter(e=>e.kind==="guess"&&e.outcome!=="duplicate").length,
    hints:state.events.filter(e=>e.kind==="hint").length};
}
export function apply(p,state,a,now=new Date()){
  const old=state.events.find(e=>e.requestId===a.requestId);
  if(old){
    if(old.kind!==a.kind||(old.guess||"")!==(a.guess||"")||old.tokenId!==a.tokenId)fail("conflict",409);
    return false;
  }
  if(state.won)fail("game_finished",409);
  if(state.events.length>=MAX_ACTIONS)fail("session_limit",409);
  if(state.events.filter(e=>+new Date(e.at)>+now-60000).length>=60)fail("rate_limit",429);
  const known=new Set(state.revealed);
  const e={...a,outcome:"miss",revealed:[],at:now.toISOString()};
  if(a.kind==="guess"){
    if(state.events.some(x=>x.kind==="guess"&&x.guess===a.guess))e.outcome="duplicate";
    else {
      const ids=own(p.answerIndex,a.guess)?p.answerIndex[a.guess]:[];
      for(const id of ids)if(!known.has(id)&&!p.tokens[id].initiallyVisible){known.add(id);e.revealed.push(id)}
      if(e.revealed.length)e.outcome="hit";else if(ids.length)e.outcome="known";
    }
  }else{
    if(counts(state).hints>=MAX_HINTS)fail("no_hint",409);
    const id=a.tokenId;
    if(protectedTokens(p).has(id))fail("hint_locked",409);
    if(!int(id)||!p.hintEligibleTokenIds.includes(id)||known.has(id)||p.tokens[id]?.initiallyVisible)fail("no_hint",409);
    known.add(id);e.revealed.push(id);e.outcome="hint";
  }
  const ascending=(a,b)=>a-b;
  e.revealed.sort(ascending);
  state.revealed=[...known].sort(ascending);
  state.events.push(e);
  state.won=p.titleTokenIds.every(id=>p.tokens[id].initiallyVisible||known.has(id));
  if(state.won)state.wonAt=now.toISOString();
  return true;
}
// A migration is an offline replay of already committed actions, not a new
// live request. Do not apply current rate limits or copy old token positions.
export function sameArticle(previous,next){
  return previous.language===next.language&&previous.source.provider===next.source.provider&&
    previous.source.article===next.source.article;
}
export function replayRevision(previous,next,oldState){
  if(!sameArticle(previous,next))return null;
  if(!Array.isArray(oldState.events)||oldState.events.length>MAX_ACTIONS||
     counts(oldState).hints>MAX_HINTS)throw Error("invalid prior session");
  const state=initialState(),known=new Set(),guesses=new Set(),requestIds=new Set();
  const locked=protectedTokens(next),eligible=new Set(next.hintEligibleTokenIds);
  // Only an exact unchanged block may transfer a spent hint. Require unique
  // block identity on both sides; no occurrence-number or fuzzy guesses.
  function blocks(p){
    const map=new Map();
    let members=[],offset=0;
    for(const t of p.tokens.slice(p.titleTokenIds.length)){
      const start=offset,end=start+t.text.length;
      members.push({id:t.id,start,end,text:t.text});
      offset=end+t.whitespaceAfter.length;
      if(t.whitespaceAfter.includes("\n\n")||t.id===p.tokens.length-1){
        const key=members.map(x=>p.tokens[x.id].text+p.tokens[x.id].whitespaceAfter).join("");
        const list=map.get(key)||[];
        list.push(members);map.set(key,list);members=[];offset=0;
      }
    }
    return map;
  }
  const oldBlocks=blocks(previous),newBlocks=blocks(next),hintMap=new Map();
  for(const [text,old] of oldBlocks){
    const fresh=newBlocks.get(text);
    if(old.length!==1||fresh?.length!==1)continue;
    const offsets=new Map(fresh[0].map(t=>[JSON.stringify([t.start,t.end,t.text]),t.id]));
    for(const t of old[0]){
      const id=offsets.get(JSON.stringify([t.start,t.end,t.text]));
      if(id!==undefined)hintMap.set(t.id,id);
    }
  }
  const ascending=(a,b)=>a-b;
  for(const old of oldState.events){
    if(!old||requestIds.has(old.requestId)||!Number.isFinite(+new Date(old.at)))throw Error("invalid prior event");
    requestIds.add(old.requestId);
    let e;
    if(old.kind==="guess"){
      const a=normalizeAction("guess",{requestId:old.requestId,guess:old.guess});
      e={...a,outcome:"miss",revealed:[],at:old.at};
      if(guesses.has(a.guess))e.outcome="duplicate";
      else{
        guesses.add(a.guess);
        const ids=own(next.answerIndex,a.guess)?next.answerIndex[a.guess]:[];
        for(const id of ids)if(!known.has(id)&&!next.tokens[id].initiallyVisible){
          known.add(id);e.revealed.push(id);
        }
        if(e.revealed.length)e.outcome="hit";else if(ids.length)e.outcome="known";
      }
    }else if(old.kind==="hint"){
      // A consumed hint remains consumed even if the corresponding token
      // disappeared, became protected, or was opened by a replayed guess.
      e={requestId:old.requestId,kind:"hint",outcome:"hint",revealed:[],at:old.at};
      const id=hintMap.get(old.tokenId);
      if(id!==undefined&&eligible.has(id)&&!locked.has(id)&&!next.tokens[id].initiallyVisible){
        e.tokenId=id;
        if(!known.has(id)){known.add(id);e.revealed.push(id);}
      }
    }else throw Error("invalid prior event kind");
    e.revealed.sort(ascending);
    state.events.push(e);
    if(!state.won&&next.titleTokenIds.every(id=>next.tokens[id].initiallyVisible||known.has(id))){
      state.won=true;state.wonAt=e.at;
    }
  }
  // An earned win of the same article is not revoked by a matcher change.
  // Title text is the same; preserve the historical timestamp and reveal
  // only the new title. No historical body coordinates are trusted.
  if(oldState.won){
    for(const id of next.titleTokenIds)if(!next.tokens[id].initiallyVisible)known.add(id);
    state.won=true;
    state.wonAt=oldState.wonAt||state.wonAt||state.events.at(-1)?.at;
  }
  state.revealed=[...known].sort(ascending);
  return state;
}
export function mask(t){
  const chars=Array.from(t.text);
  const show=new Set();
  for(const span of t.visibleRanges)for(let i=span.start;i<span.end;i++)show.add(i);
  return chars.map((c,i)=>show.has(i)?c:"█").join("");
}
// Immutable presentation data is derived once per loaded artifact, never per
// guess. Both paths use the same spoiler-safe token projection.
const presentationCache=new WeakMap();
function presentation(p){
  let cached=presentationCache.get(p);
  if(cached)return cached;
  const locked=protectedTokens(p),eligible=new Set(p.hintEligibleTokenIds);
  let hiddenCount=0;
  const masked=p.tokens.map(t=>{
    if(t.initiallyVisible)return {id:t.id,display:t.text,revealed:true,whitespaceAfter:t.whitespaceAfter};
    hiddenCount++;
    const display=mask(t),shown=[...display];
    let letterCount=0,hiddenLetterCount=0;
    for(const [i,char] of [...t.text].entries()){
      if(!/\p{L}/u.test(char))continue;
      letterCount++;
      if(shown[i]==="█")hiddenLetterCount++;
    }
    return {id:t.id,display,revealed:false,whitespaceAfter:t.whitespaceAfter,
      letterCount,hiddenLetterCount,hintLocked:locked.has(t.id),hintAvailable:eligible.has(t.id)&&!locked.has(t.id)};
  });
  cached={masked,hiddenCount,sections:p.sections?.map(({startTokenId,endTokenId,level})=>({startTokenId,endTokenId,level}))};
  presentationCache.set(p,cached);
  return cached;
}
function revealedToken(p,id){
  const t=p.tokens[id];
  return {id:t.id,display:t.text,revealed:true,whitespaceAfter:t.whitespaceAfter};
}
// Match navigation includes already-open occurrences, not only the words
// newly revealed by a guess. Reconstruct older events on full session load.
function publicEvent(p,event,known){
  if(event.kind!=="guess"||event.outcome==="miss"||event.outcome==="duplicate")return event;
  const ids=own(p.answerIndex,event.guess)?p.answerIndex[event.guess]:[];
  return {...event,matched:[...new Set([...event.revealed,...ids.filter(id=>known.has(id))])].sort((a,b)=>a-b)};
}
function summary(p,state){
  const {guesses,hints}=counts(state);
  return {guessCount:guesses,hintsUsed:hints,hintsLimit:MAX_HINTS,revealedCount:state.revealed.length,
    hiddenCount:presentation(p).hiddenCount,won:state.won};
}
export function publicView(id,date,p,state,revision=state.events.length){
  const known=new Set(state.revealed),data=presentation(p),totals=summary(p,state);
  const tokens=data.masked.map(t=>state.won||known.has(t.id)?revealedToken(p,t.id):
    totals.hintsUsed>=MAX_HINTS&&t.hintAvailable?{...t,hintAvailable:false}:t);
  const result={id,language:p.language,date,revision,tokens,titleTokenIds:p.titleTokenIds,history:state.events.map(e=>publicEvent(p,e,known)),...totals};
  if(data.sections)result.sections=data.sections;
  if(state.won){
    const s=p.source;
    result.source={provider:s.provider,article:s.article,revisionId:s.revisionId,license:s.license,...(typeof s.url==="string"&&s.url.startsWith("https://")?{url:s.url}:{})};
  }
  return result;
}
// Only serve a patch when exactly one new event follows the client's
// confirmed revision. Old clients, stale tabs, wins and arbitrary replays
// receive a full snapshot instead. Replaying a lost response with the
// same request ID yields the same patch without another database write.
export function actionView(id,date,p,state,revision,since,requestId){
  const event=state.events.at(-1);
  if(!state.won&&Number.isSafeInteger(since)&&since>=0&&revision===since+1&&event?.requestId===requestId){
    return {kind:"delta",id,baseRevision:since,revision,event:publicEvent(p,event,new Set(state.revealed)),
      tokens:event.revealed.map(id=>revealedToken(p,id)),...summary(p,state)};
  }
  return publicView(id,date,p,state,revision);
}
