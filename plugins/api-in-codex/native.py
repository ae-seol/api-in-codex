"""Launch the installed Windows desktop app in a separate, API-backed profile."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import uuid
from urllib.parse import urlencode

sys.path.insert(0,str(Path(__file__).resolve().parent))
import desktop as d
import ledger as L
import platform_support as host
import projects

BASE=Path.home()/".api-in-codex"/"official"
PROFILE=BASE/"codex"
UI=BASE/"desktop"
PROVIDER="api-in-codex-native"
MARKER="# API in Codex · isolated desktop"


def installed_app():
    ps=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    query=("[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
           "$p=Get-AppxPackage -Name OpenAI.Codex | Where-Object { $_.PublisherId -eq '2p2nqsd0c76g0' } "
           "| Sort-Object Version -Descending | Select-Object -First 1; "
           "if($p){Join-Path $p.InstallLocation 'app\\ChatGPT.exe'}")
    proc=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-Command",query],stdin=subprocess.DEVNULL,
                        capture_output=True,creationflags=host.NO_WINDOW,timeout=20)
    path=Path(proc.stdout.decode("utf-8-sig").strip())
    if proc.returncode or not path.is_absolute() or not path.is_file() or path.name!="ChatGPT.exe":
        raise L.PluginError("Windows Codex desktop app not found.")
    alias=Path(os.environ["LOCALAPPDATA"])/"Microsoft/WindowsApps/chatgpt-desktop.exe"
    if not alias.is_file():
        raise L.PluginError("Enable the registered chatgpt-desktop.exe app execution alias.")
    return alias


def model_catalog():
    # Never add aliases or expose a hidden model in the official picker.
    rows=[r for r in d.models() if r.get("visibility")=="list" and r.get("supported_in_api") is True
          and re.fullmatch(r"gpt-[a-z0-9.-]+",r.get("slug",""))]
    if not rows or d.MODEL not in {m["slug"] for m in rows}:
        raise L.PluginError("Astra 6.3 is missing from your current Codex catalog.")
    return rows


def atomic_write(path,data):
    if path.is_symlink() or path.parent.resolve()!=path.parent:
        raise L.PluginError("Check API profile paths.")
    temp=path.with_name("new-"+uuid.uuid4().hex+".tmp")
    with temp.open("xb") as f:
        f.write(data)
    temp.replace(path)


def prepare():
    for path in (BASE,PROFILE,UI):
        path.mkdir(mode=0o700,parents=True,exist_ok=True)
        if path.resolve()!=path or path.resolve()==d.HOME:
            raise L.PluginError("Cannot isolate this profile.")


def configure(profile,server,rows):
    import tomllib
    if profile.resolve()==d.HOME or profile.resolve()!=profile:
        raise L.PluginError("Invalid desktop profile.")
    catalog=profile/"api-models.json"
    config=profile/"config.toml"
    address=f"http://{d.LOOPBACK}:{server.server_port}/v1"
    if config.exists():
        text=config.read_text("utf-8-sig")
        if MARKER not in text:
            raise L.PluginError("Another configuration owns this profile.")
        # Preserve app-side edits, permissions, and the last model selection.
        text,n=re.subn(r'(?m)^base_url[ \t]*=[ \t]*["\x27]http://127\.0\.0\.1:\d+/v1["\x27][ \t]*$',
                       lambda _:"base_url = "+json.dumps(address),text)
        if n!=1:
            raise L.PluginError("Check the isolated API provider.")
    else:
        text=f"""{MARKER}
model_provider = "{PROVIDER}"
model = "{d.MODEL}"
model_reasoning_effort = "max"
service_tier = "fast"
model_catalog_json = {json.dumps(str(catalog),ensure_ascii=False)}

[features]
prefer_mxc = true

[shell_environment_policy]
exclude = ["{d.TOKEN}"]

