import type { GameEvent, GameView, PublicToken } from "../../shared/api/game";

export type TextRun = { masked: boolean; text: string };
export function textRuns(token: PublicToken): TextRun[] {
  if (token.revealed) return [{ masked: false, text: token.display }];
  const runs: TextRun[] = [];
  for (const char of token.display) {
    const masked = char === "█";
    const last = runs[runs.length - 1];
    if (last && last.masked === masked) last.text += char;
    else runs.push({ masked, text: char });
  }
  return runs;
}
export type WordLength = "off" | "total" | "hidden";
export function wordLength(token: PublicToken, mode: WordLength): number | undefined {
  if (token.revealed || mode === "off") return undefined;
  const masked = token.display.match(/█/g)?.length ?? 0;
  if (mode === "hidden") return token.hiddenLetterCount ?? masked;
  return token.letterCount ?? masked + (token.display.match(/\p{L}/gu)?.length ?? 0);
}
export function completion(view: Pick<GameView, "revealedCount" | "hiddenCount">): number {
  return view.hiddenCount ? Math.max(0, Math.min(100, Math.round(view.revealedCount / view.hiddenCount * 100))) : 0;
}
export function formatDate(date: string, short = false): string {
  return new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", ...(short ? {} : { year: "numeric" }), timeZone: "UTC" }).format(new Date(date + "T12:00:00Z"));
}
export function occurrenceIds(event: GameEvent): number[] {
  return [...new Set(event.matched ?? event.revealed)].sort((a,b)=>a-b);
}
export function stepOccurrence(index: number, count: number, direction: -1 | 1): number {
  return Math.max(0, Math.min(count-1,index+direction));
}
export function visibleHistory(events: GameEvent[], filter: "all" | "hits"): GameEvent[] {
  return events.filter(e => e.outcome !== "duplicate" && (filter === "all" || occurrenceIds(e).length > 0)).slice().reverse();
}
export function eventDescription(event: GameEvent): string {
  if (event.kind === "hint") return "Подсказка";
  if (event.outcome === "known") return "Уже открыто";
  if (event.outcome === "duplicate") return "Уже вводили";
  return event.revealed.length ? "+" + event.revealed.length : "0";
}
