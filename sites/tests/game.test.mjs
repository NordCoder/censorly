import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {apply,counts,decodePuzzle,initialState,mask,normalize,normalizeAction,publicView,replayRevision} from "../game.mjs";
const fixture=()=>readFile(new URL("../../datasets/fixtures/puzzle-v1.json",import.meta.url));
test("shared Go/Python normalization contract",async()=>{
  for(const x of JSON.parse(await readFile(new URL("../../contracts/normalization.json",import.meta.url),"utf8")))assert.equal(normalize(x.input),x.expected);
});
test("private artifact, exact matches, masks, duplicate and win parity",async()=>{
  const p=await decodePuzzle(await fixture()),s=initialState();
  const view=publicView("id","2026-12-13",p,s);
  assert.equal(view.tokens[2].display,"█████е");
  assert.ok(!JSON.stringify(view).includes("Город"));
  assert.equal(view.source,undefined);
  assert.equal(mask({text:"a😀я",visibleRanges:[{start:2,end:3}]}),"██я");
  const miss=normalizeAction("guess",{requestId:"request-1",guess:"constructor"});
  assert.equal(apply(p,s,miss),true);assert.equal(s.events[0].outcome,"miss");
  apply(p,s,normalizeAction("guess",{requestId:"request-2",guess:"constructor"}));
  assert.equal(s.events[1].outcome,"duplicate");
  const hit=normalizeAction("guess",{requestId:"request-3",guess:" ГОРОД "});
  assert.equal(apply(p,s,hit),true);assert.equal(s.won,true);
  assert.equal(apply(p,s,hit),false);
  assert.throws(()=>apply(p,s,{...hit,guess:"кошка"}),{code:"conflict"});
  const won=publicView("id","2026-12-13",p,s);
  assert.equal(won.guessCount,2);assert.equal(won.revealedCount,2);assert.equal(won.source.article,"Город");
});
test("title-related body occurrences are locked; targeted hints are idempotent",async()=>{
  const p=await decodePuzzle(await fixture()),s=initialState();
  p.tokens.push({id:4,text:"дорога",pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:" "},{id:5,text:"дом",pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:""});
  p.answerIndex.дорога=[4];p.answerIndex.дом=[5];p.hintEligibleTokenIds=[2,4,5];
  const view=publicView("id","2026-12-13",p,s);
  assert.equal(view.tokens[0].hintLocked,true);assert.equal(view.tokens[2].hintLocked,true);
  assert.equal(view.tokens[2].hintAvailable,false);assert.equal(view.tokens[5].hintAvailable,true);
  for(const id of [0,2])assert.throws(()=>apply(p,s,normalizeAction("hint",{requestId:"request-1",tokenId:id})),{code:"hint_locked"});
  assert.equal(s.events.length,0);
  assert.throws(()=>normalizeAction("hint",{requestId:"request-1"}),{code:"invalid_request"});
  const hint=normalizeAction("hint",{requestId:"request-1",tokenId:5});
  assert.equal(apply(p,s,hint),true);assert.deepEqual(s.revealed,[5]);assert.equal(s.won,false);
  assert.equal(apply(p,s,hint),false);
  assert.throws(()=>apply(p,s,{...hint,tokenId:4}),{code:"conflict"});
  assert.throws(()=>apply(p,s,normalizeAction("hint",{requestId:"request-2",tokenId:5})),{code:"no_hint"});
  const invalid=JSON.parse(await fixture());invalid.answerIndex.город=[999];
  await assert.rejects(decodePuzzle(new TextEncoder().encode(JSON.stringify(invalid))),{code:"invalid_artifact"});
});

test("section metadata is structural only and heading tokens remain masked",async()=>{
  const artifact=JSON.parse(await fixture());
  artifact.tokens[0].whitespaceAfter="\n\n";
  artifact.tokens[3].whitespaceAfter="\n\n";
  artifact.tokens.push({id:4,text:"История",pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:"\n\n"},
                       {id:5,text:"События",pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:""});
  artifact.answerIndex.история=[4];artifact.answerIndex.события=[5];
  artifact.hintEligibleTokenIds=[4,5];
  artifact.sections=[{startTokenId:4,endTokenId:5,level:2}];
  const encode=p=>new TextEncoder().encode(JSON.stringify(p));
  const puzzle=await decodePuzzle(encode(artifact)),state=initialState();
  const view=publicView("id","2026-12-13",puzzle,state);
  assert.deepEqual(view.sections,artifact.sections);
  assert.equal(view.tokens[4].display,"███████");
  assert.ok(!JSON.stringify(view).includes("История"));
  apply(puzzle,state,normalizeAction("guess",{requestId:"heading-1",guess:"история"}));
  assert.equal(publicView("id","2026-12-13",puzzle,state).tokens[4].display,"История");
  assert.equal(state.won,false);
  for(const section of [{startTokenId:0,endTokenId:1,level:2},
                        {startTokenId:4,endTokenId:6,level:2},
                        {startTokenId:4,endTokenId:5,level:1}]){
    await assert.rejects(decodePuzzle(encode({...artifact,sections:[section]})),{code:"invalid_artifact"});
  }
});


