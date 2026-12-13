import { describe, expect, it } from "vitest";
import { completion, textRuns, visibleHistory, formatDate, wordLength } from "./presentation";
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
