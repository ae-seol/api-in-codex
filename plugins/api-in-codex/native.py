"""Launch the installed desktop app in a separate, API-backed profile."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from contextlib import closing
from urllib.parse import urlencode

sys.path.insert(0,str(Path(__file__).resolve().parent))
import desktop as d
import ledger as L
from openai_api import token_usage
import platform_support as host
import projects

BASE=Path.home()/".api-in-codex"/"official"
PROFILE=BASE/"codex"
UI=BASE/"desktop"
PROVIDER="api-in-codex-native"
MARKER="# API in Codex · isolated desktop"


def installed_app():
    if host.MAC:
        for bundle in host.mac_bundles():
            path=host.mac_executable(bundle)
            if path:
                return path
        raise L.PluginError("A signed Codex desktop app is required in Applications.")
    if not host.WINDOWS:
        raise L.PluginError("Use the desktop launcher on Windows or macOS.")
    if not host.windows_app():
        raise L.PluginError("Windows Codex desktop app not found.")
    alias=Path(os.environ["LOCALAPPDATA"])/"Microsoft/WindowsApps/chatgpt-desktop.exe"
    if not alias.is_file():
        raise L.PluginError("Enable the registered chatgpt-desktop.exe app execution alias.")
    return alias


def model_catalog():
    # Source only real, listed API models from the regular Codex catalog.
    catalog=d.models()
    if not any(r.get("slug")==d.MODEL for r in catalog):
        # A fresh standalone CLI may ship an older catalog than the installed app.
        bundled=host.desktop_cli()
        if bundled and not bundled.samefile(d.codex_executable()):
            catalog=d.models(bundled)
    rows=[r for r in catalog if r.get("visibility")=="list" and r.get("supported_in_api") is True
          and re.fullmatch(r"gpt-[a-z0-9.-]+",r.get("slug",""))
          and not r["slug"].endswith(("-api-fast","-api-ultrafast","-api-memoryless"))]
    if not rows or d.MODEL not in {m["slug"] for m in rows}:
        raise L.PluginError("Astra 6.3 is missing from the model catalog. Update the Codex app and CLI.")
    return rows


def picker(rows):
    """Add explicit speed choices and one standalone Memoryless entry per model."""
    entries=[]
    routes={}
    slugs={row["slug"] for row in rows}
    for row in rows:
        model=row["slug"]
        if model in routes:
            continue
        advertised=set(row.get("additional_speed_tiers") or ())
        advertised.update(x.get("id") for x in row.get("service_tiers") or () if isinstance(x,dict))
        speeds=[("Standard","default")]
        if advertised.intersection(("priority","fast")):
            speeds.append(("Fast","priority"))
        if "ultrafast" in advertised and model in {"gpt-6.2-sol","gpt-6.2-astra","gpt-6-astra","gpt-6.1-sol"}:
            speeds.append(("Ultrafast","ultrafast"))
        for mode,tier in [*speeds,("Memoryless","default")]:
            memoryless=mode=="Memoryless"
            choice=model if mode=="Standard" else model+"-api-"+mode.lower()
            if choice!=model and choice in slugs:
                raise L.PluginError("Duplicate picker entry in the Codex catalog.")
            # Keep all capabilities and effort levels. Avoid a second, conflicting
            # speed toggle when an app version also shows the native control.
            item=dict(row,slug=choice,priority=len(entries)+1,additional_speed_tiers=[],service_tiers=[])
            item.pop("default_service_tier",None)
            if len(speeds)>1 or memoryless:
                label=(row.get("display_name") or model).replace("-Astra"," Astra").replace("-Sol"," Sol")
                item["display_name"]=label+" · "+mode
            if choice!=model:
                item.update(availability_nux=None,upgrade=None)
                item["description"]=("Only this message and its attachments. No history or tools. "
                                     "Standard speed. Chat stays in Codex." if memoryless else
                                     mode+" processing for "+model+". Higher API rates apply.")
            entries.append(item)
            routes[choice]=d.PickerRoute(model,tier,memoryless)
    return entries,routes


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


def first_workspace(project):
    """Give an empty API desktop its selected folder before opening a thread.

    Desktop checks its saved workspace list before following a chat link.
    The app-server's project list alone does not populate that list on first use.
    Called only by the owner of instance.lock, before the app starts.
    """
    if PROFILE.resolve()!=PROFILE or PROFILE==d.HOME or PROFILE!=BASE/"codex":
        raise L.PluginError("Cannot isolate this profile.")
    db=PROFILE/".codex-global-state.sqlite"
    legacy=PROFILE/".codex-global-state.json"
    keys=("local-projects","project-order")

    def empty(state):
        return (isinstance(state,dict) and state.get(keys[0],{})=={}
                and state.get(keys[1],[])==[] and not state.get("electron-saved-workspace-roots"))

    def selected():
        with projects.ProjectClient(PROFILE) as app:
            project_id=projects.project_id(app,project)
        if not isinstance(project_id,str) or not L.THREAD.fullmatch(project_id):
            return None
        now=int(time.time()*1000)
        row=dict(id=project_id,name=project.name or str(project),rootPaths=[str(project)],
                 createdAt=now,updatedAt=now)
        return {keys[0]:{project_id:row},keys[1]:[project_id]}

    def plain(path):
        return (not path.is_symlink() and path.resolve()==path and
                (not path.exists() or path.is_file() and path.stat().st_nlink==1))

    try:
        if not plain(db):
            return
        if not db.exists():
            # The official app imports this file when creating its settings store.
            if not plain(legacy):
                return
            previous=legacy.read_bytes() if legacy.exists() else None
            state=json.loads(previous) if previous is not None else {}
            if not empty(state):
                return
            entry=selected()
            if (not entry or db.exists() or not plain(legacy)
                    or (legacy.read_bytes() if legacy.exists() else None)!=previous):
                return
            atomic_write(legacy,L.encode({**state,**entry}))
            return

        # A profile stopped on the welcome screen has already migrated. Only
        # fill an explicitly empty list, preserving all other settings and rows.
        if not all(plain(db.with_name(db.name+suffix)) for suffix in ("-wal","-shm","-journal")):
            return
        query="SELECT key,value FROM settings WHERE scope='global' AND key IN (?,?,?)"
        def vacant(conn):
            values={key:json.loads(raw) for key,raw in conn.execute(query,(*keys,"electron-saved-workspace-roots"))}
            return keys[0] in values and empty(values)
        with closing(projects.readonly_db(db)) as read:
            if not vacant(read):
                return
        entry=selected()
        if not entry or not plain(db):
            return
        with closing(sqlite3.connect(db.as_uri()+"?mode=rw",uri=True,timeout=1)) as con,con:
            con.execute("PRAGMA trusted_schema=OFF")
            con.execute("BEGIN IMMEDIATE")
            if (not vacant(con) or con.execute(
                    "SELECT 1 FROM sqlite_master WHERE tbl_name='settings' AND type IN ('trigger','view')").fetchone()):
                return
            for key,value in entry.items():
                con.execute("INSERT INTO settings(scope,key,value) VALUES ('global',?,?) "
                            "ON CONFLICT(scope,key) DO UPDATE SET value=excluded.value",
                            (key,L.encode(value).decode("utf8")))
    except (OSError,sqlite3.Error,ValueError,L.PluginError):
        # On other desktop formats leave setup to the official app.
        return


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
        # Leave reasoning effort to the selected model until the user chooses one.
        features="[features]\nprefer_mxc = true\n\n" if host.WINDOWS else ""
        text=f"""{MARKER}
