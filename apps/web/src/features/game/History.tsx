import { useState } from "react";
import type { GameEvent } from "../../shared/api/game";
import { Icon } from "../../shared/ui/Icon";
import { eventDescription, occurrenceIds, visibleHistory } from "./presentation";

export function History({ events, onSelect, highlighted }: { events: GameEvent[]; onSelect: (ids: number[]) => void; highlighted: number[] }) {
  const [filter, setFilter] = useState<"all" | "hits">("all");
  const rows = visibleHistory(events, filter);
  return <div className="history-content">
    <div className="segmented" aria-label="Фильтр истории">
      <button aria-pressed={filter === "all"} onClick={() => setFilter("all")}>Все</button>
      <button aria-pressed={filter === "hits"} onClick={() => setFilter("hits")}>Совпадения</button>
    </div>
    {rows.length ? <ol className="history-list">{rows.map(e => <li key={e.requestId}>
      <button className={"history-row" + (occurrenceIds(e).length > 0 && occurrenceIds(e).length === highlighted.length && occurrenceIds(e).every(id => highlighted.includes(id)) ? " selected" : "")}
        onClick={() => onSelect(occurrenceIds(e))} disabled={!occurrenceIds(e).length}>
        <span className="history-word">{e.kind === "hint" ? <><Icon name="bulb" width="15" height="15"/> Подсказка</> : e.guess}</span>
        <span className={e.revealed.length ? "hit-count" : "muted"}>{e.kind === "hint" ? "+1" : eventDescription(e)}</span>
      </button>
    </li>)}</ol> : <div className="history-empty"><Icon name="history" width="23" height="23"/><p>{filter === "hits" ? "Пока нет совпадений" : "Здесь появятся ваши слова"}</p><small>{filter === "hits" ? "Удачные ответы будут здесь." : "Введите первое предположение."}</small></div>}
  </div>;
}
