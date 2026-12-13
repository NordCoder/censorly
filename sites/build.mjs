// Build only the deployable Sites layout; never include private puzzle data.
import {readFile,readdir,mkdir,rm,writeFile,cp} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import {join,resolve} from "node:path";
import {createRequire} from "node:module";
import {createHash} from "node:crypto";
const root=fileURLToPath(new URL("../",import.meta.url));
const require=createRequire(join(root,"apps/web/package.json"));
const {build}=require("esbuild");
const project=process.env.CENSORLY_SITE_PROJECT_ID;
if(!/^appgprj_[a-f0-9]{32}$/.test(project||""))throw Error("Set CENSORLY_SITE_PROJECT_ID to the new Censorly Site's actual ID (synthetic ID only in CI)");
const web=join(root,"apps/web/dist"),out=join(root,"sites/dist");
const assets={"/":{type:"text/html; charset=utf-8",body:await readFile(join(web,"index.html"),"utf8")}};
for(const name of (await readdir(join(web,"assets"))).sort()){
  if(!/^[a-zA-Z0-9_.-]+\.(js|css)$/.test(name))throw Error("unexpected Vite asset: "+name);
  assets["/assets/"+name]={type:name.endsWith(".js")?"text/javascript; charset=utf-8":"text/css; charset=utf-8",body:await readFile(join(web,"assets",name),"utf8")};
}
await rm(out,{recursive:true,force:true});
await mkdir(join(out,"server"),{recursive:true});
await mkdir(join(out,".openai"),{recursive:true});
await build({entryPoints:[join(root,"sites/worker.mjs")],outfile:join(out,"server/index.js"),bundle:true,format:"esm",platform:"browser",target:"es2022",minifySyntax:true,legalComments:"eof",plugins:[{name:"embedded-web",setup(b){b.onResolve({filter:/^censorly:assets$/},()=>({path:"assets",namespace:"embedded-web"}));b.onLoad({filter:/.*/,namespace:"embedded-web"},()=>({contents:"export const assets="+JSON.stringify(assets),loader:"js"}))}}]});
await writeFile(join(out,".openai/hosting.json"),JSON.stringify({d1:"CENSORLY_DB",r2:null,project_id:project,capabilities:[]},null,2)+"\n");
await cp(join(root,"sites/drizzle"),join(out,".openai/drizzle"),{recursive:true});
const bundle=await readFile(join(out,"server/index.js"));
console.log(JSON.stringify({worker_bytes:bundle.length,sha256:createHash("sha256").update(bundle).digest("hex"),files:["server/index.js",".openai/hosting.json",".openai/drizzle/0000_censorly.sql",".openai/drizzle/0001_daily_revisions.sql",".openai/drizzle/0002_catalog.sql",".openai/drizzle/0003_session_replays.sql",".openai/drizzle/meta/_journal.json"]}));
