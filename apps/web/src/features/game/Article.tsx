import type { GameView, PublicToken } from "../../shared/api/game";
import { Icon } from "../../shared/ui/Icon";
import { textRuns, wordLength, type WordLength } from "./presentation";

function Word({ token, active, lengthMode, selecting, onHint }: { token: PublicToken; active: boolean; lengthMode: WordLength; selecting: boolean; onHint: (id: number) => void }) {
  const length = wordLength(token, lengthMode);
  const locked = !token.revealed && token.hintLocked;
  const selectable = selecting && !token.revealed && token.hintAvailable;
  const label = ["Скрытое слово", length === undefined ? "" : "Букв: " + length, token.display.replace(/█/g, ""), locked ? "Защищено от подсказки" : ""].filter(Boolean).join(", ");
  const content = <>{textRuns(token).map((run, i) => run.masked
      ? <span className="redaction" key={i} aria-hidden="true"><span>{run.text.replace(/█/g, "н")}</span></span>
      : <span key={i}>{run.text}</span>)}
    {length !== undefined && length > 0 && <sup className="word-length" aria-hidden="true">{length}</sup>}
    {locked && <Icon name="lock" className="word-lock" width="12" height="12"/>}</>;
  const className = "word" + (active ? " word-highlight" : "") + (!token.revealed ? " word-hidden" : "") + (Array.from(token.display).length > 24 ? " word-long" : "") + (locked ? " word-locked" : "");
  return <>{selectable
    ? <button type="button" className={className+" hint-target"} data-token-id={token.id} aria-label={"Открыть слово "+(token.id+1)+" подсказкой"} onClick={()=>onHint(token.id)}>{content}</button>
    : <span data-token-id={token.id} className={className} aria-label={!token.revealed ? label : undefined} title={locked ? "Ключевое слово — только самостоятельная догадка" : undefined}>{content}</span>}
    {token.whitespaceAfter}</>;
}

export function Article({ view, highlighted, lengthMode, selecting, onHint }: { view: GameView; highlighted: number[]; lengthMode: WordLength; selecting: boolean; onHint: (id: number) => void }) {
  const titleIds = new Set(view.titleTokenIds), hits = new Set(highlighted);
  const render = (t: PublicToken) => <Word key={t.id} token={t} active={hits.has(t.id)} lengthMode={lengthMode} selecting={selecting} onHint={onHint}/>;
  return <article className={"article"+(selecting?" hint-selection":"")} lang={view.language} aria-label="Текст задания">
    <h1 className="article-title" data-testid="article-title">{view.tokens.filter(t=>titleIds.has(t.id)).map(t=>render({...t,whitespaceAfter:t.whitespaceAfter.replace(/\n/g,"")}))}</h1>
    <div className="article-body">{view.tokens.filter(t=>!titleIds.has(t.id)).map(render)}</div>
  </article>;
}
