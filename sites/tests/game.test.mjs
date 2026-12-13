import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {apply,decodePuzzle,initialState,mask,normalize,normalizeAction,publicView} from "../game.mjs";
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
test("hint is single body token and artifact validation fails closed",async()=>{
  const p=await decodePuzzle(await fixture()),s=initialState();
  p.hintEligibleTokenIds=[2];
  apply(p,s,normalizeAction("hint",{requestId:"request-1"}));
  assert.deepEqual(s.revealed,[2]);assert.equal(s.won,false);
  assert.throws(()=>apply(p,s,normalizeAction("hint",{requestId:"request-2"})),{code:"no_hint"});
  const invalid=JSON.parse(await fixture());invalid.answerIndex.город=[999];
  await assert.rejects(decodePuzzle(new TextEncoder().encode(JSON.stringify(invalid))),{code:"invalid_artifact"});
});