model_provider = "{PROVIDER}"
model = "{d.MODEL}"
service_tier = "default"
model_catalog_json = {json.dumps(str(catalog),ensure_ascii=False)}

{features}[shell_environment_policy]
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
    entries,routes=picker(rows)
    atomic_write(catalog,L.encode({"models":entries}))
    atomic_write(config,text.encode("utf8"))
    server.native_models=frozenset(m["slug"] for m in rows)
    server.routes=routes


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


def status():
    """Profile-wide last response, including explicit requests that were downgraded."""
    notice="Choose speed in the API window’s model picker."
    try:
        state=json.loads((BASE/"status.json").read_bytes())
        if state.get("provider")!=PROVIDER:
            return {"speedNotice":notice}
        phase=state.get("state")
        if phase not in ("starting","running","closing","closed"):
            return {"speedNotice":notice}
        result={"notice":"Last launch · "+phase+" · completed="+str(int(state.get("completed",0)))}
        if isinstance(state.get("closeMs"),int):
            result.update(closeMs=state["closeMs"],returned=state.get("returned",0))
            result["notice"]+=f" · Returned {result['returned']} · {result['closeMs']/1000:.2f}s"
        if state.get("trayOpen") and phase=="running":
            result["notice"]+=" · API app still in tray. Quit the API app to finish."
        if state.get("returnFailures"):
            result["notice"]+=" · Return incomplete. Use Copy & Fork → Continue with Codex."
        if phase=="running" and "pickerChoices" not in state:
            notice="Restart the API window once to load speed choices."
        last=state.get("lastResponse") or {}
        model=last.get("model","")
        if re.fullmatch(r"gpt-[a-z0-9.-]{1,80}",model):
            speeds={"default":"Standard","priority":"Fast","fast":"Fast","ultrafast":"Ultrafast",
                    "scale":"Scale","flex":"Flex"}
            used=speeds.get(last.get("serviceTier"))
            wanted=speeds.get(last.get("requestedTier"))
            effort=last.get("effort")
            notice="Last API response · "+model
            if effort in d.EFFORTS:
                notice+=" · "+effort.capitalize()
            notice+=" · "+(used or "Speed unknown")
            if wanted and wanted!=used:
                notice+=" ("+wanted+" requested)"
            result["lastResponse"]={k:v for k,v in last.items() if
                k=="model" or k in ("serviceTier","requestedTier") and v in d.TIERS or
                k in ("effort","requestedEffort") and v in d.EFFORTS or
                k=="requestRef" and isinstance(v,str) and re.fullmatch("[0-9a-f]{12}",v)}
            usage=token_usage(last.get("usage"))
            if last.get("mode")=="memoryless":
                result["lastResponse"]["mode"]="memoryless"
                notice+=" · Memoryless"
            if usage:
                result["lastResponse"]["usage"]=usage
                if "input_tokens" in usage and "output_tokens" in usage:
                    notice+=f" · Tokens in {usage['input_tokens']:,} / out {usage['output_tokens']:,}"
        return dict(result,speedNotice=notice)
    except (AttributeError,OSError,TypeError,ValueError):
        return {"speedNotice":notice}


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
            raise L.PluginError("Codex could not open the chat.")
    except subprocess.TimeoutExpired:
        if not main:
            raise L.PluginError("Check the API window before trying again.")


