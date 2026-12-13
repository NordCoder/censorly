import type { GameView, PublicToken } from "../../shared/api/game";
import { textRuns, wordLength, type WordLength } from "./presentation";

function Word({ token, active, lengthMode }: { token: PublicToken; active: boolean; lengthMode: WordLength }) {
  const length = wordLength(token, lengthMode);
  return <><span data-token-id={token.id} className={"word" + (active ? " word-highlight" : "") + (!token.revealed ? " word-hidden" : "") + (Array.from(token.display).length > 24 ? " word-long" : "")}
    aria-label={!token.revealed ? ["Скрытое слово", length === undefined ? "" : "Букв: " + length, token.display.replace(/█/g, "")].filter(Boolean).join(", ") : undefined}>
    {textRuns(token).map((run, i) => run.masked
      ? <span className="redaction" key={i} aria-hidden="true"><span>{run.text.replace(/█/g, "н")}</span></span>
      : <span key={i}>{run.text}</span>)}
    {length !== undefined && length > 0 && <sup className="word-length" aria-hidden="true">{length}</sup>}
  </span>{token.whitespaceAfter}</>;
}

export function Article({ view, highlighted, lengthMode }: { view: GameView; highlighted: number[]; lengthMode: WordLength }) {
  const titleIds = new Set(view.titleTokenIds);
  const hits = new Set(highlighted);
  const title = view.tokens.filter(t => titleIds.has(t.id));
  const body = view.tokens.filter(t => !titleIds.has(t.id));
  return <article className="article" lang={view.language} aria-label="Текст задания">
    <h1 className="article-title" data-testid="article-title">{title.map(t => <Word key={t.id} token={{...t, whitespaceAfter: t.whitespaceAfter.replace(/\n/g, "")}} active={hits.has(t.id)} lengthMode={lengthMode}/>)}</h1>
    <div className="article-body">{body.map(t => <Word key={t.id} token={t} active={hits.has(t.id)} lengthMode={lengthMode}/>)}</div>
  </article>;
}
