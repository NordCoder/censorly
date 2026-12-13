import { memo, type ReactNode } from "react";
import type { GameView, PublicToken } from "../../shared/api/game";
import { Icon } from "../../shared/ui/Icon";
import { textRuns, wordLength, type WordLength } from "./presentation";

const Word = memo(function Word({ token, active, current, lengthMode, selecting, onHint }: { token: PublicToken; active: boolean; current: boolean; lengthMode: WordLength; selecting: boolean; onHint: (id: number) => void }) {
  const length = wordLength(token, lengthMode);
  const locked = !token.revealed && token.hintLocked;
  const selectable = selecting && !token.revealed && token.hintAvailable;
  const label = ["Скрытое слово", length === undefined ? "" : "Букв: " + length, token.display.replace(/█/g, ""), locked ? "Защищено от подсказки" : ""].filter(Boolean).join(", ");
  const content = <>{textRuns(token).map((run, i) => run.masked
      ? <span className="redaction" key={i} aria-hidden="true"><span>{run.text.replace(/█/g, "н")}</span></span>
      : <span key={i}>{run.text}</span>)}
    {length !== undefined && length > 0 && <sup className="word-length" aria-hidden="true">{length}</sup>}
    {locked && <Icon name="lock" className="word-lock" width="12" height="12"/>}</>;
  const className = "word" + (active ? " word-highlight" : "") + (current ? " word-current" : "") + (!token.revealed ? " word-hidden" : "") + (Array.from(token.display).length > 24 ? " word-long" : "") + (locked ? " word-locked" : "");
  return <>{selectable
    ? <button type="button" className={className+" hint-target"} data-token-id={token.id} aria-label={"Открыть слово "+(token.id+1)+" подсказкой"} onClick={()=>onHint(token.id)}>{content}</button>
    : <span data-token-id={token.id} className={className} aria-label={!token.revealed ? label : undefined} title={locked ? "Ключевое слово — только самостоятельная догадка" : undefined}>{content}</span>}
    {token.whitespaceAfter}</>;
}, (a,b)=>a.active===b.active && a.current===b.current && a.lengthMode===b.lengthMode && a.selecting===b.selecting &&
  (!b.selecting || a.onHint===b.onHint) && (a.token===b.token || (
    a.token.id===b.token.id && a.token.display===b.token.display && a.token.revealed===b.token.revealed &&
    a.token.whitespaceAfter===b.token.whitespaceAfter && a.token.letterCount===b.token.letterCount &&
    a.token.hiddenLetterCount===b.token.hiddenLetterCount && a.token.hintLocked===b.token.hintLocked &&
    a.token.hintAvailable===b.token.hintAvailable)));

export const Article = memo(function Article({ view, highlighted, currentId, lengthMode, selecting, onHint }: { view: GameView; highlighted: number[]; currentId?: number; lengthMode: WordLength; selecting: boolean; onHint: (id: number) => void }) {
  const titleIds = new Set(view.titleTokenIds), hits = new Set(highlighted);
  const render = (t: PublicToken) => <Word key={t.id} token={t} active={hits.has(t.id)} current={currentId===t.id} lengthMode={lengthMode} selecting={selecting} onHint={onHint}/>;
  const blocks: ReactNode[] = [];
  let cursor = view.titleTokenIds.length;
  const paragraph = (start: number, end: number) => {
    if (start >= end) return;
    blocks.push(<div className="article-prose" key={"p"+start}>{view.tokens.slice(start,end).map((token,i)=>render(i===end-start-1 ? {...token,whitespaceAfter:token.whitespaceAfter.trimEnd()} : token))}</div>);
  };
  for (const section of view.sections ?? []) {
    const {startTokenId:start,endTokenId:end,level}=section;
    if (start < cursor || end <= start || end > view.tokens.length || level < 2 || level > 6) continue;
    paragraph(cursor,start);
    const Heading = ("h"+level) as "h2"|"h3"|"h4"|"h5"|"h6";
    blocks.push(<Heading className={"article-section level-"+level} key={"h"+start}>{view.tokens.slice(start,end).map((token,i)=>render(i===end-start-1 ? {...token,whitespaceAfter:""} : token))}</Heading>);
    cursor=end;
  }
  paragraph(cursor,view.tokens.length);
  return <article className={"article"+(selecting?" hint-selection":"")} lang={view.language} aria-label="Текст задания">
    <h1 className="article-title" data-testid="article-title">{view.tokens.filter(t=>titleIds.has(t.id)).map(t=>render({...t,whitespaceAfter:t.whitespaceAfter.replace(/\n/g,"")}))}</h1>
    <div className="article-body">{blocks}</div>
  </article>;
}, (a,b)=>a.currentId===b.currentId && a.view.tokens===b.view.tokens && a.view.language===b.view.language &&
  a.view.titleTokenIds===b.view.titleTokenIds && a.view.sections===b.view.sections &&
  a.lengthMode===b.lengthMode && a.selecting===b.selecting && (!b.selecting || a.onHint===b.onHint) &&
  a.highlighted.length===b.highlighted.length && a.highlighted.every((id,i)=>id===b.highlighted[i]));