def send_result(**data):
    print(json.dumps(data),flush=True)


def new_return_chat(project):
    # A blank desktop chat is not durable until named. Never guess which chat
    # appeared most recently. Verify the saved ID in an independent RPC process.
    from datetime import datetime
    import handoff

    class Starter(projects.ProjectClient):
        methods=("initialize","initialized","project/list","project/create","thread/start","thread/read","thread/name/set")

    def verify(row,tid):
        if (row.get("id")!=tid or row.get("modelProvider")!=PROVIDER
                or row.get("projectId")!=project_id or not Path(row["cwd"]).samefile(project)
                or row.get("forkedFromId")):
            raise L.PluginError("Could not verify a new API chat in the selected folder.")

    with Starter(PROFILE) as app:
        project_id=projects.project_id(app,project)
        row=app.call("thread/start",dict(cwd=str(project),projectId=project_id,
                                         threadSource="user",modelProvider=PROVIDER))["thread"]
        tid=handoff.check_id(row.get("id"))
        verify(row,tid)
        app.call("thread/name/set",dict(threadId=tid,name=datetime.now().strftime("API · %Y-%m-%d %H:%M:%S")))
    with Starter(PROFILE) as check:
        saved=check.call("thread/read",dict(threadId=tid,includeTurns=False))["thread"]
        verify(saved,tid)
    directory=handoff.folder(project,"API")
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    atomic_write(directory/(tid+".json"),L.encode(dict(parent=None,turn=None,auto=False,
                 workspace=L.digest(projects.norm(project)))))
    return tid


