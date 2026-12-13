// Real workerd and D1, no live Sites resources.
import {Miniflare} from "miniflare";
import {readFile} from "node:fs/promises";
import assert from "node:assert/strict";
import {fileURLToPath} from "node:url";
const root=fileURLToPath(new URL("../",import.meta.url));
const token="a".repeat(64),origin="https://censorly.local.invalid";
const mf=new Miniflare({modules:true,scriptPath:root+"dist/server/index.js",compatibilityDate:"2026-04-01",d1Databases:["CENSORLY_DB"],bindings:{CENSORLY_ADMIN_TOKEN:token}});
try{
 const db=await mf.getD1Database("CENSORLY_DB");
 const call=(path,init={})=>mf.dispatchFetch(origin+path,init);
 const today=new Date().toISOString().slice(0,10),future="2099-01-01";
 assert.equal((await call("/api/v1/ready")).status,503);
 const sql=await readFile(root+"drizzle/0000_censorly.sql","utf8");
 for(const stmt of sql.split("--> statement-breakpoint"))await db.prepare(stmt.trim()).run();
 await db.prepare(await readFile(new URL("../drizzle/0001_daily_revisions.sql",import.meta.url),"utf8")).run();
 for(const stmt of (await readFile(new URL("../drizzle/0002_catalog.sql",import.meta.url),"utf8")).split("--> statement-breakpoint"))await db.prepare(stmt.trim()).run();
 assert.equal((await call("/api/v1/ready")).status,503);
 await db.prepare(await readFile(new URL("../drizzle/0003_session_replays.sql",import.meta.url),"utf8")).run();
 assert.equal((await call("/api/v1/ready")).status,200);
 const fixture=await readFile(root+"../datasets/fixtures/puzzle-v1.json","utf8");
 const post=(path,body,extra={})=>call(path,{method:"POST",headers:{"Content-Type":"application/json","Origin":origin,...extra},body:typeof body==="string"?body:JSON.stringify(body)});
 const imp=(date,body=fixture,auth=token)=>post("/api/v1/admin/import?date="+date,body,{Authorization:"Bearer "+auth});
 assert.equal((await imp(today,fixture,"b".repeat(64))).status,401);
 assert.equal((await imp(today)).status,200);
 assert.equal((await imp(today)).status,200);
 assert.equal((await imp(today,fixture+" ")).status,409);
 assert.equal((await imp(future)).status,200);
 const archive=await (await call("/api/v1/archive?lang=ru")).json();assert.deepEqual(archive.entries,[{language:"ru",date:today,number:1,status:"unsolved"},{language:"ru",date:future,number:2,status:"unsolved"}]);
 assert.equal((await post("/api/v1/sessions",{language:"ru",number:2})).status,200);
 assert.equal((await post("/api/v1/sessions",{language:"ru"},{Origin:"https://other.invalid"})).status,403);
 const start=await post("/api/v1/sessions",{language:"ru"});
 assert.equal(start.status,200);
 const setCookie=start.headers.get("set-cookie");
 assert.match(setCookie,/Secure; HttpOnly; SameSite=Strict/);
 const cookie=setCookie.split(";")[0],view=await start.json();
 assert.equal(view.tokens[2].display,"█████е");assert.equal(view.source,undefined);assert.ok(!JSON.stringify(view).includes("Город"));
 const resumed=await (await post("/api/v1/sessions",{language:"ru",number:1},{Cookie:cookie})).json();assert.equal(resumed.id,view.id);
 const path="/api/v1/sessions/"+view.id;
 assert.equal(view.tokens[2].hintLocked,true);
 assert.equal((await post(path+"/hints",{requestId:"locked-1",tokenId:2},{Cookie:cookie})).status,409);
 assert.equal((await post(path+"/hints",{requestId:"locked-2",tokenId:0},{Cookie:cookie})).status,409);
 assert.equal((await post(path+"/hints",{requestId:"missing-1"},{Cookie:cookie})).status,400);
 assert.equal((await call(path)).status,404);
 const second=await post("/api/v1/sessions",{language:"ru"});
 const other=second.headers.get("set-cookie").split(";")[0];
 assert.equal((await call(path,{headers:{Cookie:other}})).status,404);
 const guess=(requestId,word)=>post(path+"/guesses",{requestId,guess:word},{Cookie:cookie});
 const simultaneous=await Promise.all(Array.from({length:6},(_,i)=>guess("request-"+i,"miss-"+i)));
 assert.ok(simultaneous.every(r=>r.status===200),JSON.stringify(simultaneous.map(r=>r.status)));
 const replay=await Promise.all(Array.from({length:5},()=>guess("request-win","город")));
 assert.ok(replay.every(r=>r.status===200));
 const won=await (await call(path,{headers:{Cookie:cookie}})).json();
 assert.equal(won.guessCount,7);assert.equal(won.won,true);assert.equal(won.source.article,"Город");
 assert.equal((await guess("request-win","different")).status,409);
 const catalog=await (await call("/api/v1/archive?lang=ru",{headers:{Cookie:cookie}})).json();
 assert.equal(catalog.entries[0].status,"solved");assert.equal(catalog.entries[1].status,"unsolved");
 const stats=await (await call("/api/v1/stats",{headers:{Cookie:cookie}})).json();
 assert.deepEqual(stats,{started:1,won:1,guesses:7,hints:0});
 const html=await call("/");assert.equal(html.status,200);assert.match(await html.text(),/<title>Censorly<\/title>/);
 assert.equal((await call("/.openai/hosting.json")).status,404);
 assert.equal((await call("/server/index.js")).status,404);
 // Multi-chunk byte fidelity and immutable publication on a separate date.
 const big=JSON.parse(fixture);big.engineVersion="x".repeat(270000);
 const raw=JSON.stringify(big),date="2020-01-02";
 assert.equal((await imp(date,raw)).status,200);
 const chunkCount=await db.prepare("SELECT chunk_count FROM censorly_puzzles WHERE id=?").bind("ru:"+date).first();
 assert.equal(chunkCount.chunk_count,2);
 const stable=await (await call("/api/v1/archive?lang=ru")).json();assert.deepEqual(stable.entries.map(e=>e.number),[1,2,3]);assert.equal(stable.entries[2].date,date);
 const bigStart=await post("/api/v1/sessions",{language:"ru",date},{Cookie:cookie});
 assert.equal(bigStart.status,200);
 const originalHash=(await (await imp(today)).json()).sha256;
 const replace=(body,expected)=>post("/api/v1/admin/import?date="+today+"&replace="+expected,body,{Authorization:"Bearer "+token});
 assert.equal((await replace(fixture+" ","a".repeat(64))).status,409);
 assert.equal((await replace(fixture,originalHash)).status,200);
 assert.equal((await (await post("/api/v1/sessions",{language:"ru",number:1},{Cookie:cookie})).json()).id,view.id);
 assert.equal((await replace(fixture+" ",originalHash)).status,200);
 assert.equal((await replace(fixture+" ",originalHash)).status,200);
 assert.equal((await imp(today)).status,409);
 const next=await (await post("/api/v1/sessions",{language:"ru",number:1},{Cookie:cookie})).json();
 assert.notEqual(next.id,view.id);assert.equal(next.date,today);assert.equal(next.guessCount,7);
 assert.equal(next.won,true);assert.equal(next.revision,7);
 const old=await (await call(path,{headers:{Cookie:cookie}})).json();
 assert.equal(old.won,true);assert.equal(old.guessCount,7);
 assert.equal((await guess("request-win","город")).status,200);
 assert.equal((await guess("stale-new","другое")).status,409);
 assert.equal((await (await guess("stale-new","другое")).json()).error,"revision_changed");
 const afterStats=await (await call("/api/v1/stats",{headers:{Cookie:cookie}})).json();
 assert.deepEqual(afterStats,{started:2,won:1,guesses:7,hints:0});
 // Re-publish historical bytes: fresh activation and fresh session ID,
 // without resurrecting the frozen original session.
 const changedHash=(await (await replace(fixture+" ",originalHash)).json()).sha256;
 assert.equal((await replace(fixture,changedHash)).status,200);
 const rollback=await (await post("/api/v1/sessions",{language:"ru",number:1},{Cookie:cookie})).json();
 assert.notEqual(rollback.id,view.id);assert.notEqual(rollback.id,next.id);
 assert.equal(rollback.won,true);assert.equal(rollback.guessCount,7);
 assert.deepEqual(await (await call("/api/v1/stats",{headers:{Cookie:cookie}})).json(),afterStats);
 // A concurrent old-session action must be either rejected, or included
 // in the migrated history. Concurrent starts converge to one successor.
 const raceDate="2020-01-04";
 const raceImport=await (await imp(raceDate)).json();
 const raceStart=await post("/api/v1/sessions",{language:"ru",date:raceDate});
 const raceCookie=raceStart.headers.get("set-cookie").split(";")[0];
 const raceOld=await raceStart.json(),racePath="/api/v1/sessions/"+raceOld.id;
 const raceGuess=(id,guess)=>post(racePath+"/guesses",{requestId:id,guess},{Cookie:raceCookie});
 assert.equal((await raceGuess("race-before","слово")).status,200);
 const raceNew=JSON.parse(fixture);raceNew.answerIndex.слово=[2];raceNew.source.revisionId++;
 assert.equal((await post("/api/v1/admin/import?date="+raceDate+"&replace="+raceImport.sha256,JSON.stringify(raceNew),{Authorization:"Bearer "+token})).status,200);
 const openRace=()=>post("/api/v1/sessions",{language:"ru",date:raceDate},{Cookie:raceCookie});
 const [late,...starts]=await Promise.all([raceGuess("race-late-1","другое"),openRace(),openRace(),openRace()]);
 assert.ok([200,409].includes(late.status));
 assert.ok(starts.every(r=>r.status===200));
 const migrated=await Promise.all(starts.map(r=>r.json()));
 assert.equal(new Set(migrated.map(v=>v.id)).size,1);
 const latest=migrated[0],sourceState=await (await call(racePath,{headers:{Cookie:raceCookie}})).json();
 assert.equal(latest.guessCount,sourceState.guessCount);
 assert.equal(latest.history.some(e=>e.requestId==="race-late-1"),late.status===200);
 assert.equal(latest.tokens[2].display,"городе");
 assert.equal(latest.won,false);
 assert.equal((await raceGuess("race-after","новое")).status,409);
 assert.deepEqual(await (await call("/api/v1/stats",{headers:{Cookie:raceCookie}})).json(),
   {started:1,won:0,guesses:latest.guessCount,hints:0});
 // An unrelated article replacement starts independently; no guesses leak.
 const newArticle={...raceNew,source:{...raceNew.source,article:"Другая статья"}};
 const raceHash=(await db.prepare("SELECT p.sha256 FROM censorly_daily_revisions r JOIN censorly_puzzles p ON p.id=r.puzzle_id WHERE r.language='ru' AND r.publish_date=?").bind(raceDate).first()).sha256;
 assert.equal((await post("/api/v1/admin/import?date="+raceDate+"&replace="+raceHash,JSON.stringify(newArticle),{Authorization:"Bearer "+token})).status,200);
 const unrelated=await (await openRace()).json();
 assert.equal(unrelated.guessCount,0);assert.equal(unrelated.won,false);
 assert.deepEqual(await (await call("/api/v1/stats",{headers:{Cookie:raceCookie}})).json(),
   {started:2,won:0,guesses:latest.guessCount,hints:0});
 // Return to the first article after an unrelated replacement.
 const unrelatedHash=(await db.prepare("SELECT p.sha256 FROM censorly_daily_revisions r JOIN censorly_puzzles p ON p.id=r.puzzle_id WHERE r.language='ru' AND r.publish_date=?").bind(raceDate).first()).sha256;
 assert.equal((await post("/api/v1/admin/import?date="+raceDate+"&replace="+unrelatedHash,JSON.stringify(raceNew),{Authorization:"Bearer "+token})).status,200);
 const restored=await (await openRace()).json();
 assert.notEqual(restored.id,latest.id);
 assert.notEqual(restored.id,unrelated.id);
 assert.equal(restored.guessCount,latest.guessCount);
 assert.deepEqual(restored.history.map(e=>e.requestId),latest.history.map(e=>e.requestId));
 assert.deepEqual(await (await call("/api/v1/stats",{headers:{Cookie:raceCookie}})).json(),
   {started:2,won:0,guesses:latest.guessCount,hints:0});
 assert.equal((await post("/api/v1/sessions/"+latest.id+"/guesses",{requestId:"stale-restore",guess:"слово"},{Cookie:raceCookie})).status,409);
 // Long-article benchmark: same puzzle, independent sessions, equal action
 // sequences; compare the old full response and opt-in delta protocol.
 const large=JSON.parse(fixture);
 for(let i=4;i<3004;i++){
   const word="пример"+i;
   large.tokens.push({id:i,text:word,pos:"NOUN",initiallyVisible:false,visibleRanges:[],whitespaceAfter:" "});
   large.answerIndex[word]=[i];large.hintEligibleTokenIds.push(i);
 }
 const perfDate="2020-01-03";
 assert.equal((await imp(perfDate,JSON.stringify(large))).status,200);
 async function measure(delta){
   const start=await post("/api/v1/sessions",{language:"ru",date:perfDate});
   const cookie=start.headers.get("set-cookie").split(";")[0];
   const initial=await start.json(), path="/api/v1/sessions/"+initial.id;
   let revision=initial.revision,totalBytes=0,latency=[],last;
   assert.equal(revision,0);
   for(let i=0;i<20;i++){
     const body={requestId:"benchmark-"+i,guess:i%2?"пример"+(i+4):"неизвестно"+i};
     const t=performance.now();
     const res=await post(path+"/guesses"+(delta?"?since="+revision:""),body,{Cookie:cookie});
     assert.equal(res.status,200);
     const raw=await res.text();
     latency.push(performance.now()-t);
     totalBytes+=Buffer.byteLength(raw);
     const view=JSON.parse(raw);
     assert.equal(view.revision,revision+1);
     assert.match(res.headers.get("server-timing"),/read;dur=.*write;dur=/);
     if(delta){
       assert.equal(view.kind,"delta");assert.equal(view.baseRevision,revision);
       assert.equal(view.tokens.length,i%2?1:0);
       assert.equal(view.event.requestId,body.requestId);assert.equal(view.history,undefined);
       assert.equal(view.source,undefined);assert.ok(!raw.includes("Город"));
       if(i===0){
         const replay=await post(path+"/guesses?since=0",body,{Cookie:cookie});
         assert.deepEqual(await replay.json(),view);
       }
     }
     revision=view.revision;last=view;
   }
   const full=await (await call(path,{headers:{Cookie:cookie}})).json();
   assert.equal(full.guessCount,20);assert.equal(full.revealedCount,10);assert.equal(full.revision,20);
   if(delta){
     // Other-tab changes and stale replay must return authoritative full view.
     const stale=await post(path+"/guesses?since=0",{requestId:"benchmark-19",guess:"пример23"},{Cookie:cookie});
     assert.deepEqual(await stale.json(),full);
     for(let i=0;i<3;i++){
       const hint=await (await post(path+"/hints?since="+(20+i),{requestId:"bench-hint-"+i,tokenId:100+i},{Cookie:cookie})).json();
       assert.equal(hint.kind,"delta");assert.equal(hint.hintsUsed,i+1);
       assert.equal(hint.tokens.length,1);assert.equal(hint.tokens[0].id,100+i);
     }
     const exhausted=await (await call(path,{headers:{Cookie:cookie}})).json();
     assert.equal(exhausted.hintsUsed,3);assert.ok(exhausted.tokens.every(t=>!t.hintAvailable));
     assert.equal((await post(path+"/hints?since=23",{requestId:"bench-hint-4",tokenId:103},{Cookie:cookie})).status,409);
     const won=await (await post(path+"/guesses?since=23",{requestId:"benchmark-win",guess:"город"},{Cookie:cookie})).json();
     assert.equal(won.won,true);assert.equal(won.tokens.length,large.tokens.length);assert.equal(won.revision,24);
   }
   latency.sort((a,b)=>a-b);
   return {bytes:totalBytes,p50_ms:+latency[9].toFixed(2),p95_ms:+latency[18].toFixed(2)};
 }
 const fullPerf=await measure(false),deltaPerf=await measure(true);
 assert.ok(deltaPerf.bytes<fullPerf.bytes/20,JSON.stringify({fullPerf,deltaPerf}));
 console.log("ACTION PERF",JSON.stringify({tokens:large.tokens.length,actions:20,full:fullPerf,delta:deltaPerf,byteReduction:1-deltaPerf.bytes/fullPerf.bytes}));
 console.log("Sites workerd/D1 runtime: PASS; immutable import, chunking, owner isolation, concurrent CAS, retry, stats, embedded UI");
}finally{await mf.dispose()}
