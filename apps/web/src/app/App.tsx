import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, errorMessage, mergeAction, type Action, type Archive, type GameView, type Stats } from "../shared/api/game";
import { gameStorage, eventConfirmed } from "../shared/storage/gameStorage";
import { Icon, type IconName } from "../shared/ui/Icon";
import { Dialog } from "../shared/ui/Dialog";
import { Article } from "../features/game/Article";
import { History } from "../features/game/History";
import { completion, occurrenceIds, stepOccurrence, type WordLength } from "../features/game/presentation";

type Panel = "browse" | "archive" | "stats" | "help" | "settings" | "history" | null;
type Theme = "system" | "light" | "dark";
function preference<T extends string>(key: string, values: readonly T[], fallback: T): T {
  try { const value = localStorage.getItem(key); return values.includes(value as T) ? value as T : fallback; } catch { return fallback; }
}
function persist(key: string, value: string) { try { localStorage.setItem(key, value); } catch { /* optional preferences */ } }
function Spinner() { return <span className="spinner" aria-hidden="true"/>; }
function Brand() { return <span className="brand"><svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true"><rect x="2" y="4" width="24" height="20" rx="6" fill="currentColor"/><path d="M8 10h12M8 14h8m-8 4h12" stroke="var(--brand-ink)" strokeWidth="2" strokeLinecap="round"/></svg><span>censorly<span className="brand-dot">.</span></span></span>; }
function NavRow({ icon, label, active = false, onClick, disabled = false, detail }: { icon: IconName; label: string; active?: boolean; onClick: () => void; disabled?: boolean; detail?: string }) {
  return <button className={"nav-row" + (active ? " active" : "")} onClick={onClick} disabled={disabled} aria-current={active ? "page" : undefined}><Icon name={icon}/><span>{label}</span>{detail && <small>{detail}</small>}</button>;
}
export function App() {

  const [theme, setTheme] = useState<Theme>(() => preference("censorly.theme", ["system", "light", "dark"], "system"));
  const [lengthMode, setLengthMode] = useState<WordLength>(() => preference("censorly.wordLength", ["off", "total", "hidden"], "off"));
  const [number, setNumber] = useState<number | null>(null);
  const [selectingHint, setSelectingHint] = useState(false);
  const [archive, setArchive] = useState<Archive | null>(null);
  const [view, setView] = useState<GameView | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [revision, setRevision] = useState(0);
  const [panel, setPanel] = useState<Panel>(null);
  const [guess, setGuess] = useState("");
  const [pending, setPending] = useState(false);
  const [retry, setRetry] = useState<Action | null>(null);
  const [actionError, setActionError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [storageWarning, setStorageWarning] = useState(false);
  const [highlighted, setHighlighted] = useState<number[]>([]);
  const [occurrenceIndex, setOccurrenceIndex] = useState<number | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [statsError, setStatsError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const actionLock = useRef(false);

  useEffect(() => { document.documentElement.dataset.theme = theme; persist("censorly.theme", theme); }, [theme]);
  useEffect(() => { persist("censorly.wordLength", lengthMode); }, [lengthMode]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setLoadError(""); setArchive(null); setView(null); setGuess("");
    setHighlighted([]); setOccurrenceIndex(null); setActionError(""); setRetry(null); setFeedback(""); setSelectingHint(false);
    (async () => {
      try {
        const available = await api.archive("ru", controller.signal);
        if (controller.signal.aborted) return;
        setArchive(available);
        let remembered = 0;
        try { remembered = Number(localStorage.getItem("censorly.number.ru")); } catch { /* optional */ }
        const chosen = available.entries.find(e=>e.number===(number ?? remembered))
          || available.entries.find(e=>e.status==="in_progress") || available.entries.find(e=>e.status==="unsolved") || available.entries[0];
        if (!chosen) return;
        const game = await api.start("ru", chosen.number, controller.signal);
        if (controller.signal.aborted) return;
        // Restore only the pending action for the session the server has
        // just authenticated. A new puzzle revision has a different ID.
        let restored: Action | null = null;
        try {
          const record=await gameStorage.confirm(game);
          restored=record.pending;
          if (!controller.signal.aborted) setStorageWarning(false);
        } catch { if (!controller.signal.aborted) setStorageWarning(true); }
        if (controller.signal.aborted) return;
        setRetry(restored);
        if (restored) setActionError("Есть незавершённая отправка. Повторите её без повторного учёта.");
        setView(game); setArchive({...available,entries:available.entries.map(e=>e.number===chosen.number ? {...e,status:game.won?"solved":"in_progress"} : e)}); persist("censorly.number.ru",String(chosen.number));
      } catch (error) {
        if (!controller.signal.aborted) setLoadError(errorMessage(error));
      } finally { if (!controller.signal.aborted) setLoading(false); }
    })();
    return () => controller.abort();
  }, [number, revision]);

  useEffect(() => {
    if (panel !== "stats") return;
    const controller = new AbortController();
    setStats(null); setStatsError("");
    api.stats(controller.signal).then(result => { if (!controller.signal.aborted) setStats(result); })
      .catch(error => { if (!controller.signal.aborted) setStatsError(errorMessage(error)); });
    return () => controller.abort();
  }, [panel]);

  function choosePuzzle(value: number) {
    if (actionLock.current || retry) return;
    setNumber(value); setPanel(null); setSelectingHint(false);
  }
  const currentId = occurrenceIndex === null ? undefined : highlighted[occurrenceIndex];
  useEffect(() => {
    if (currentId === undefined || panel) return;
    const frame = requestAnimationFrame(() => document.querySelector('[data-token-id="' + currentId + '"]')?.scrollIntoView({
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "center",
    }));
    return () => cancelAnimationFrame(frame);
  }, [currentId, highlighted, panel]);
  function highlight(ids: number[]) {
    const ordered = [...new Set(ids)].sort((a,b)=>a-b);
    setHighlighted(ordered);
    setOccurrenceIndex(ordered.length ? 0 : null);
  }
  function moveOccurrence(direction: -1 | 1) {
    setOccurrenceIndex(index=>index===null ? null : stepOccurrence(index,highlighted.length,direction));
  }
  async function send(action: Action) {
    if (!view || view.won || actionLock.current) return;
    actionLock.current = true; setPending(true); setActionError(""); setFeedback("");
    let attempted=action;
    let base=view;
    try {
      try {
        const record=await gameStorage.reserve(view,action);
        setStorageWarning(false);
        base=record.view;
        if (!record.pending) {
          setView(base); setRetry(null);
          return;
        }
        attempted=record.pending;
        if (attempted.requestId!==action.requestId) {
          // A different tab has a durable request. Never silently replace it.
          setView(base);setRetry(attempted);
          if(action.kind==="guess")setGuess(current=>current||action.guess);
          setActionError("Сначала завершите предыдущую отправку.");
          return;
        }
      } catch {
        // Private mode / denied quota must not prevent online play.
        // The in-memory lock and same-ID retry still work in this tab.
        setStorageWarning(true);
      }
      const response = await api.act(base.id, attempted, base.revision);
      let updated: GameView;
      try { updated = mergeAction(base,response); }
      catch { updated = await api.game(base.id); }
      if (updated.id!==base.id || (!eventConfirmed(updated,attempted)&&!updated.won)) {
        throw new Error("Unconfirmed action response");
      }
      try {
        const record=await gameStorage.confirm(updated,attempted.requestId);
        updated=record.view;setRetry(record.pending);setStorageWarning(false);
      } catch { setRetry(null);setStorageWarning(true); }
      setView(updated);
      if (updated.won) setArchive(old=>old ? {...old,entries:old.entries.map(e=>e.date===updated.date ? {...e,status:"solved"} : e)} : old);
      const event = updated.history.find(e => e.requestId === attempted.requestId);
      if (event) {
        setHighlighted(occurrenceIds(event)); setOccurrenceIndex(null);
        setFeedback(event.outcome === "miss" ? "Нет совпадений" : event.outcome === "duplicate" ? "Вы уже вводили это слово" : event.outcome === "known" ? "Эти слова уже открыты" : "Открыто слов: " + event.revealed.length);
      }

    } catch (error) {
      setActionError(errorMessage(error));
      if (!(error instanceof ApiError) || error.status >= 500 || error.status === 429) setRetry(attempted);
      else {
        // Definitive rejection. A reconciliation read handles concurrent
        // commits/wins before discarding the action. If that read fails on
        // a conflict, keep the same ID rather than risk a second action.
        let current=base;
        if (error.code === "game_finished" || error.code === "conflict") {
          try { current=await api.game(base.id); }
          catch { setRetry(attempted);return; }
        }
        let next:Action|null=null;
        try {
          const record=await gameStorage.confirm(current,attempted.requestId);
          current=record.view;next=record.pending;setStorageWarning(false);
        } catch {setStorageWarning(true)}
        setView(current);setRetry(next);
        if (attempted.kind === "guess"&&!eventConfirmed(current,attempted)&&!current.won) {
          const word=attempted.guess;
          setGuess(previous=>previous||word);
        }
      }
    } finally { actionLock.current = false; setPending(false); }
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    if (actionLock.current || !view || view.won) return;
    inputRef.current?.focus({preventScroll:true});
    setSelectingHint(false);
    if (retry) { void send(retry); return; }
    const word = guess.trim();
    if (!word) return;
    setGuess("");
    void send({ requestId: crypto.randomUUID(), kind: "guess", guess: word });
  }
  function hint(tokenId: number) {
    if (!selectingHint || pending || retry || !view?.tokens.some(t=>t.id===tokenId&&t.hintAvailable)) return;
    setSelectingHint(false); void send({ requestId: crypto.randomUUID(), kind: "hint", tokenId });
  }
  const busy = pending || loading || retry !== null;
  const activeEntry = archive?.entries.find(e=>e.date===view?.date);
  const hasHint = !!view?.tokens.some(t=>t.hintAvailable);
  const progress = view ? completion(view) : 0;
  const nav = <>
    <NavRow icon="archive" label="Задания" active={panel==="archive"} onClick={() => setPanel("archive")} disabled={pending || retry !== null}/>
    <NavRow icon="chart" label="Статистика" onClick={() => setPanel("stats")}/>
  </>;
  const secondary = <><NavRow icon="help" label="Как играть" onClick={() => setPanel("help")}/><NavRow icon="settings" label="Настройки" onClick={() => setPanel("settings")}/></>;
  const titles: Record<Exclude<Panel, null>, string> = { browse: "Обзор", archive: "Задания", stats: "Статистика", help: "Как играть", settings: "Настройки", history: "История ответов" };

  return <div className="app-shell">
    <aside className="sidebar" aria-label="Навигация">
      <div className="brand-wrap"><Brand/></div>
      <nav className="nav-group">{nav}</nav>
      <div className="sidebar-bottom"><nav className="nav-group">{secondary}</nav><div className="sidebar-note">Игра в слова</div></div>
    </aside>
    <header className="mobile-header"><button className="icon-button" aria-label="Открыть меню" onClick={() => setPanel("browse")}><Icon name="menu"/></button><Brand/><button className="icon-button" aria-label="История ответов" onClick={() => setPanel("history")}><Icon name="history"/></button></header>
    <main className="workspace">
      <div className="workspace-header">
        <div className="breadcrumb"><span>{activeEntry ? "Задание №"+activeEntry.number : "Задания"}</span></div>
        <button className="text-button desktop-help" onClick={() => setPanel("help")}><Icon name="help" width="17" height="17"/> Правила</button>
      </div>
      {loading ? <div className="page-state" role="status"><Spinner/><h1>Загружаем задание</h1></div>
        : loadError ? <div className="page-state" role="alert"><h1>Не удалось открыть игру</h1><p>{loadError}</p><button className="primary-button" onClick={() => setRevision(x => x + 1)}><Icon name="retry" width="17" height="17"/> Повторить</button></div>
        : !view ? <div className="page-state"><Icon name="calendar" width="32" height="32"/><h1>Задания пока нет</h1><p>Новые задания появятся в каталоге.</p><button className="primary-button" onClick={() => setPanel("archive")}>Все задания</button><button className="text-button" onClick={() => setRevision(x => x + 1)}>Обновить</button></div>
        : <>
          <div className="game-layout">
            <section className="reading-column" aria-label="Игра">
              <div className="game-meta"><div><div className="date-label">{activeEntry ? "Задание №"+activeEntry.number : "Задание"}</div><div className="game-label">{view.won ? "Задание завершено" : "Угадайте название статьи"}</div></div>
                <div className="progress-summary"><strong>{progress}%</strong><span>открыто</span></div></div>
              <div className="progress-track" role="progressbar" aria-label="Раскрытие текста" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}><div style={{ width: progress + "%" }}/></div>
              <div className="mobile-metrics"><span>{view.guessCount} попыток</span><span>{view.revealedCount} из {view.hiddenCount} слов</span></div>
              <Article view={view} highlighted={highlighted} currentId={currentId} lengthMode={lengthMode} selecting={selectingHint && !pending && !retry} onHint={hint}/>
              {view.won && <section className="win" aria-label="Победа"><div className="win-icon"><Icon name="check" width="22" height="22"/></div><div><h2>Статья разгадана</h2><p>{view.guessCount} попыток · {view.hintsUsed} подсказок</p>{view.source?.url?.startsWith("https://") && <a className="source-link" href={view.source.url} target="_blank" rel="noreferrer">Читать оригинал <Icon name="external" width="15" height="15"/></a>}{view.source && <div className="license">{view.source.provider} · {view.source.license}</div>}</div><button className="secondary-button" onClick={() => setPanel("archive")}>Другие задания</button></section>}
            </section>
            <aside className="history-panel" aria-label="История игры">
              <div className="history-heading"><h2>Попытки</h2><span className="count">{view.guessCount}</span></div>
              <div className="history-summary"><span>Открыто слов</span><strong>{view.revealedCount}<span> / {view.hiddenCount}</span></strong></div>
              <History events={view.history} onSelect={highlight} highlighted={highlighted}/>
            </aside>
          </div>
          {occurrenceIndex !== null && highlighted.length > 0 && !panel && <nav className="occurrence-nav" aria-label="Вхождения слова">
            <button type="button" className="occurrence-arrow" aria-label="Предыдущее вхождение" title="Предыдущее вхождение" disabled={occurrenceIndex===0} onClick={()=>moveOccurrence(-1)}><Icon name="chevron-up" width="18" height="18"/></button>
            <span className="occurrence-count" aria-live="polite">{occurrenceIndex+1}/{highlighted.length}</span>
            <button type="button" className="occurrence-arrow" aria-label="Следующее вхождение" title="Следующее вхождение" disabled={occurrenceIndex>=highlighted.length-1} onClick={()=>moveOccurrence(1)}><Icon name="chevron-down" width="18" height="18"/></button>
          </nav>}
          {!view.won && <div className="composer-dock"><div className="composer-inner">
            <div className="composer-status" aria-live="polite" role="status">{pending ? <><Spinner/> Проверяем</> : actionError ? <span className="error-text">{actionError}</span> : selectingHint ? "Выберите любое слово без замочка" : feedback || "Можно вводить слова и словосочетания"}</div>
            <form className="composer" onSubmit={submit}>
              <input ref={inputRef} value={guess} onChange={e => setGuess(e.target.value)} aria-label="Ваше слово" placeholder="Ваше слово…" maxLength={512} autoComplete="off" autoCorrect="off" autoCapitalize="off" spellCheck={false} enterKeyHint="go"/>
              <button type="button" className="hint-button" onClick={()=>setSelectingHint(v=>!v)} aria-pressed={selectingHint} disabled={pending || !!retry || !hasHint || view.hintsUsed >= view.hintsLimit} aria-label={"Подсказка, осталось " + (view.hintsLimit - view.hintsUsed)} title={selectingHint ? "Отменить выбор" : "Выбрать слово для подсказки"}><Icon name="bulb"/><span>{view.hintsLimit - view.hintsUsed}</span></button>
              <button className="submit-button" type="submit" onPointerDown={e=>e.preventDefault()} disabled={pending || (!guess.trim() && !retry)} aria-label={retry ? "Повторить отправку" : "Отправить слово"}>{pending ? <Spinner/> : <Icon name={retry ? "retry" : "arrow-up"} width="22" height="22"/>}</button>
            </form>
            {retry && <button className="text-button retry-button" onClick={() => void send(retry)} disabled={pending}>Повторить отправку без повторного учёта</button>}
            <div className="composer-caption"><span>{storageWarning ? "Локальное сохранение недоступно" : "Раскройте все слова заголовка"}</span><span>Enter — отправить</span></div>
          </div></div>}
        </>}
    </main>
    {panel && <Dialog key={panel} title={titles[panel]} onClose={() => setPanel(null)}>
      {panel === "browse" && <nav className="browse-groups" aria-label="Обзор">
        <section className="browse-group"><h3>Игра</h3><div className="nav-group dialog-nav">{nav}</div></section>
        <section className="browse-group"><h3>Дополнительно</h3><div className="nav-group dialog-nav">{secondary}</div></section>
      </nav>}
      {panel === "archive" && <>
        <p className="dialog-caption">{archive?.entries.filter(e=>e.status==="solved").length ?? 0} из {archive?.entries.length ?? 0} решено</p>
        {archive?.entries.length ? <div className="archive-list">{archive.entries.map(entry => <button key={entry.number} className={"list-row catalog-row"+(entry.number===activeEntry?.number?" catalog-current":"")} disabled={busy} onClick={()=>choosePuzzle(entry.number)}>
          <span className={"catalog-indicator "+entry.status}>{entry.status==="solved" ? <Icon name="check" width="15" height="15"/> : entry.status==="in_progress" ? <span className="catalog-dot"/> : null}</span>
          <span>Задание №{entry.number}</span><small>{entry.status==="solved"?"Решено":entry.status==="in_progress"?"В процессе":"Не решено"}</small><Icon name="chevron-right" width="16" height="16"/>
        </button>)}</div> : <p className="muted">{loading ? "Загрузка…" : loadError || "Нет заданий."}</p>}
      </>}
      {panel === "history" && <History events={view?.history || []} highlighted={highlighted} onSelect={ids => { setPanel(null); highlight(ids); }}/>}
      {panel === "stats" && (stats ? <div className="stat-grid">{[["Начато игр", stats.started], ["Побед", stats.won], ["Попыток", stats.guesses], ["Подсказок", stats.hints]].map(([label, number]) => <div key={label} className="stat-cell"><span>{label}</span><strong>{number}</strong></div>)}<p className="dialog-caption">Статистика сохраняется в этом браузере через игровую сессию.</p></div> : <p role="status">{statsError || "Загрузка статистики…"}</p>)}
      {panel === "help" && <div className="help-content"><p>Перед вами статья с частично скрытым текстом. Цель — открыть её заголовок.</p><div className="help-example"><span className="redaction"><span>ннннн</span></span>ами <span className="muted">→</span> <strong>городами</strong></div><p>Вводите слова. Подходящие словоформы и поддерживаемые словообразовательные связи откроются в тексте. Синонимы не учитываются в новых заданиях. Видимые окончания помогают угадать слово.</p><p>Нажмите на лампочку и выберите слово. Слова с замочком относятся к заголовку и не открываются подсказкой. У вас три подсказки на игру. Все задания доступны в списке.</p><button className="primary-button" onClick={() => setPanel(null)}>Понятно</button></div>}
      {panel === "settings" && <><div className="settings-group"><span className="section-label">Оформление</span>{([["system","monitor","Как в системе"],["light","sun","Светлое"],["dark","moon","Тёмное"]] as const).map(([value,icon,label]) => <button key={value} className="list-row" aria-pressed={theme === value} onClick={() => setTheme(value)}><Icon name={icon}/><span>{label}</span>{theme === value && <Icon name="check"/>}</button>)}</div><div className="settings-group"><span className="section-label">Количество букв</span>{([["off","Не показывать"],["total","С учётом видимого окончания"],["hidden","Только скрытые буквы"]] as const).map(([value,label]) => <button key={value} className="list-row" aria-pressed={lengthMode === value} onClick={() => setLengthMode(value)}><span>{label}</span>{lengthMode === value && <Icon name="check"/>}</button>)}</div></>}
    </Dialog>}
  </div>;
}