test("history match coordinates include words already opened by another guess",async()=>{
  const artifact=JSON.parse(await fixture());
  artifact.tokens.push({id:4,text:"дорога",pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:" "},
                       {id:5,text:"пути",pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:""});
  artifact.answerIndex.дорога=[4,5];artifact.answerIndex.пути=[5];
  artifact.answerIndex.путь=[4,5];artifact.hintEligibleTokenIds=[4,5];
  const p=await decodePuzzle(new TextEncoder().encode(JSON.stringify(artifact))),s=initialState();
  const first=normalizeAction("guess",{requestId:"nav-0001",guess:"пути"});
  apply(p,s,first);
  const second=normalizeAction("guess",{requestId:"nav-0002",guess:"дорога"});
  apply(p,s,second);
  const view=publicView("id","2026-12-13",p,s);
  assert.deepEqual(view.history[1].revealed,[4]);
  assert.deepEqual(view.history[1].matched,[4,5]);
  apply(p,s,normalizeAction("guess",{requestId:"nav-0003",guess:"путь"}));
  assert.deepEqual(publicView("id","2026-12-13",p,s).history[2].matched,[4,5]);
  assert.equal(s.events[2].outcome,"known");
  assert.equal(s.events[2].matched,undefined);
});


test("grouped v2 artifact has identical gameplay and rejects malformed groups",async()=>{
  const raw=await readFile(new URL("../../datasets/fixtures/puzzle-v2-grouped.json",import.meta.url));
  const encode=p=>new TextEncoder().encode(JSON.stringify(p));
  const old=await decodePuzzle(await fixture()),p=await decodePuzzle(raw);
  assert.deepEqual(p,old);
  const a=initialState(),b=initialState(),now=new Date("2026-12-13T12:00:00Z");
  for(const [requestId,guess] of [["request-1","constructor"],["request-2","город"]]){
    const action=normalizeAction("guess",{requestId,guess});
    assert.equal(apply(old,a,action,now),apply(p,b,action,now));
    assert.deepEqual(a,b);
    assert.deepEqual(publicView("id","2026-12-13",old,a),publicView("id","2026-12-13",p,b));
  }
  const doc=JSON.parse(raw);
  for(const broken of [
    {...doc,answerIndex:null},
    {...doc,answerGroups:[...doc.answerGroups,doc.answerGroups[0]]},
    {...doc,answerGroups:[{surfaces:["город"],tokenIds:[999]}]},
    {...doc,answerGroups:[{surfaces:["город"],tokenIds:[0,0]}]},
    {...doc,answerGroups:[{surfaces:["город"],tokenIds:[null]}]},
    {...doc,answerGroups:[{surfaces:["город"],tokenIds:[0],extra:true}]},
    {...doc,answerGroups:[{surfaces:Array.from({length:1001},(_,i)=>"key"+i),tokenIds:Array.from({length:1000},(_,i)=>i)}]},
  ])await assert.rejects(decodePuzzle(encode(broken)),{code:"invalid_artifact"});
});


