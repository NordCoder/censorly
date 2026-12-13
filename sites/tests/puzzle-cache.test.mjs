import test from "node:test";
import assert from "node:assert/strict";
import {PuzzleCache,puzzleWeight} from "../puzzle-cache.mjs";

const puzzle=(index)=>({tokens:[{text:"слово",pos:"NOUN",whitespaceAfter:"",visibleRanges:[]}],
  titleTokenIds:[0],hintEligibleTokenIds:[],answerIndex:index});
test("shared v2 posting arrays have lower estimated retained weight",()=>{
  const ids=Array.from({length:100},(_,i)=>i);
  const expanded=puzzle({a:[...ids],b:[...ids],c:[...ids]});
  const grouped=puzzle({a:ids,b:ids,c:ids});
  assert.ok(puzzleWeight(grouped,100)<puzzleWeight(expanded,100));
});
test("a tiny wire artifact can exceed the object weight budget",()=>{
  const ids=[0],p=puzzle(Object.fromEntries(Array.from({length:100},(_,i)=>["word"+i,ids])));
  const cache=new PuzzleCache({maxWire:1000,maxWeight:4000});
  assert.equal(cache.put("oversized",p,100),false);
  assert.equal(cache.entries.size,0);
});
test("LRU honors independent wire, weight and entry budgets",()=>{
  const p=puzzle({word:[0]});
  const w=puzzleWeight(p,100);
  const cache=new PuzzleCache({maxEntries:4,maxWire:1000,maxWeight:2*w});
  assert.equal(cache.put("a",p,100),true);
  assert.equal(cache.put("b",p,100),true);
  assert.equal(cache.get("a"),p);
  assert.equal(cache.put("c",p,100),true);
  assert.equal(cache.get("b"),undefined);
  assert.equal(cache.get("a"),p);
  assert.equal(cache.weight,2*w);
  assert.equal(cache.wire,200);
  assert.equal(cache.put("a",p,100),false);
  assert.equal(cache.weight,2*w);
  const wire=new PuzzleCache({maxWire:150});
  wire.put("a",p,100);wire.put("b",p,100);
  assert.equal(wire.get("a"),undefined);
  assert.equal(wire.wire,100);
});
