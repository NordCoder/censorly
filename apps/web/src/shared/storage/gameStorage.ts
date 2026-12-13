import type { Action, GameEvent, GameView, PublicToken } from "../api/game";

const DB = "censorly-public-v1";
const STORE = "sessions";
const MAX_SESSIONS = 16;
const MAX_PENDING_SESSIONS = 16;
export type SavedGame = {
  id: string;
  view: GameView;
  pending: Action | null;
  updatedAt: number;
};

function publicToken(t: PublicToken): PublicToken {
  const {id,display,revealed,whitespaceAfter,letterCount,hiddenLetterCount,hintLocked,hintAvailable}=t;
  return {id,display,revealed,whitespaceAfter,letterCount,hiddenLetterCount,hintLocked,hintAvailable};
}
function publicEvent(e: GameEvent): GameEvent {
  const {requestId,kind,guess,outcome,revealed,matched,at}=e;
  return {requestId,kind,guess,outcome,revealed:[...revealed],matched:matched?[...matched]:undefined,at};
}
// Explicit allowlist, including nested objects. Never persist private puzzle
// artifacts, hidden token metadata, cookies, or any authentication secret.
export function publicSnapshot(v: GameView): GameView {
  const {id,language,date,revision,guessCount,hintsUsed,hintsLimit,revealedCount,hiddenCount,won}=v;
  const source=v.won&&v.source ? {
    provider:v.source.provider,article:v.source.article,revisionId:v.source.revisionId,
    license:v.source.license,url:v.source.url,
  }:undefined;
  return {id,language,date,revision,guessCount,hintsUsed,hintsLimit,revealedCount,hiddenCount,won,
    tokens:v.tokens.map(publicToken),titleTokenIds:[...v.titleTokenIds],
    history:v.history.map(publicEvent),sections:v.sections?.map(({startTokenId,endTokenId,level})=>({startTokenId,endTokenId,level})),
    source};
}
function safeAction(a: Action): Action {
  return a.kind==="guess" ? {kind:"guess",requestId:a.requestId,guess:a.guess}
    : {kind:"hint",requestId:a.requestId,tokenId:a.tokenId};
}
export function eventConfirmed(view: GameView, action: Action): boolean {
  // History is authoritative. The ID is unique to an action within a session.
  return view.history.some(e=>e.requestId===action.requestId);
}
const revisionOf=(v:GameView)=>v.revision??v.history.length;

// Pure reconciliation used inside an IndexedDB read/write transaction.
// A late response cannot clear a different pending action, or overwrite a
// newer confirmed view from another tab.
export function reconcile(saved: SavedGame | undefined, view: GameView, completed?: string): SavedGame {
  const same=saved?.id===view.id?saved:undefined;
  const newest=same&&revisionOf(same.view)>revisionOf(view)?same.view:publicSnapshot(view);
  const old=same?.pending??null;
  const pending=old&&(old.requestId===completed||eventConfirmed(newest,old)||newest.won)?null:old;
  return {id:view.id,view:newest,pending,updatedAt:Date.now()};
}
export function reserve(saved: SavedGame | undefined, view: GameView, action: Action): SavedGame {
  const record=reconcile(saved,view);
  if (!record.view.won&&!record.pending&&!eventConfirmed(record.view,action))record.pending=safeAction(action);
  return record;
}

let opening: Promise<IDBDatabase> | undefined;
function database(): Promise<IDBDatabase> {
  if(opening)return opening;
  opening=new Promise<IDBDatabase>((resolve,reject)=>{
    if(typeof indexedDB==="undefined"){reject(new Error("IndexedDB unavailable"));return}
    const request=indexedDB.open(DB,1);
    request.onupgradeneeded=()=>request.result.createObjectStore(STORE,{keyPath:"id"});
    request.onerror=()=>reject(request.error);
    request.onblocked=()=>reject(new Error("IndexedDB blocked"));
    request.onsuccess=()=>{
      const db=request.result;
      db.onversionchange=()=>{db.close();opening=undefined};
      resolve(db);
    };
  }).catch(error=>{opening=undefined;throw error});
  return opening;
}

// Single transaction for read-modify-write (including cross-tab arbitration).
// Wait for commit, not just request success, before sending the network action.
async function update(view: GameView, change: (saved: SavedGame|undefined)=>SavedGame, adding=false): Promise<SavedGame> {
  const db=await database();
  return new Promise((resolve,reject)=>{
    const tx=db.transaction(STORE,"readwrite");
    const store=tx.objectStore(STORE);
    let result:SavedGame;
    tx.oncomplete=()=>resolve(result);
    tx.onabort=()=>reject(tx.error??new Error("IndexedDB transaction aborted"));
    tx.onerror=()=>reject(tx.error??new Error("IndexedDB transaction failed"));
    const request=store.getAll();
    request.onsuccess=()=>{
      try{
        const records=request.result as SavedGame[];
        const previous=records.find(r=>r.id===view.id);
        result=change(previous);
        const others=records.filter(r=>r.id!==view.id);
        if(adding&&result.pending&&!previous?.pending&&others.filter(r=>r.pending).length>=MAX_PENDING_SESSIONS){
          tx.abort();return;
        }
        // Never evict unresolved requests. Bound settled snapshots separately.
        const settled=others.filter(r=>!r.pending).sort((a,b)=>b.updatedAt-a.updatedAt);
        for(const record of settled.slice(MAX_SESSIONS-(result.pending?0:1)))store.delete(record.id);
        store.put(result);
      }catch{tx.abort()}
    };
  });
}
export const gameStorage={
  // Only called with a server-confirmed session ID. No offline display of
  // a previous owner's view when the HttpOnly owner cookie is unavailable.
  confirm:(view:GameView,completed?:string)=>update(view,saved=>reconcile(saved,view,completed)),
  reserve:(view:GameView,action:Action)=>update(view,saved=>reserve(saved,view,action),true),
};
