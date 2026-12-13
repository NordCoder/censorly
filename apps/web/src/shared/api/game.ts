export type Language = "ru" | "en";
export type PublicToken = { id: number; display: string; revealed: boolean; whitespaceAfter: string; letterCount?: number; hiddenLetterCount?: number; hintLocked?: boolean; hintAvailable?: boolean };
export type GameEvent = { requestId: string; kind: "guess" | "hint"; guess?: string; outcome: "miss" | "hit" | "known" | "duplicate" | "hint"; revealed: number[]; matched?: number[]; at: string };
export type ArticleSection = { startTokenId: number; endTokenId: number; level: number };
export type GameView = {
  id: string; language: Language; date: string; revision?: number; tokens: PublicToken[];
  titleTokenIds: number[]; sections?: ArticleSection[]; history: GameEvent[]; guessCount: number;
  hintsUsed: number; hintsLimit: number; revealedCount: number; hiddenCount: number; won: boolean;
  source?: { provider: string; article: string; revisionId: number; license: string; url?: string };
};
export type ActionDelta = Pick<GameView, "id" | "tokens" | "guessCount" | "hintsUsed" | "hintsLimit" | "revealedCount" | "hiddenCount" | "won"> & {
  kind: "delta"; baseRevision: number; revision: number; event: GameEvent;
};
export function mergeAction(previous: GameView, response: GameView | ActionDelta): GameView {
  if (!("kind" in response)) return response;
  if (response.kind !== "delta" || response.id !== previous.id ||
      response.baseRevision !== previous.revision || response.revision !== response.baseRevision + 1 ||
      response.won || previous.won || previous.history.some(e=>e.requestId===response.event.requestId)) {
    throw new Error("Action delta does not match local revision");
  }
  // Copy the token array only if something actually changes. Misses and
  // duplicates retain its identity, so React can skip the article entirely.
  let tokens = previous.tokens;
  if (response.tokens.length) {
    tokens = tokens.slice();
    for (const token of response.tokens) {
      if (!Number.isInteger(token.id) || !tokens[token.id] || !token.revealed) throw new Error("Invalid token patch");
      tokens[token.id] = token;
    }
  }
  if (previous.hintsUsed < previous.hintsLimit && response.hintsUsed >= response.hintsLimit) {
    tokens = tokens.map(t=>t.hintAvailable ? {...t,hintAvailable:false} : t);
  }
  const {kind: _kind, baseRevision: _base, event, tokens: _patch, ...summary}=response;
  return {...previous,...summary,tokens,history:[...previous.history,event]};
}
export type PuzzleEntry = { language: Language; date: string; number: number; status: "solved" | "in_progress" | "unsolved" };
export type Archive = { entries: PuzzleEntry[] };
export type Stats = { started: number; won: number; guesses: number; hints: number };
export type Action = { requestId: string; kind: "guess"; guess: string } | { requestId: string; kind: "hint"; tokenId: number };

export class ApiError extends Error {
  constructor(public status: number, public code: string) { super(code); }
}

async function request<T>(path: string, method: "GET" | "POST" = "GET", data?: unknown, signal?: AbortSignal): Promise<T> {
  const res = await fetch("/api/v1/" + path, {
    method, credentials: "same-origin", cache: "no-store", signal,
    ...(data === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({})) as { error?: string };
    throw new ApiError(res.status, body.error || "http_error");
  }
  return res.json() as Promise<T>;
}
export const api = {
  archive: (lang: Language, signal?: AbortSignal) => request<Archive>("archive?lang=" + lang, "GET", undefined, signal),
  start: (language: Language, number: number, signal?: AbortSignal) => request<GameView>("sessions", "POST", { language, number }, signal),
  game: (id: string, signal?: AbortSignal) => request<GameView>("sessions/" + encodeURIComponent(id), "GET", undefined, signal),
  act: (id: string, action: Action, revision?: number) => request<GameView | ActionDelta>("sessions/" + encodeURIComponent(id) + (action.kind === "guess" ? "/guesses" : "/hints") + (revision === undefined ? "" : "?since="+revision), "POST", {
    requestId: action.requestId, ...(action.kind === "guess" ? { guess: action.guess } : { tokenId: action.tokenId }),
  }),
  stats: (signal?: AbortSignal) => request<Stats>("stats", "GET", undefined, signal),
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "not_found": return "Задание не найдено.";
      case "hint_locked": return "Это ключевое слово нельзя открыть подсказкой.";
      case "rate_limit": return "Слишком много попыток. Попробуйте чуть позже.";
      case "session_limit": return "Достигнут предел размера или числа действий этой игры. Прогресс сохранён.";
      case "revision_search_limit": return "Слишком много прежних версий. Автоматический перенос остановлен; старые игры сохранены.";
      case "no_hint": return "Доступных подсказок больше нет.";
      case "game_finished": return "Игра уже завершена.";
      case "invalid_request": return "Проверьте введённое слово.";
      case "origin_forbidden": return "Не удалось подтвердить адрес приложения.";
      case "backend_unavailable": return "Игровой сервер пока недоступен.";
      case "revision_changed": return "Статья обновилась. Откройте задание заново — подтверждённый прогресс сохранён.";
      case "revision_replay_too_large": return "Не удалось безопасно перенести прогресс. Старая игра сохранена.";
      case "conflict": return "Состояние игры изменилось. Обновите страницу.";
    }
  }
  return "Не удалось связаться с сервером. Попробуйте ещё раз.";
}
