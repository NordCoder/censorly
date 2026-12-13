import {actionView,apply,counts,dateOK,decodePuzzle,fail,initialState,languageOK,publicView,randomID,replayRevision,sameArticle,sha256} from "./game.mjs";
import {PuzzleCache} from "./puzzle-cache.mjs";
const CHUNK=256*1024;
const MAX_STATE=1500000;
// Bound historical artifact reads. Never silently start blank if the
// search budget cannot establish that no compatible predecessor exists.
const MAX_REPLAY_SOURCES=32;
const enc=new TextEncoder();
const cache=new PuzzleCache();
function base64(bytes){
  let s="";
  for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(s);
}
function unbase64(s){return Uint8Array.from(atob(s),c=>c.charCodeAt(0))}
export class Store{
  constructor(db){if(!db?.prepare||!db?.batch)fail("backend_unavailable",503);this.db=db}
  q(sql,...args){return this.db.prepare(sql).bind(...args)}
  async first(sql,...args){return this.q(sql,...args).first()}
  async all(sql,...args){const r=await this.q(sql,...args).all();if(!r.success||!Array.isArray(r.results))throw Error("D1 read failed");return r.results}
  async run(sql,...args){const r=await this.q(sql,...args).run();if(!r.success||!Number.isInteger(r.meta?.changes))throw Error("D1 write failed");return r.meta.changes}
  async ready(){
    await this.first("SELECT count(*) AS n FROM censorly_catalog WHERE 0");
    await this.first("SELECT count(*) AS n FROM censorly_session_replays WHERE 0");
  }
  async activePuzzle(lang,date){
    return this.first(`SELECT id,sha256 FROM censorly_puzzles
      WHERE id=coalesce((SELECT puzzle_id FROM censorly_daily_revisions WHERE language=? AND publish_date=?),?)`,lang,date,lang+":"+date);
  }
  async import(date,bytes,expected=null){
    if(!dateOK(date)||expected!==null&&!/^[a-f0-9]{64}$/.test(expected))fail("invalid_request");
    const p=await decodePuzzle(bytes), hash=await sha256(bytes);
    const original=p.language+":"+date;
    // A reactivation of old bytes is a new publication, not a resurrection
    // of an old session with stale actions. Idempotency is still by active
    // hash; the conditional insert below prevents duplicate activations.
    const activation=expected===null?"":":"+hash+":"+randomID();
    const id=original+activation;
    const storageDate=date+activation;
    const n=Math.ceil(bytes.length/CHUNK), now=new Date().toISOString();
    const active="coalesce((SELECT puzzle_id FROM censorly_daily_revisions WHERE language=? AND publish_date=?),?)";
    const batch=[this.q(`INSERT INTO censorly_puzzles(id,language,publish_date,sha256,chunk_count,created_at)
      SELECT ?,?,?,?,?,? WHERE ? IS NULL OR EXISTS (SELECT 1 FROM censorly_puzzles WHERE id=${active} AND sha256=? AND sha256<>?)
      ON CONFLICT(id) DO NOTHING`,id,p.language,storageDate,hash,n,now,expected,p.language,date,original,expected,hash)];
    batch.push(this.q(`INSERT INTO censorly_catalog(language,number,publish_date)
      SELECT ?,coalesce((SELECT max(number) FROM censorly_catalog WHERE language=?),0)+1,?
      WHERE EXISTS (SELECT 1 FROM censorly_puzzles WHERE id=?)
      ON CONFLICT(language,publish_date) DO NOTHING`,p.language,p.language,date,original));
    for(let i=0;i<n;i++)batch.push(this.q("INSERT INTO censorly_puzzle_chunks(puzzle_id,position,content) SELECT id,?,? FROM censorly_puzzles WHERE id=? AND sha256=? ON CONFLICT(puzzle_id,position) DO NOTHING",i,base64(bytes.subarray(i*CHUNK,(i+1)*CHUNK)),id,hash));
    if(expected!==null){
      batch.push(this.q(`INSERT INTO censorly_daily_revisions(language,publish_date,puzzle_id)
        SELECT ?,?,? WHERE EXISTS (SELECT 1 FROM censorly_puzzles WHERE id=?)
          AND EXISTS (SELECT 1 FROM censorly_puzzles WHERE id=${active} AND sha256=? AND sha256<>?)
        ON CONFLICT(language,publish_date) DO UPDATE SET puzzle_id=excluded.puzzle_id`,
        p.language,date,id,id,p.language,date,original,expected,hash));
    }
    const result=await this.db.batch(batch);
    if(!result.every(r=>r.success))throw Error("D1 batch failed");
    if((await this.activePuzzle(p.language,date))?.sha256!==hash)fail("conflict",409);
    const slot=await this.first("SELECT number FROM censorly_catalog WHERE language=? AND publish_date=?",p.language,date);
    return {language:p.language,date,number:slot.number,sha256:hash};
  }
  async puzzle(row){
    const key=row.puzzle_id+":"+row.sha256;
    const hit=cache.get(key);if(hit)return hit;
    const chunks=await this.all("SELECT position,content FROM censorly_puzzle_chunks WHERE puzzle_id=? ORDER BY position",row.puzzle_id);
    if(chunks.length!==row.chunk_count||chunks.some((c,i)=>c.position!==i))throw Error("puzzle chunks missing");
    const parts=chunks.map(c=>unbase64(c.content));
    const bytes=new Uint8Array(parts.reduce((n,x)=>n+x.length,0));
    let pos=0;for(const part of parts){bytes.set(part,pos);pos+=part.length}
    if(await sha256(bytes)!==row.sha256)throw Error("puzzle checksum mismatch");
    const p=await decodePuzzle(bytes);cache.put(key,p,bytes.length);return p;
  }
  async archive(lang,owner){
    if(!languageOK(lang))fail("invalid_request");
    const entries=await this.all(`SELECT c.language,c.number,c.publish_date AS date,
      CASE WHEN s.won=1 THEN 'solved' WHEN s.id IS NOT NULL THEN 'in_progress' ELSE 'unsolved' END AS status
      FROM censorly_catalog c
      LEFT JOIN censorly_daily_revisions r ON r.language=c.language AND r.publish_date=c.publish_date
      LEFT JOIN censorly_sessions s ON s.owner_hash=? AND s.puzzle_id=coalesce(r.puzzle_id,c.language||':'||c.publish_date)
      WHERE c.language=? ORDER BY c.number`,owner,lang);
    return {entries};
  }
  async start(owner,lang,date,number){
    if(!languageOK(lang))fail("invalid_request");
    if(number!==undefined){
      if(!Number.isSafeInteger(number)||number<1||date)fail("invalid_request");
    }else if(!date){
      const {entries}=await this.archive(lang,owner);
      date=(entries.find(e=>e.status==="in_progress")||entries.find(e=>e.status==="unsolved")||entries[0])?.date;
      if(!date)fail("not_found",404);
    }
    if(number===undefined&&!dateOK(date))fail("invalid_request");
    const key=number===undefined?date:number;
    const active=`SELECT p.id AS puzzle_id,p.sha256,p.chunk_count,c.publish_date
      FROM censorly_catalog c
      LEFT JOIN censorly_daily_revisions r ON r.language=c.language AND r.publish_date=c.publish_date
      JOIN censorly_puzzles p ON p.id=coalesce(r.puzzle_id,c.language||':'||c.publish_date)
      WHERE c.language=? AND c.${number===undefined?"publish_date":"number"}=?`;
    for(let attempt=0;attempt<8;attempt++){
      const target=await this.first(`SELECT a.*,s.id,s.revision,s.state
        FROM (${active}) a LEFT JOIN censorly_sessions s
        ON s.puzzle_id=a.puzzle_id AND s.owner_hash=?`,lang,key,owner);
      if(!target)fail("not_found",404);
      // A regular resume never touches historical state or private indexes
      // belonging to another revision. An already existing session is not
      // overwritten by an automatic migration.
      if(target.id)return publicView(target.id,target.publish_date,await this.puzzle(target),JSON.parse(target.state),target.revision);
      const puzzle=await this.puzzle(target);
      // Search all eligible article identities in this slot, rather than
      // just its newest session. A -> B -> A must recover A, not B.
      // Avoid reading historical state blobs until an identity matches.
      const candidates=await this.all(`SELECT s.id,s.puzzle_id,p.sha256,p.chunk_count
        FROM censorly_sessions s JOIN censorly_puzzles p ON p.id=s.puzzle_id
        WHERE s.owner_hash=? AND p.language=? AND substr(p.publish_date,1,10)=?
          AND s.puzzle_id<>? AND NOT EXISTS (
            SELECT 1 FROM censorly_session_replays r WHERE r.previous_session_id=s.id)
        ORDER BY s.created_at DESC,s.id DESC LIMIT ?`,owner,lang,target.publish_date,target.puzzle_id,MAX_REPLAY_SOURCES+1);
      let prior=null,replay=null,changed=false;
      for(const candidate of candidates.slice(0,MAX_REPLAY_SOURCES)){
        const previous=await this.puzzle(candidate);
        if(!sameArticle(previous,puzzle))continue;
        // A concurrent migration may have superseded the candidate after
        // the search. Reread rather than falling through to a blank state.
        prior=await this.first(`SELECT s.id,s.revision,s.state FROM censorly_sessions s
          WHERE s.id=? AND s.owner_hash=? AND NOT EXISTS (
            SELECT 1 FROM censorly_session_replays r WHERE r.previous_session_id=s.id)`,candidate.id,owner);
        if(!prior){changed=true;break;}
        replay=replayRevision(previous,puzzle,JSON.parse(prior.state));
        break;
      }
      if(changed)continue;
      if(!prior&&candidates.length>MAX_REPLAY_SOURCES)fail("revision_search_limit",409);
      const state=replay??initialState(),raw=JSON.stringify(state);
      if(enc.encode(raw).length>MAX_STATE)fail("revision_replay_too_large",409);
      const {guesses,hints}=counts(state),id=randomID(),now=new Date().toISOString();
      // Both active-publication identity and prior revision are checked
      // inside the write transaction. Old actions either commit before
      // this replay (then CAS fails and we reread) or are frozen after it.
      const sourceGuard=replay?`AND EXISTS (
        SELECT 1 FROM censorly_sessions s WHERE s.id=? AND s.owner_hash=? AND s.revision=?
          AND NOT EXISTS (SELECT 1 FROM censorly_session_replays r WHERE r.previous_session_id=s.id))`:"";
      const args=replay?[prior.id,owner,prior.revision]:[];
      const batch=[this.q(`INSERT INTO censorly_sessions(id,owner_hash,puzzle_id,revision,state,guesses,hints,won,created_at,updated_at)
        SELECT ?,?,a.puzzle_id,?,?,?,?,?,?,? FROM (${active}) a
        WHERE a.puzzle_id=? ${sourceGuard}
        ON CONFLICT(owner_hash,puzzle_id) DO NOTHING`,
        id,owner,state.events.length,raw,guesses,hints,state.won?1:0,now,now,lang,key,target.puzzle_id,...args)];
      if(replay)batch.push(this.q(`INSERT INTO censorly_session_replays(previous_session_id,next_session_id,created_at)
        SELECT ?,id,? FROM censorly_sessions WHERE id=? AND owner_hash=?`,prior.id,now,id,owner));
      const result=await this.db.batch(batch);
      if(!result.every(r=>r.success))throw Error("D1 session start failed");
      if(result[0].meta?.changes===1){
        if(replay&&result[1].meta?.changes!==1)throw Error("D1 replay link missing");
        return publicView(id,target.publish_date,puzzle,state,state.events.length);
      }
      // A concurrent start, publication, or old-session action won the race.
      // No new session/link from this attempt exists; retry with fresh data.
    }
    fail("retry_later",503);
  }
  async row(owner,id){
    const row=await this.first("SELECT s.id,s.puzzle_id,s.revision,s.state,substr(p.publish_date,1,10) AS publish_date,p.sha256,p.chunk_count,EXISTS(SELECT 1 FROM censorly_session_replays r WHERE r.previous_session_id=s.id) AS superseded FROM censorly_sessions s JOIN censorly_puzzles p ON p.id=s.puzzle_id WHERE s.owner_hash=? AND s.id=?",owner,id);
    if(!row)fail("not_found",404);
    return row;
  }
  async get(owner,id){
    const row=await this.row(owner,id),p=await this.puzzle(row);
    return publicView(id,row.publish_date,p,JSON.parse(row.state),row.revision);
  }
  async act(owner,id,action,now,since=null){
    const timing={read:0,puzzle:0,apply:0,write:0,view:0,attempts:0};
    const timed=async (key,fn)=>{const start=performance.now();try{return await fn()}finally{timing[key]+=performance.now()-start}};
    const response=async (row,p,state,revision)=>({view:await timed('view',()=>actionView(id,row.publish_date,p,state,revision,since,action.requestId)),timing});
    // D1 doesn't expose SELECT FOR UPDATE. Conditional mutation is atomic;
    // a loser reads latest state and replays the same request ID.
    for(let i=0;i<8;i++){
      timing.attempts++;
      const row=await timed("read",()=>this.row(owner,id)),p=await timed("puzzle",()=>this.puzzle(row)),state=JSON.parse(row.state);
      // A lost response on the old session may still be retried exactly.
      // A new action against a migrated token coordinate is never accepted.
      if(row.superseded&&!state.events.some(e=>e.requestId===action.requestId))fail("revision_changed",409);
      if(!await timed("apply",()=>apply(p,state,action,now)))return response(row,p,state,row.revision);
      const raw=JSON.stringify(state);
      if(enc.encode(raw).length>MAX_STATE)fail("session_limit",409);
      const {guesses,hints}=counts(state);
      const changed=await timed("write",()=>this.run("UPDATE censorly_sessions SET state=?,revision=revision+1,guesses=?,hints=?,won=?,updated_at=? WHERE id=? AND owner_hash=? AND revision=? AND NOT EXISTS (SELECT 1 FROM censorly_session_replays r WHERE r.previous_session_id=censorly_sessions.id)",raw,guesses,hints,state.won?1:0,now.toISOString(),id,owner,row.revision));
      if(changed===1)return response(row,p,state,row.revision+1);
    }
    fail("retry_later",503);
  }
  async stats(owner){
    return this.first("SELECT count(*) AS started,coalesce(sum(won),0) AS won,coalesce(sum(guesses),0) AS guesses,coalesce(sum(hints),0) AS hints FROM censorly_sessions s WHERE owner_hash=? AND NOT EXISTS (SELECT 1 FROM censorly_session_replays r WHERE r.previous_session_id=s.id)",owner);
  }
}
