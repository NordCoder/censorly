import importlib.util
import json
from pathlib import Path
import zipfile
import pytest

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location("preflight",ROOT/"scripts/sites-release-preflight.py")
preflight=importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)

PROJECT="appgprj_"+"1"*32


def bundle(tmp_path):
    dist=tmp_path/"dist"
    for name in preflight.FILES:
        path=dist/name
        path.parent.mkdir(parents=True,exist_ok=True)
        if name.startswith(".openai/drizzle/"):
            path.write_bytes((ROOT/"sites/drizzle"/name.removeprefix(".openai/drizzle/")).read_bytes())
        elif name==".openai/hosting.json":
            path.write_text(json.dumps({"d1":"CENSORLY_DB","r2":None,"project_id":PROJECT,"capabilities":[]}))
        else:
            path.write_text("export default {};")
    return dist


def test_preflight_packaging_is_exact_and_deterministic(tmp_path):
    entries=preflight.inspect_bundle(bundle(tmp_path),PROJECT,ROOT/"sites/drizzle")
    a,b=tmp_path/"a.zip",tmp_path/"b.zip"
    assert preflight.package(entries,a)==preflight.package(entries,b)
    with zipfile.ZipFile(a) as z:
        assert set(z.namelist())=={"dist/"+k for k in preflight.FILES}
        assert z.read("dist/server/index.js")==entries["server/index.js"]


def test_preflight_rejects_extra_files_and_modified_migration(tmp_path):
    dist=bundle(tmp_path)
    extra=dist/"private.sqlite"
    extra.write_bytes(b"private")
    with pytest.raises(ValueError,match="unexpected"):
        preflight.inspect_bundle(dist,PROJECT,ROOT/"sites/drizzle")
    extra.unlink()
    path=dist/".openai/drizzle/0003_session_replays.sql"
    path.write_text("DROP TABLE censorly_sessions;")
    with pytest.raises(ValueError,match="differs"):
        preflight.inspect_bundle(dist,PROJECT,ROOT/"sites/drizzle")


def test_preflight_rejects_symlinks_and_wrong_project(tmp_path):
    dist=bundle(tmp_path)
    with pytest.raises(ValueError,match="hosting manifest"):
        preflight.inspect_bundle(dist,"appgprj_"+"2"*32,ROOT/"sites/drizzle")
    with pytest.raises(ValueError,match="non-synthetic"):
        preflight.inspect_bundle(dist,preflight.SYNTHETIC,ROOT/"sites/drizzle")
    (dist/"alias").symlink_to(dist/"server/index.js")
    with pytest.raises(ValueError,match="symlink"):
        preflight.inspect_bundle(dist,PROJECT,ROOT/"sites/drizzle")
