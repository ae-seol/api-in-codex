"""Smoke-test a disposable plugin with real Codex stdio RPCs and no model turn."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"checks"))
sys.path.insert(0,str(root/"plugins/api-in-codex"))
import panel_probe as probe
import desktop as d
import projects


class Session(projects.ProjectClient):
    plugins=True
    methods=projects.ProjectClient.methods+("thread/start","mcpServerStatus/list","mcpServer/resource/read","mcpServer/tool/call")


def run(folder):
    os.chdir(folder)
    for name in list(os.environ):
        if name.startswith(("OPENAI_","CODEX_","CHATGPT_","API_IN_CODEX_")):
            del os.environ[name]
    home=folder/"home"
    profile=home/".codex"
    profile.mkdir(parents=True)
    os.environ.update(HOME=str(home),USERPROFILE=str(home),CODEX_HOME=str(profile),CODEX_SQLITE_HOME=str(profile),
                      CODEX_THREAD_ID=str(uuid.uuid4()))
    d.HOME=profile
    cli=Path(shutil.which("codex.exe" if os.name=="nt" else "codex"))
    d.codex_executable=lambda: cli
    tag="fe09b155067a"
    assert Path.home().resolve()==home and profile.samefile(Path(os.getenv('CODEX_HOME')))
    with probe.installed(42116,tag) as package:
        with Session(profile) as app:
            tid=app.call("thread/start",dict(cwd=str(folder),ephemeral=True,sandbox="read-only"))["thread"]["id"]
            rows=app.call("mcpServerStatus/list",dict(threadId=tid,limit=100))["data"]
            found=[r for r in rows if r.get("name","").endswith("panel_check")]
            assert len(found)==1,[(r["name"],list(r.get("tools",{}))) for r in rows]
            name=found[0]["name"]
            tools=found[0]["tools"]
            assert set(tools)=={"panel_echo","panel_check"},list(tools)
            assert tools["panel_check"]["_meta"]["openai/ui"]["entrypoints"]==[{"type":"thread"}]
            assert all(info["annotations"]["readOnlyHint"] for info in tools.values())
            print("Panel catalog ready",flush=True)
            doc=app.call("mcpServer/resource/read",dict(threadId=tid,server=name,uri=probe.URI))
            doc=doc["contents"][0]
            assert doc["mimeType"]==probe.MIME and tag in doc["text"]
            assert doc["_meta"]["ui"]["csp"]["connectDomains"]==["http://127.0.0.1:42116"]
            print("Panel resource OK",flush=True)
            app.call("mcpServer/tool/call",dict(threadId=tid,server=name,tool="panel_check",arguments={}))
            args=dict(threadId=tid,server=name,tool="panel_echo",arguments=dict(nonce="a"*32))
            echo=app.call("mcpServer/tool/call",args)
            assert echo["structuredContent"]["nonce"]=="a"*32
            assert echo["structuredContent"]["tag"]==tag
            assert all((package/("observed-"+name)).is_file() for name in probe.EVENTS)
            print("Panel echo OK · no turn started")
    assert not list((home/".api-in-codex").iterdir())
    assert not any(p.name=="check.py" for p in profile.rglob("check.py"))
    print("Temporary plugin removed")


if __name__=="__main__":
    previous=Path.cwd()
    with tempfile.TemporaryDirectory(prefix="aic-panel-",ignore_cleanup_errors=True) as tmp:
        try:
            run(Path(tmp).resolve())
        finally:
            os.chdir(previous)