test("revision replay recomputes guesses, duplicates and preserves hint spend",async()=>{
  const artifact=JSON.parse(await fixture());
  artifact.tokens.push({id:4,text:"дорога",pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:" "},
                       {id:5,text:"дом",pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:""});
  artifact.answerIndex.дорога=[4];artifact.answerIndex.дом=[5];
  artifact.hintEligibleTokenIds=[4,5];
  const encode=p=>new TextEncoder().encode(JSON.stringify(p));
  const old=await decodePuzzle(encode(artifact)),state=initialState(),now=new Date("2026-12-13T12:00:00Z");
  apply(old,state,normalizeAction("guess",{requestId:"guess-001",guess:"путь"}),now);
  apply(old,state,normalizeAction("guess",{requestId:"guess-002",guess:"путь"}),now);
  apply(old,state,normalizeAction("hint",{requestId:"hint-0001",tokenId:5}),now);
  const updated=structuredClone(artifact);
  updated.answerIndex.путь=[4];
  updated.source.revisionId++;
  const next=await decodePuzzle(encode(updated));
  const replay=replayRevision(old,next,state);
  assert.deepEqual(replay.events.map(e=>e.outcome),["hit","duplicate","hint"]);
  assert.deepEqual(replay.revealed,[4,5]);
  assert.deepEqual(counts(replay),{guesses:1,hints:1});
  assert.equal(replay.won,false);
  assert.deepEqual(replay.events.map(e=>e.requestId),state.events.map(e=>e.requestId));
  // Changed text in the block must not transfer the old hint by position.
  updated.tokens[5].text="лес";delete updated.answerIndex.дом;updated.answerIndex.лес=[5];
  const changed=await decodePuzzle(encode(updated)),again=replayRevision(old,changed,state);
  assert.deepEqual(again.revealed,[4]);
  assert.deepEqual(again.events[2].revealed,[]);
  assert.equal(counts(again).hints,1);
  assert.equal(again.events[2].tokenId,undefined);
  assert.deepEqual(replayRevision(old,next,state),replay);
  assert.deepEqual(state.revealed,[5]);
});

test("revision replay preserves wins for the same article only",async()=>{
  const old=await decodePuzzle(await fixture()),state=initialState(),now=new Date("2026-12-13T12:00:00Z");
  apply(old,state,normalizeAction("guess",{requestId:"guess-win",guess:"город"}),now);
  assert.equal(state.won,true);
  const artifact=JSON.parse(await fixture());
  artifact.answerIndex.город=[0]; // remove the former body correspondence
  artifact.source.revisionId++;
  const next=await decodePuzzle(new TextEncoder().encode(JSON.stringify(artifact)));
  const replay=replayRevision(old,next,state);
  assert.equal(replay.won,true);
  assert.equal(replay.wonAt,state.wonAt);
  assert.deepEqual(replay.revealed,[0]);
  assert.equal(counts(replay).guesses,1);
  assert.equal(replayRevision(old,{...next,source:{...next.source,article:"другая статья"}},state),null);
});


test("shared artifact boundary rejects malformed data in v1 and v2",async()=>{
  const cases=JSON.parse(await readFile(new URL("../../contracts/invalid-artifacts.json",import.meta.url),"utf8"));
  for(const {name,artifact,computeSourceHash} of cases){
    if(computeSourceHash)artifact.compilation.sourceTextSha256=await (await import("../game.mjs")).sha256(
      artifact.tokens.map(t=>t.text+t.whitespaceAfter).join(""));
    const grouped={...artifact,schemaVersion:2,answerGroups:Object.entries(artifact.answerIndex).map(([surface,tokenIds])=>({surfaces:[surface],tokenIds}))};
    delete grouped.answerIndex;
    for(const doc of [artifact,grouped])await assert.rejects(
      decodePuzzle(new TextEncoder().encode(JSON.stringify(doc))),{code:"invalid_artifact"},name);
  }
});


test("permanent session limit differs from temporary rate limit and allows idempotent retry",async()=>{
  const p=await decodePuzzle(await fixture()),s=initialState(),now=new Date("2026-12-13T12:00:00Z");
  for(let i=0;i<1000;i++){
    const a=normalizeAction("guess",{requestId:"limit-"+String(i).padStart(4,"0"),guess:"unknown"+i});
    apply(p,s,a,new Date(+now+i*61000));
  }
  const last=s.events.at(-1),clock=new Date(+now+1000*61000);
  assert.throws(()=>apply(p,s,normalizeAction("guess",{requestId:"limit-new",guess:"город"}),clock),{code:"session_limit",status:409});
  assert.equal(apply(p,s,normalizeAction("guess",{requestId:last.requestId,guess:last.guess}),clock),false);
  assert.equal(s.events.length,1000);
  const recent=initialState();
  for(let i=0;i<60;i++)apply(p,recent,normalizeAction("guess",{requestId:"recent-"+String(i).padStart(3,"0"),guess:"unknown"+i}),now);
  assert.throws(()=>apply(p,recent,normalizeAction("guess",{requestId:"recent-new",guess:"город"}),now),{code:"rate_limit",status:429});
  assert.equal(apply(p,recent,normalizeAction("guess",{requestId:"recent-new",guess:"город"}),new Date(+now+61000)),true);
});
