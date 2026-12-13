import {GameError,MAX_ARTIFACT,dateOK,fail,languageOK,normalizeAction,randomID,sha256,tokenOK} from "./game.mjs";
import {Store} from "./store.mjs";
import {assets} from "censorly:assets";

const COOKIE="censorly_session";
const buildID="censorly-sites-v4";
const headers={
  "Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
  "X-Frame-Options":"DENY","Permissions-Policy":"camera=(), microphone=(), geolocation=()",
  "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'"
};
function json(value,status=200,extra={}){
  return Response.json(value,{status,headers:{...headers,...extra}});
}
async function owner(req){
  const value=(req.headers.get("Cookie")||"").split(";").map(s=>s.trim()).find(s=>s.startsWith(COOKIE+"="))?.slice(COOKIE.length+1);
  return tokenOK(value)?sha256(value):"";
}
function cookie(token){return COOKIE+"="+token+"; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Strict"}
function origin(req){
  const supplied=req.headers.get("Origin");
  if(req.headers.get("Sec-Fetch-Site")==="cross-site"||(supplied&&supplied!==new URL(req.url).origin))fail("origin_forbidden",403);
}
async function bytes(req,limit){
  const len=Number(req.headers.get("Content-Length")||0);
  if(len>limit)fail("invalid_request",413);
  if(!req.body)fail("invalid_request");
  const reader=req.body.getReader(), chunks=[];
  let size=0;
  try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>limit){await reader.cancel();fail("invalid_request",413)}chunks.push(value)}}
  finally{reader.releaseLock()}
  const out=new Uint8Array(size);
  let offset=0;for(const chunk of chunks){out.set(chunk,offset);offset+=chunk.length}
  return out;
}
function requireJSON(req){if((req.headers.get("Content-Type")||"").split(";")[0].trim().toLowerCase()!=="application/json")fail("invalid_request")}
async function readJSON(req){
  requireJSON(req);
  const raw=await bytes(req,8192);
  try{const o=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));if(!o||typeof o!=="object"||Array.isArray(o))fail("invalid_request");return o}catch{fail("invalid_request")}
}
async function admin(req,env){
  // Separate high-entropy secret; no dependence on client-set identity headers.
  // No admin action via session cookies, query tokens or GET.
  const key=env.CENSORLY_ADMIN_TOKEN;
  if(typeof key!=="string"||!tokenOK(key))fail("admin_unavailable",503);
  const auth=req.headers.get("Authorization")||"";
  if(!auth.startsWith("Bearer ")||!tokenOK(auth.slice(7)))fail("unauthorized",401);
  const a=await sha256(auth.slice(7)), b=await sha256(key);
  let diff=0;for(let i=0;i<a.length;i++)diff|=a.charCodeAt(i)^b.charCodeAt(i);
  if(diff)fail("unauthorized",401);
}
async function handle(req,env){
  const url=new URL(req.url),path=url.pathname,method=req.method;
  if(method==="POST")origin(req);
  if(method==="GET"&&path==="/api/v1/health")return json({status:"ok",build:buildID});
  if(path==="/api/v1/ready"&&method==="GET"){
    try{await new Store(env.CENSORLY_DB).ready();return json({status:"ready"})}catch{return json({status:"unavailable"},503)}
  }
  if(path.startsWith("/api/")){
    const store=new Store(env.CENSORLY_DB);
    if(path==="/api/v1/admin/import"&&method==="POST"){
      await admin(req,env);
      requireJSON(req);
      const date=url.searchParams.get("date");
      if(!dateOK(date))fail("invalid_request");
      return json(await store.import(date,await bytes(req,MAX_ARTIFACT),url.searchParams.get("replace")));
    }
    if(path==="/api/v1/archive"&&method==="GET")return json(await store.archive(url.searchParams.get("lang"),await owner(req)));
    if(path==="/api/v1/sessions"&&method==="POST"){
      const body=await readJSON(req);
      if(Object.keys(body).some(k=>!["language","date","number"].includes(k))||!languageOK(body.language)||("date" in body&&typeof body.date!=="string"))fail("invalid_request");
      const date=body.date||"";
      let hash=await owner(req),token="";
      if(!hash){token=randomID();hash=await sha256(token)}
      const view=await store.start(hash,body.language,date,body.number);
      return json(view,200,token?{"Set-Cookie":cookie(token)}:{});
    }
    if(path==="/api/v1/stats"&&method==="GET"){
      const hash=await owner(req);
      return json(hash?await store.stats(hash):{started:0,won:0,guesses:0,hints:0});
    }
    const match=path.match(/^\/api\/v1\/sessions\/([a-f0-9]{64})(?:\/(guesses|hints))?$/);
    if(match){
      const hash=await owner(req);
      if(!hash)fail("not_found",404);
      if(method==="GET"&&!match[2])return json(await store.get(hash,match[1]));
      if(method==="POST"&&match[2]){
        const rawSince=url.searchParams.get("since");
        const since=rawSince!==null&&/^\d{1,16}$/.test(rawSince)?Number(rawSince):null;
        const {view,timing}=await store.act(hash,match[1],normalizeAction(match[2]==="guesses"?"guess":"hint",await readJSON(req)),new Date(),since);
        const metrics=Object.entries(timing).map(([name,value])=>name==="attempts"?`cas;desc="${value}"`:`${name};dur=${Math.max(0,value).toFixed(2)}`).join(", ");
        return json(view,200,{"Server-Timing":metrics});
      }
    }
    fail("not_found",404);
  }
  if(method!=="GET"&&method!=="HEAD")fail("not_found",404);
  const file=path==="/"?assets["/"]:Object.hasOwn(assets,path)?assets[path]:undefined;
  if(!file)fail("not_found",404);
  return new Response(method==="HEAD"?null:file.body,{headers:{...headers,"Content-Type":file.type,"Cache-Control":path==="/"?"no-cache":"public, max-age=31536000, immutable"}});
}
export default {async fetch(req,env){
  try{return await handle(req,env)}catch(e){
    if(e instanceof GameError)return json({error:e.code},e.status,e.status===429||e.status===503?{"Retry-After":"1"}:{});
    console.error("Censorly Sites request failed");return json({error:"internal_error"},500);
  }
}};
