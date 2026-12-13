import { describe, expect, it } from "vitest";
import { completion, textRuns, visibleHistory, formatDate, wordLength, occurrenceIds, stepOccurrence } from "./presentation";
import type { GameEvent } from "../../shared/api/game";

describe("spoiler-safe display", () => {
  it("preserves ending and code point mask lengths", () => {
    expect(textRuns({ id: 1, display: "█████ами", revealed: false, whitespaceAfter: " " })).toEqual([
      {masked: true, text:"█████"}, {masked:false,text:"ами"},
    ]);
    expect(textRuns({id: 2,display:"a█",revealed:true,whitespaceAfter:""})).toEqual([{masked:false,text:"a█"}]);
  });
  it("bounds completion", () => {
    expect(completion({ revealedCount: 2, hiddenCount: 3 })).toBe(67);
    expect(completion({ revealedCount: 0, hiddenCount: 0 })).toBe(0);
  });
  it("filters history without mutation", () => {
    const events: GameEvent[] = [
      { requestId:"a",kind:"guess",guess:"cat",outcome:"miss",revealed:[],at:"" },
      { requestId:"b",kind:"guess",guess:"dog",outcome:"hit",revealed:[1,2],at:"" },
      { requestId:"c",kind:"guess",guess:"dog",outcome:"duplicate",revealed:[],at:"" },
    ];
    expect(visibleHistory(events,"all").map(x=>x.requestId)).toEqual(["b","a"]);
    expect(visibleHistory(events,"hits").map(x=>x.requestId)).toEqual(["b"]);
    expect(events[0].requestId).toBe("a");
  });
  it("formats UTC publication dates", () => expect(formatDate("2026-12-13")).toContain("13 декабря"));
});


it("word length respects visibility and visible endings", () => {
  const hidden = { id: 1, display: "███ами", revealed: false, whitespaceAfter: " ", letterCount: 5, hiddenLetterCount: 2 };
  expect(wordLength(hidden, "off")).toBeUndefined();
  expect(wordLength(hidden, "total")).toBe(5);
  expect(wordLength(hidden, "hidden")).toBe(2);
  expect(wordLength({ ...hidden, revealed: true }, "total")).toBeUndefined();
});


import { mergeAction, type GameView, type ActionDelta } from "../../shared/api/game";
it("reconciles patches without replacing unchanged tokens or duplicating events",()=>{
  const base: GameView={id:"session",language:"ru",date:"2026-12-13",revision:0,
    tokens:[{id:0,display:"██",revealed:false,whitespaceAfter:"",hintAvailable:true}],
    titleTokenIds:[0],history:[],guessCount:0,hintsUsed:0,hintsLimit:3,revealedCount:0,hiddenCount:1,won:false};
  const patch: ActionDelta={kind:"delta",id:base.id,baseRevision:0,revision:1,tokens:[],
    event:{requestId:"request-1",kind:"guess",guess:"miss",outcome:"miss",revealed:[],at:""},
    guessCount:1,hintsUsed:0,hintsLimit:3,revealedCount:0,hiddenCount:1,won:false};
  const next=mergeAction(base,patch);
  expect(next.tokens).toBe(base.tokens);
  expect(next.history).toEqual([patch.event]);
  expect(()=>mergeAction(next,patch)).toThrow();
  expect(()=>mergeAction(base,{...patch,id:"different"})).toThrow();
  const lastHint=mergeAction({...base,hintsUsed:2},{...patch,hintsUsed:3});
  expect(lastHint.tokens[0].hintAvailable).toBe(false);
  expect(base.tokens[0].hintAvailable).toBe(true);
  expect(mergeAction(next,base)).toBe(base);
});


it("navigates unique occurrences in document order, including previously opened matches",()=>{
  const e: GameEvent={requestId:"memory",kind:"guess",guess:"город",outcome:"known",revealed:[],matched:[7,2,7,5],at:""};
  expect(occurrenceIds(e)).toEqual([2,5,7]);
  expect(visibleHistory([e],"hits")).toEqual([e]);
  expect(stepOccurrence(0,3,-1)).toBe(0);
  expect(stepOccurrence(0,3,1)).toBe(1);
  expect(stepOccurrence(2,3,1)).toBe(2);
});