[model_providers.{PROVIDER}]
name = "Project API"
base_url = "{address}"
env_key = "{d.TOKEN}"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
"""
    cfg=tomllib.loads(text)
    p=cfg.get("model_providers",{}).get(PROVIDER,{})
    if (cfg.get("model_provider")!=PROVIDER or cfg.get("model_catalog_json")!=str(catalog)
            or p.get("base_url")!=address or p.get("env_key")!=d.TOKEN
            or p.get("requires_openai_auth") or p.get("auth") or p.get("gateway_oauth")
            or p.get("wire_api")!="responses"):
        raise L.PluginError("API provider mismatch. Nothing launched.")
    atomic_write(catalog,L.encode({"models":rows}))
    atomic_write(config,text.encode("utf8"))
    server.native_models=frozenset(m["slug"] for m in rows)


def arguments(app,project,thread=None):
    if thread and not L.THREAD.fullmatch(thread):
        raise L.PluginError("Invalid chat.")
    url="codex://threads/"+thread if thread else "codex://threads/new?"+urlencode({"path":str(project)})
    return [str(app),"--user-data-dir="+str(UI),url]


def environment(server=None):
    env=d.window_env(PROFILE,server)
    env.update(CODEX_SQLITE_HOME=str(PROFILE),CODEX_ELECTRON_USER_DATA_PATH=str(UI))
    return env


def report(data):
    atomic_write(BASE/"status.json", L.encode(data))


def activate(app,project,thread=None,main=False):
    if main:
        if not thread or not L.THREAD.fullmatch(thread):
            raise L.PluginError("Invalid Codex chat.")
        args=[str(app),"codex://threads/"+thread]
        env=d.window_env(d.HOME)
    else:
        env=environment()
        args=arguments(app,project,thread)
    other=subprocess.Popen(args,env=env,cwd=BASE if BASE.exists() else project,stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        if other.wait(timeout=4):
            raise L.PluginError("Windows could not open the chat.")
    except subprocess.TimeoutExpired:
        if not main:
            raise L.PluginError("Check the API window before trying again.")


def send_result(**data):
    print(json.dumps(data),flush=True)


def open_devices(ref=None):
    """Only the main, signed-in desktop can select its paired remote computers."""
    if ref is not None and ref not in {row["ref"] for row in projects.remote_projects(d.HOME)}:
        raise L.PluginError("Remote project changed. Refresh the project list.")
    subprocess.Popen([str(installed_app()),"codex://settings/connections/devices"],
                     cwd=d.HOME,env=d.window_env(d.HOME),stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return {"answer":"Device settings opened. Use the project picker in the signed-in app to start a remote chat."}


def run():
    import msvcrt
    req=json.loads(sys.stdin.buffer.readline(8193).decode("utf-8-sig"))
    if req.get("action")!="open":
        raise L.PluginError("Choose Run with new chat in the plugin.")
    project=Path.cwd().resolve()
    thread=req.get("id")
    label=req.get("profile","API")
    if thread:
        projects.check_chat(PROFILE,project,label,thread)
    app=installed_app()
    if label=="Codex":
        activate(app,project,thread,main=True)
        send_result(answer="Codex · chat opened")
        return
    if not L.state()["ready"]:
        raise L.PluginError("Save a project key first.")
    prepare()
    with (BASE/"instance.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            activate(app,project,thread)
            send_result(answer="API · existing profile · "+("chat reopened" if thread else "new chat requested"))
            return
        rows=model_catalog()
        with d.Server((d.LOOPBACK,0),d.Handler) as server:
            configure(PROFILE,server,rows)
            status={"state":"starting","models":len(rows),"provider":PROVIDER,
                    "pid":0,"requests":0,"completed":0}
            report(status)
            def observed(params,compact,success):
                with server.lock:
                    status.update(last_model=params["model"],last_action="compact" if compact else "response",
                                  last_success=success, requests=status["requests"]+1,
                                  completed=status["completed"]+int(success))
                    report(status)
            server.report=observed
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                command=arguments(app,project,thread)
                process=subprocess.Popen(command,env=environment(server),cwd=BASE,stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                status.update(pid=process.pid,state="running")
                report(status)
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    send_result(answer="API · profile started · "+("chat reopened" if thread else "new chat requested"),models=len(rows))
                else:
                    raise L.PluginError("The desktop process exited. Check the Windows app alias.")
                code=process.wait()
                status.update(state="closed",exit=code)
                report(status)
            finally:
                server.stopping.set()
                server.shutdown()
                with server.lock:
                    for rid in server.running:
                        L.finish(rid,"cancelled")


if __name__=="__main__":
    try:
        run()
    except Exception as e:
        send_result(error=str(e) if isinstance(e,L.PluginError) else "Cannot open the API profile. Check the desktop app.")
        sys.exit(1)
