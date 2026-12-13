import {apply,counts,dateOK,decodePuzzle,fail,initialState,languageOK,publicView,randomID,sha256} from "./game.mjs";
const CHUNK=256*1024;
const MAX_STATE=1500000;
const enc=new TextEncoder();
const cache=new Map();
let cacheBytes=0;
function getCache(key){
  const hit=cache.get(key);
  if(hit){cache.delete(key);cache.set(key,hit)}
  return hit?.p;
}
function putCache(key,p,size){
  if(size>4*1024*1024||cache.has(key))return;
  while(cache.size>=4||cacheBytes+size>4*1024*1024){
    const k=cache.keys().next().value;
    cacheBytes-=cache.get(k).size;cache.delete(k);
  }
  cache.set(key,{p,size});cacheBytes+=size;
}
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
  async ready(){await this.first("SELECT count(*) AS n FROM censorly_daily_revisions WHERE 0")}
  async activePuzzle(lang,date){
    return this.first(`SELECT id,sha256 FROM censorly_puzzles
      WHERE id=coalesce((SELECT puzzle_id FROM censorly_daily_revisions WHERE language=? AND publish_date=?),?)`,lang,date,lang+":"+date);
  }
  async import(date,bytes,expected=null){
    if(!dateOK(date)||expected!==null&&!/^[a-f0-9]{64}$/.test(expected))fail("invalid_request");
    const p=await decodePuzzle(bytes), hash=await sha256(bytes);
    const original=p.language+":"+date;
    const id=expected===null?original:original+":"+hash;
    const storageDate=expected===null?date:date+":"+hash;
    const n=Math.ceil(bytes.length/CHUNK), now=new Date().toISOString();
    const active="coalesce((SELECT puzzle_id FROM censorly_daily_revisions WHERE language=? AND publish_date=?),?)";
    const batch=[this.q(`INSERT INTO censorly_puzzles(id,language,publish_date,sha256,chunk_count,created_at)
      SELECT ?,?,?,?,?,? WHERE ? IS NULL OR EXISTS (SELECT 1 FROM censorly_puzzles WHERE id=${active} AND sha256=? AND sha256<>?)
      ON CONFLICT(id) DO NOTHING`,id,p.language,storageDate,hash,n,now,expected,p.language,date,original,expected,hash)];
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
    return {language:p.language,date,sha256:hash};
  }
  async puzzle(row){
    const key=row.puzzle_id+":"+row.sha256;
    const hit=getCache(key);if(hit)return hit;
    const chunks=await this.all("SELECT position,content FROM censorly_puzzle_chunks WHERE puzzle_id=? ORDER BY position",row.puzzle_id);
    if(chunks.length!==row.chunk_count||chunks.some((c,i)=>c.position!==i))throw Error("puzzle chunks missing");
    const parts=chunks.map(c=>unbase64(c.content));
    const bytes=new Uint8Array(parts.reduce((n,x)=>n+x.length,0));
    let pos=0;for(const part of parts){bytes.set(part,pos);pos+=part.length}
    if(await sha256(bytes)!==row.sha256)throw Error("puzzle checksum mismatch");
    const p=await decodePuzzle(bytes);putCache(key,p,bytes.length);return p;
  }
  async archive(lang,today){
    if(!languageOK(lang))fail("invalid_request");
    const entries=await this.all("SELECT language,publish_date AS date FROM censorly_puzzles WHERE language=? AND length(publish_date)=10 AND publish_date<=? ORDER BY publish_date DESC LIMIT 366",lang,today);
    const scheduled=await this.all("SELECT publish_date AS date FROM censorly_puzzles WHERE language=? AND length(publish_date)=10 AND publish_date>? ORDER BY publish_date LIMIT 30",lang,today);
    return {today,entries,scheduled};
  }
  async start(owner,lang,date,today){
    if(!languageOK(lang)||!dateOK(date))fail("invalid_request");
    if(date>today)fail("not_found",404);
    const puzzle=await this.activePuzzle(lang,date);
    if(!puzzle)fail("not_found",404);
    const id=randomID(), now=new Date().toISOString();
    await this.run("INSERT INTO censorly_sessions(id,owner_hash,puzzle_id,state,created_at,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(owner_hash,puzzle_id) DO NOTHING",id,owner,puzzle.id,JSON.stringify(initialState()),now,now);
    const row=await this.first("SELECT id FROM censorly_sessions WHERE owner_hash=? AND puzzle_id=?",owner,puzzle.id);
    if(!row)fail("not_found",404);
    return this.get(owner,row.id);
  }
  async row(owner,id){
    const row=await this.first("SELECT s.id,s.puzzle_id,s.revision,s.state,substr(p.publish_date,1,10) AS publish_date,p.sha256,p.chunk_count FROM censorly_sessions s JOIN censorly_puzzles p ON p.id=s.puzzle_id WHERE s.owner_hash=? AND s.id=?",owner,id);
    if(!row)fail("not_found",404);
    return row;
  }
  async get(owner,id){
    const row=await this.row(owner,id),p=await this.puzzle(row);
    return publicView(id,row.publish_date,p,JSON.parse(row.state));
  }
  async act(owner,id,action,now){
    // D1 doesn't expose SELECT FOR UPDATE. Conditional mutation is atomic;
    // a loser reads latest state and replays the same request ID.
    for(let i=0;i<8;i++){
      const row=await this.row(owner,id),p=await this.puzzle(row),state=JSON.parse(row.state);
      if(!apply(p,state,action,now))return publicView(id,row.publish_date,p,state);
      const raw=JSON.stringify(state);
      if(enc.encode(raw).length>MAX_STATE)fail("rate_limit",429);
      const {guesses,hints}=counts(state);
      const changed=await this.run("UPDATE censorly_sessions SET state=?,revision=revision+1,guesses=?,hints=?,won=?,updated_at=? WHERE id=? AND owner_hash=? AND revision=?",raw,guesses,hints,state.won?1:0,now.toISOString(),id,owner,row.revision);
      if(changed===1)return publicView(id,row.publish_date,p,state);
    }
    fail("retry_later",503);
  }
  async stats(owner){
    return this.first("SELECT count(*) AS started,coalesce(sum(won),0) AS won,coalesce(sum(guesses),0) AS guesses,coalesce(sum(hints),0) AS hints FROM censorly_sessions WHERE owner_hash=?",owner);
  }
}
