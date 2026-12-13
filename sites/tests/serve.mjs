// Serve the exact Sites Worker in local workerd for shared browser acceptance.
import {Miniflare} from "miniflare";
import {readFile} from "node:fs/promises";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
const root=fileURLToPath(new URL("../",import.meta.url));
const fixtures=process.argv[2];
if(!fixtures)throw Error("pass a synthetic fixture directory");
const token="b".repeat(64);
const mf=new Miniflare({modules:true,scriptPath:join(root,"dist/server/index.js"),host:"127.0.0.1",port:8080,compatibilityDate:"2026-04-01",d1Databases:["CENSORLY_DB"],bindings:{CENSORLY_ADMIN_TOKEN:token}});
try{
 const db=await mf.getD1Database("CENSORLY_DB");
 const sql=await readFile(join(root,"drizzle/0000_censorly.sql"),"utf8");
 for(const stmt of sql.split("--> statement-breakpoint"))await db.prepare(stmt.trim()).run();
 await db.prepare(await readFile(new URL("../drizzle/0001_daily_revisions.sql",import.meta.url),"utf8")).run();
 for(const stmt of (await readFile(new URL("../drizzle/0002_catalog.sql",import.meta.url),"utf8")).split("--> statement-breakpoint"))await db.prepare(stmt.trim()).run();
 await db.prepare(await readFile(new URL("../drizzle/0003_session_replays.sql",import.meta.url),"utf8")).run();
 const today=new Date().toISOString().slice(0,10),yesterday=new Date(Date.now()-86400000).toISOString().slice(0,10);
 for(const [language,date] of [["ru",today],["ru",yesterday],["en",today]]){
   const response=await mf.dispatchFetch("http://127.0.0.1:8080/api/v1/admin/import?date="+date,{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+token},body:await readFile(join(fixtures,language+".json"),"utf8")});
   if(!response.ok)throw Error("fixture import failed: "+response.status+" "+await response.text());
 }
 await mf.ready;
 console.log("Sites browser server ready");
 await new Promise(resolve=>{process.once("SIGTERM",resolve);process.once("SIGINT",resolve)});
}finally{await mf.dispose()}
