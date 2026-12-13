"""Local fail-closed Sites release preflight. Does not deploy or import articles.

Run in a dedicated clean checkout with dependencies installed (see release
runbook). Only a tested, byte-identical Worker bundle can be packaged.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
import zipfile

ROOT=Path(__file__).resolve().parents[1]
MIGRATIONS=("0000_censorly","0001_daily_revisions","0002_catalog","0003_session_replays")
FILES=("server/index.js",".openai/hosting.json",
       *(f".openai/drizzle/{tag}.sql" for tag in MIGRATIONS),
       ".openai/drizzle/meta/_journal.json")
PROJECT=re.compile(r"appgprj_[a-f0-9]{32}")
SYNTHETIC="appgprj_"+"0"*32


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT,text=True).strip()


def require_checkout(expected):
    if not re.fullmatch(r"[a-f0-9]{40}",expected) or git("rev-parse","HEAD")!=expected:
        raise ValueError("checkout does not match exact expected commit")
    if git("status","--porcelain","--untracked-files=no"):
        raise ValueError("tracked checkout is dirty")
    # npm install currently generates this one untracked test lockfile.
    untracked=set(git("ls-files","--others","--exclude-standard").splitlines())
    if untracked-{"sites/package-lock.json"}:
        raise ValueError("unexpected untracked checkout files")
    # Vite loads ignored dotenv files even with a clean git status.
    for directory in (ROOT,ROOT/"apps/web",ROOT/"sites"):
        if any(p.name!=".env.example" for p in directory.glob(".env*")):
            raise ValueError("local dotenv file in release checkout")


def inspect_bundle(dist, project, migrations):
    """Strict allowlist; never package arbitrary local files or symlinks."""
    dist=Path(dist)
    if dist.is_symlink() or not dist.is_dir():
        raise ValueError("missing or symlinked dist")
    entries={}
    for path in dist.rglob("*"):
        if path.is_symlink():
            raise ValueError("symlink in deployable bundle")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("nonregular bundle entry")
        entries[path.relative_to(dist).as_posix()]=path.read_bytes()
    if set(entries)!=set(FILES):
        raise ValueError("unexpected or missing deployable bundle files")
    if not PROJECT.fullmatch(project) or project==SYNTHETIC:
        raise ValueError("actual non-synthetic project ID required")
    hosting=json.loads(entries[".openai/hosting.json"])
    if hosting!={"d1":"CENSORLY_DB","r2":None,"project_id":project,"capabilities":[]}:
        raise ValueError("unexpected hosting manifest")
    journal=json.loads(entries[".openai/drizzle/meta/_journal.json"])
    rows=journal["entries"]
    if (journal.get("dialect")!="sqlite" or [r["tag"] for r in rows]!=list(MIGRATIONS)
            or [r["idx"] for r in rows]!=list(range(len(MIGRATIONS)))
            or any(a["when"]>=b["when"] for a,b in zip(rows,rows[1:]))):
        raise ValueError("unexpected migration journal")
    for tag in (*[f"{x}.sql" for x in MIGRATIONS],"meta/_journal.json"):
        if entries[".openai/drizzle/"+tag]!=(Path(migrations)/tag).read_bytes():
            raise ValueError("bundled migration differs from checkout")
    if not entries["server/index.js"]:
        raise ValueError("empty Worker bundle")
    return entries


def package(entries, path):
    # Publish only a fully verified archive, and never replace an existing file.
    path=Path(path)
    with tempfile.TemporaryDirectory(prefix=".release-stage-",dir=path.parent) as stage:
        temp=Path(stage)/"package.zip"
        with zipfile.ZipFile(temp,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
            for name,data in sorted(entries.items()):
                info=zipfile.ZipInfo("dist/"+name,date_time=(1980,1,1,0,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED
                info.external_attr=0o100644<<16
                archive.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        with zipfile.ZipFile(temp) as archive:
            if archive.testzip() is not None or set(archive.namelist())!={"dist/"+n for n in entries}:
                raise ValueError("archive integrity check failed")
            if any(archive.read("dist/"+n)!=v for n,v in entries.items()):
                raise ValueError("packaged bytes differ")
        checksum=sha(temp.read_bytes())
        os.link(temp,path)
        return checksum

def run_phase(report, output, name, args, env, cwd=ROOT, timeout=900):
    start=time.monotonic()
    row={"name":name,"status":"failed","log":name+".log"}
    report["phases"].append(row)
    try:
        with (output/row["log"]).open("xb") as log:
            proc=subprocess.run(args,cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=timeout)
        row["exit_code"]=proc.returncode
        row["status"]="passed" if proc.returncode==0 else "failed"
    except (OSError,subprocess.TimeoutExpired) as exc:
        row["error"]=type(exc).__name__
    finally:
        row["seconds"]=round(time.monotonic()-start,3)
    print(name,row["status"],flush=True)
    return row["status"]=="passed"


def browser(report,output,env):
    fixtures=output/"synthetic-fixtures"
    if not run_phase(report,output,"browser-fixtures",[sys.executable,"scripts/frontend-browser-fixtures.py",str(fixtures)],env):
        return False
    # Never point the browser suite at a live Site or an existing local server.
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1",8080))
        except OSError:
            report["phases"].append({"name":"browser","status":"failed","error":"loopback port 8080 occupied"})
            return False
    with (output/"browser-server.log").open("xb") as log:
        proc=subprocess.Popen(["node","sites/tests/serve.mjs",str(fixtures)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            ready=False
            for _ in range(60):
                if proc.poll() is not None:
                    break
                try:
                    if b"Sites browser server ready" in (output/"browser-server.log").read_bytes():
                        with urlopen("http://127.0.0.1:8080/api/v1/ready",timeout=1) as r:
                            if r.status==200:
                                ready=True
                                break
                except OSError:
                    pass
                time.sleep(1)
            if not ready:
                report["phases"].append({"name":"browser","status":"failed","error":"local server not ready"})
                return False
            return run_phase(report,output,"browser",[sys.executable,"scripts/frontend-browser.py",
                "http://127.0.0.1:8080",str(output/"browser")],env,timeout=300)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit",required=True)
    parser.add_argument("--project-id",required=True)
    parser.add_argument("--family-db",type=Path,required=True)
    parser.add_argument("--snapshots",type=Path,required=True)
    parser.add_argument("--sample-manifest",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    if output==ROOT or ROOT in output.parents or output.exists() or args.output.is_symlink():
        parser.error("output must be a new directory outside the checkout")
    if not PROJECT.fullmatch(args.project_id) or args.project_id==SYNTHETIC:
        parser.error("actual non-synthetic project ID required")
    require_checkout(args.commit)
    output.mkdir(parents=True,mode=0o700)
    report={"commit":args.commit,"project_id":args.project_id,"created_at":datetime.now(timezone.utc).isoformat(),
            "scope":"local-sites-preflight","phases":[],"package_ready":False,"live_deployment_verified":False}
    # Allowlist execution environment; never pass production admin/ingress
    # credentials or a production database URL into smoke tests.
    env={k:v for k,v in os.environ.items() if k in {"PATH","HOME","USERPROFILE","SYSTEMROOT","TMP","TEMP","TMPDIR",
        "LANG","LC_ALL","VIRTUAL_ENV","GOPATH","GOROOT","GOCACHE","PLAYWRIGHT_BROWSERS_PATH","SSL_CERT_FILE","SSL_CERT_DIR"}}
    env["CENSORLY_SITE_PROJECT_ID"]=args.project_id
    env["PYTHONDONTWRITEBYTECODE"]="1"
    try:
        node=subprocess.check_output(["node","--version"],env=env,text=True).strip()
        report["versions"]={"node":node,"python":sys.version.split()[0]}
        if not node.startswith("v24.") or sys.version_info<(3,12):
            raise ValueError("Node 24 and Python 3.12+ required")
        report["input_sha256"]={"sample_manifest":sha(args.sample_manifest.read_bytes()),
                               "snapshot_lock":sha((args.snapshots/"snapshots.lock.json").read_bytes())}
        phase=lambda name,command,**kw:run_phase(report,output,name,command,env,**kw)
        phase("python",[sys.executable,"-m","pytest","apps/compiler/tests"])
        phase("go-format",["make","check-go-format"])
        phase("go-vet",["go","vet","./..."],cwd=ROOT/"apps/server")
        phase("go",["go","test","-race","./..."],cwd=ROOT/"apps/server")
        phase("web",["npm","--prefix","apps/web","test"])
        phase("sites",["npm","--prefix","sites","test"])
        built=phase("build",["npm","--prefix","sites","run","build"])
        entries=None
        if built:
            entries=inspect_bundle(ROOT/"sites/dist",args.project_id,ROOT/"sites/drizzle")
            report["bundle_files"]={k:sha(v) for k,v in sorted(entries.items())}
            phase("d1-runtime",["npm","--prefix","sites","run","test:runtime"])
            browser(report,output,env)
        phase("family-release",[sys.executable,"scripts/accept-family-release.py","--db",str(args.family_db.resolve()),
             "--snapshots",str(args.snapshots.resolve()),"--sample-manifest",str(args.sample_manifest.resolve()),
             "--output",str(output/"family-release.json")],timeout=3600)
        evidence=output/"family-release.json"
        if evidence.is_file():
            lexical=json.loads(evidence.read_bytes())
            report["family_report_sha256"]=sha(evidence.read_bytes())
            report["lexicon_fingerprint"]=lexical.get("lexicon_fingerprint")
            report["family_release_gate_passed"]=lexical.get("release_gate_passed") is True
        require_checkout(args.commit)
        required={"python","go-format","go-vet","go","web","sites","build","d1-runtime","browser-fixtures","browser","family-release"}
        passed={p["name"] for p in report["phases"] if p["status"]=="passed"}
        if entries is not None and required<=passed and report.get("family_release_gate_passed"):
            if inspect_bundle(ROOT/"sites/dist",args.project_id,ROOT/"sites/drizzle")!=entries:
                raise ValueError("bundle changed after acceptance")
            archive=output/"censorly-sites.zip"
            report["package_sha256"]=package(entries,archive)
            report["package_ready"]=True
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        report["error"]=str(exc)
    finally:
        # Logs/report are local; no automatic upload of private evidence.
        (output/"release-report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("PACKAGE_READY",report["package_ready"],flush=True)
    return 0 if report["package_ready"] else 1


if __name__=="__main__":
    raise SystemExit(main())