def prepare_fork():
    """Prepare the local catalog on a first launch started with Continue."""
    prepare()
    if (PROFILE/"config.toml").exists():
        return
    with (BASE/"instance.lock").open("a+b") as lock:
        try:
            host.lock_file(lock)
        except OSError:
            raise L.PluginError("Wait for the API window to finish starting.") from None
        if not (PROFILE/"config.toml").exists():
            with d.Server((d.LOOPBACK,0),d.Handler) as stub:
                configure(PROFILE,stub,model_catalog())


def run():
    req=json.loads(sys.stdin.buffer.readline(8193).decode("utf-8-sig"))
    if req.get("action")!="open":
        raise L.PluginError("Choose Run in the plugin.")
    project=Path.cwd().resolve()
    thread=req.get("id")
    label=req.get("profile","API")
    if label not in ("API","Codex") or (label=="Codex" and not thread):
        raise L.PluginError("Select a local chat.")
    auto=req.get("auto") is True and (host.WINDOWS or host.MAC) and not thread
    if thread:
        projects.check_chat(PROFILE,project,label,thread)
    def opened(message,**info):
        if auto:
            info["returnThread"]=thread
        send_result(answer=message+("chat reopened" if req.get("id") else "new chat requested"),**info)
    app=installed_app()
    if label=="Codex":
        activate(app,project,thread,main=True)
        send_result(answer="Codex · chat opened")
        return
    if not L.state()["ready"]:
        raise L.PluginError("Save a project key first.")
    prepare()
    with (BASE/"instance.lock").open("a+b") as lock:
        try:
            host.lock_file(lock)
        except OSError:
            if (BASE/"status.json").exists():
                active=json.loads((BASE/"status.json").read_bytes())
                if active.get("state")!="running":
                    raise L.PluginError("Wait for the API app to finish starting or quitting.")
            if auto:
                thread=new_return_chat(project)
            activate(app,project,thread)
            opened("API · existing profile · ")
            return
        rows=model_catalog()
        with d.Server((d.LOOPBACK,0),d.Handler) as server:
            configure(PROFILE,server,rows)
            if auto:
                thread=new_return_chat(project)
            first_workspace(project)
            status={"state":"starting","models":len(rows),"pickerChoices":len(server.routes),"provider":PROVIDER,
                    "pid":0,"requests":0,"completed":0}
            status["quitSession"]=uuid.uuid4().hex
            report(status)
            def observed(params,compact,success,receipt):
                with server.lock:
                    status.update(last_model=params["model"],last_action="compact" if compact else "response",
                                  last_success=success, requests=status["requests"]+1,
                                  completed=status["completed"]+int(success))
                    if success and not compact:
                        status["lastResponse"]=receipt
                    report(status)
            server.report=observed
            threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.1},daemon=True).start()
            try:
                command=arguments(app,project,thread)
                process=subprocess.Popen(command,env=environment(server),cwd=BASE,stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                status.update(pid=process.pid,state="running")
                report(status)
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    opened("API · profile started · ",models=len(rows))
                else:
                    raise L.PluginError("The desktop process exited. Check the installed Codex app.")
                import return_watch
                if host.WINDOWS:
                    started=return_watch.wait_windows(process,server,status)
                    code=process.returncode
                else:
                    code=process.wait()
                    started=time.monotonic()
                status.update(state="closing",exit=code)
                report(status)
            finally:
                server.stopping.set()
                server.shutdown()
                with server.lock:
                    for rid in server.running:
                        L.finish(rid,"cancelled")
        status["state"]="closed"
        return_watch.finish_session(status,started)


if __name__=="__main__":
    try:
        run()
    except Exception as e:
        send_result(error=str(e) if isinstance(e,L.PluginError) else "Cannot open the API profile. Check the desktop app.")
        sys.exit(1)
