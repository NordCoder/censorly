import { describe,expect,it } from "vitest";
import type { Action, GameView } from "../api/game";
import { publicSnapshot,reconcile,reserve,eventConfirmed,discard,MAX_QUEUE,QueueCapacityError } from "./gameStorage";

const view=(id="session-a",revision=0):GameView=>({
  id,language:"ru",date:"2026-12-13",revision,
  tokens:[{id:0,display:"████",revealed:false,whitespaceAfter:""}],
  titleTokenIds:[0],history:[],guessCount:0,hintsUsed:0,hintsLimit:3,
  revealedCount:0,hiddenCount:1,won:false,
});
const a:Action={kind:"guess",requestId:"request-1",guess:"слово"};
const b:Action={kind:"hint",requestId:"request-2",tokenId:1};

describe("durable public session journal",()=>{
  it("strips private fields even on nested objects and unfinished source",()=>{
    const v=view();
    Object.assign(v,{answerIndex:{слово:[0]},source:{article:"тайна"},owner:"secret"});
    Object.assign(v.tokens[0],{text:"тайна",lemma:"тайна"});
    const clean=publicSnapshot(v);
    expect(JSON.stringify(clean)).not.toMatch(/тайна|answerIndex|owner|secret|lemma/);
    expect(clean.tokens[0].display).toBe("████");
  });
  it("appends a second action without replacing the head",()=>{
    const first=reserve(undefined,view(),a);
    const queued=reserve(first,view(),b);
    expect(queued.pending).toEqual(a);
    expect(queued.queue).toEqual([a,b]);
    const v=view("session-a",1);
    v.history=[{requestId:a.requestId,kind:"guess",guess:"слово",outcome:"miss",revealed:[],at:"2026-12-13"}];
    expect(eventConfirmed(v,a)).toBe(true);
    expect(reconcile(first,v).pending).toBeNull();
    expect(reserve(first,v,b).pending).toEqual(b);
    expect(reconcile(queued,v).queue).toEqual([b]);
  });
  it("keeps the original request on reload and isolates session IDs",()=>{
    const first=reserve(undefined,view(),a);
    expect(reconcile(first,view()).pending).toEqual(a);
    expect(reconcile(first,view("new-revision")).pending).toBeNull();
  });
  it("does not roll back a newer snapshot or clear an unrelated action",()=>{
    const saved=reserve(undefined,view("session-a",3),b);
    const result=reconcile(saved,view("session-a",1),a.requestId);
    expect(result.view.revision).toBe(3);
    expect(result.pending).toEqual(b);
    expect(reconcile(result,view("session-a",3),b.requestId).pending).toBeNull();
  });
  it("does not send an action already in confirmed history or won game",()=>{
    const v=view();
    v.history=[{requestId:a.requestId,kind:"guess",outcome:"hit",revealed:[0],at:"2026-12-13"}];
    expect(reserve(undefined,v,a).pending).toBeNull();
    expect(reserve(undefined,{...v,won:true},b).pending).toBeNull();
  });
});

it("upgrades the old journal in place, preserving the original head",()=>{
  const legacy={id:"session-a",view:view(),pending:a,updatedAt:0};
  expect(reconcile(legacy,view()).queue).toEqual([a]);
  expect(reserve(legacy,view(),b).queue).toEqual([a,b]);
  expect(reserve(legacy,view(),a).queue).toEqual([a]);
});
it("bounds the queue and discards only explicitly selected IDs",()=>{
  let record=reserve(undefined,view(),a);
  for(let i=1;i<MAX_QUEUE;i++)record=reserve(record,view(),{...a,requestId:"queue-"+i});
  expect(record.queue).toHaveLength(MAX_QUEUE);
  expect(()=>reserve(record,view(),b)).toThrow(QueueCapacityError);
  expect(discard(record,view(),[a.requestId]).queue).toHaveLength(MAX_QUEUE-1);
  expect(discard(record,view("new-revision"),[a.requestId]).queue).toEqual([]);
});
