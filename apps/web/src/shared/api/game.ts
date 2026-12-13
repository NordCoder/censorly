export type Language = "ru" | "en";
export type PublicToken = { id: number; display: string; revealed: boolean; whitespaceAfter: string; letterCount?: number; hiddenLetterCount?: number };
export type GameEvent = { requestId: string; kind: "guess" | "hint"; guess?: string; outcome: "miss" | "hit" | "known" | "duplicate" | "hint"; revealed: number[]; at: string };
export type GameView = {
  id: string; language: Language; date: string; tokens: PublicToken[];
  titleTokenIds: number[]; history: GameEvent[]; guessCount: number;
  hintsUsed: number; hintsLimit: number; revealedCount: number; hiddenCount: number; won: boolean;
  source?: { provider: string; article: string; revisionId: number; license: string; url?: string };
};
export type Archive = { today: string; entries: { language: Language; date: string }[]; scheduled?: { date: string }[] };
export type Stats = { started: number; won: number; guesses: number; hints: number };
export type Action = { requestId: string; kind: "guess" | "hint"; guess?: string };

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
  start: (language: Language, date: string, signal?: AbortSignal) => request<GameView>("sessions", "POST", { language, date }, signal),
  game: (id: string, signal?: AbortSignal) => request<GameView>("sessions/" + encodeURIComponent(id), "GET", undefined, signal),
  act: (id: string, action: Action) => request<GameView>("sessions/" + encodeURIComponent(id) + (action.kind === "guess" ? "/guesses" : "/hints"), "POST", {
    requestId: action.requestId, ...(action.kind === "guess" ? { guess: action.guess } : {}),
  }),
  stats: (signal?: AbortSignal) => request<Stats>("stats", "GET", undefined, signal),
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "not_found": return "Задание ещё не опубликовано.";
      case "rate_limit": return "Слишком много попыток. Попробуйте чуть позже.";
      case "no_hint": return "Доступных подсказок больше нет.";
      case "game_finished": return "Игра уже завершена.";
      case "invalid_request": return "Проверьте введённое слово.";
      case "origin_forbidden": return "Не удалось подтвердить адрес приложения.";
      case "backend_unavailable": return "Игровой сервер пока недоступен.";
      case "conflict": return "Состояние игры изменилось. Обновите страницу.";
    }
  }
  return "Не удалось связаться с сервером. Попробуйте ещё раз.";
}
