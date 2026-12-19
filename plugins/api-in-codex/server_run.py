"""Explicit commands executed on the connected host. No resident service or SSH."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from urllib.parse import urlencode

import desktop as d
import ledger as L
import platform_support as host
import projects

ROOT=host.data_dir()/"remote"
PROVIDER="api-in-codex-run"
SERVER_KEY="API_IN_CODEX_SERVER_KEY"
WORKER="API_IN_CODEX_WORKER"


class Starter(projects.ProjectClient):
    methods=("initialize","initialized","thread/start","thread/read","thread/name/set")


def new_chat():
    """Create a blank native conversation on this host through the official RPC."""
    cwd=Path.cwd().resolve()
    with Starter(d.HOME) as app:
        row=app.call("thread/start",dict(cwd=str(cwd),threadSource="user"))["thread"]
        tid=row["id"]
        if not L.THREAD.fullmatch(tid) or not Path(row["cwd"]).samefile(cwd):
            raise L.PluginError("Codex returned a different project.")
        app.call("thread/name/set",dict(threadId=tid,name="API · Remote"))
    with Starter(d.HOME) as check:
        saved=check.call("thread/read",dict(threadId=tid,includeTurns=False))["thread"]
        if saved["id"]!=tid or not Path(saved["cwd"]).samefile(cwd):
            raise L.PluginError("Could not verify the saved remote chat.")
    # The public routing ID is already part of Codex's Copy chat link format.
    field="electron-local-remote-control-environment-id"
    env_id=projects._local_metadata(d.HOME,(field,)).get(field)
    url="codex://threads/"+tid
    if isinstance(env_id,str) and projects.REMOTE_HOST.fullmatch("remote-control:"+env_id):
        url+="?"+urlencode({"hostId":"remote-control:"+env_id})
    return {"answer":"New remote chat ready. Use @API in Codex remote run with a task.",
            "thread":tid,"link":url}


def configured():
    if os.getenv(SERVER_KEY):
        return bool(L.KEY_PATTERN.fullmatch(os.environ[SERVER_KEY]))
    return host.WINDOWS and L.state()["ready"]


class RunServer(d.Server):
    """Reuse the desktop transport only while a worker is running."""
    def client(self,rid):
        if os.getenv(SERVER_KEY):
            return d.Client(os.environ[SERVER_KEY])
        return super().client(rid)

    def finish(self,rid,state):
        if not os.getenv(SERVER_KEY):
            super().finish(rid,state)


def chat_key():
    tid=os.environ.get("CODEX_THREAD_ID","")
    if not L.THREAD.fullmatch(tid):
        raise L.PluginError("Run this command in the connected Codex chat.")
    cwd=os.path.normcase(str(Path.cwd().resolve()))
    return L.digest(str(d.HOME)+"\0"+tid+"\0"+cwd)


@contextmanager
def exclusive(key):
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    if ROOT.is_symlink() or ROOT.resolve()!=ROOT.absolute():
        raise L.PluginError("Check the server data folder.")
    path=ROOT/(key+".lock")
    if path.is_symlink():
        raise L.PluginError("Invalid session lock.")
    with path.open("a+b") as handle:
        try:
            if host.WINDOWS:
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise L.PluginError("An API run is already active in this chat.") from None
        yield


def worker(server,session,edit):
    profile=ROOT/"codex"
    profile.mkdir(mode=0o700,exist_ok=True)
    if profile.resolve()!=profile or profile.resolve()==d.HOME or (profile/"config.toml").exists():
        raise L.PluginError("Check the isolated server profile.")
    env=d.window_env(profile,server)
    env.update(CODEX_SQLITE_HOME=str(profile),API_IN_CODEX_WORKER="1")
    provider=('{"name"="Server API",base_url="http://127.0.0.1:'+str(server.server_port)+
              '/v1",env_key="'+d.TOKEN+'",wire_api="responses",request_max_retries=0,stream_max_retries=0}')
    # This temporary worker needs no copy of the desktop's plugin directory.
    args=[str(d.codex_executable()),"exec","--json","--skip-git-repo-check",
          "--disable","plugins",
          "--sandbox","workspace-write" if edit else "read-only","-m",d.MODEL,
          "-c",'model_provider="'+PROVIDER+'"',"-c","model_providers."+PROVIDER+"="+provider,
          "-c",'shell_environment_policy.exclude=["'+d.TOKEN+'","'+SERVER_KEY+'"]',
          "-c",'shell_environment_policy.set.'+WORKER+'="1"',
          "-c",'model_reasoning_effort="max"']
    if host.WINDOWS:
        args+=["-c","features.prefer_mxc=true"]
    if session:
        if not L.THREAD.fullmatch(session):
            raise L.PluginError("Reset this API session before continuing.")
        args+=["resume",session]
    return args+["-"],env


def collect(args,env,task,expected):
    """Never relay raw event streams, CLI diagnostics or intermediate tool output."""
    with subprocess.Popen(args,cwd=Path.cwd(),env=env,stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=host.NO_WINDOW) as child:
        tid=answer=None
        complete=False
        try:
            child.stdin.write(task.encode("utf-8"))
            child.stdin.close()
            for line in child.stdout:
                row=json.loads(line)
                if row.get("type")=="thread.started":
                    tid=row.get("thread_id")
                elif row.get("type")=="item.completed":
                    item=row.get("item") or {}
                    if item.get("type")=="agent_message":
                        answer=item.get("text")
                elif row.get("type")=="turn.completed":
                    complete=True
            if child.wait() or not complete or not isinstance(answer,str) or not answer.strip():
                raise L.PluginError("Server API run failed. Check the server key, model access and Codex CLI.")
        finally:
            if child.poll() is None:
                child.kill()
    if not isinstance(tid,str) or not L.THREAD.fullmatch(tid) or (expected and tid!=expected):
        raise L.PluginError("The API session changed. Check the remote chat.")
    if L.SECRET.search(answer):
        raise L.PluginError("The response may contain credentials. Output withheld.")
    return tid,answer


def run(task,edit=False):
    if not task.strip() or len(task.encode("utf8"))>65536 or "\0" in task or L.SECRET.search(task):
        raise L.PluginError("Enter a task without credentials (up to 64 KiB).")
    if not configured():
        raise L.PluginError("Set the project key on the connected computer first. Never paste it into chat.")
    key=chat_key()
    with exclusive(key):
        with L.db() as db:
            session=L.get(db,"remote:"+key)
        with RunServer((d.LOOPBACK,0),d.Handler) as server:
            server.native_models=frozenset((d.MODEL,))
            events=[]
            server.report=lambda params,compact,success:events.append((compact,success))
            args,env=worker(server,session,edit)
            thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":0.05},daemon=True)
            thread.start()
            try:
                tid,answer=collect(args,env,task,session)
            finally:
                server.stopping.set()
                server.shutdown()
                thread.join()
            if (False,True) not in events:
                raise L.PluginError("No completed project API request detected.")
        with L.db() as db:
            L.put(db,"remote:"+key,tid)
        return {"answer":answer,"provider":"Server API","model":d.MODEL,
                "resumed":bool(session),"requests":len(events),"edit":edit}


def command(op):
    if os.getenv(WORKER) or d.HOME==(ROOT/"codex").resolve():
        raise L.PluginError("Nested API runs are disabled.")
    if op=="remote-status":
        version=json.loads((d.ROOT/".codex-plugin/plugin.json").read_bytes())["version"]
        try:
            d.codex_executable()
            cli=True
        except L.PluginError:
            cli=False
        return {"answer":"Server API · "+("key configured" if configured() else "key required"),
                "chat":bool(L.THREAD.fullmatch(os.getenv("CODEX_THREAD_ID",""))),
                "model":d.MODEL,"version":version,"cli":cli}
    if op=="remote-new":
        return new_chat()
    if op=="remote-reset":
        key=chat_key()
        with exclusive(key), L.db() as db:
            L.put(db,"remote:"+key,None)
        return {"answer":"The next Run will start a fresh API session in this chat."}
    if op in ("remote-run","remote-edit"):
        raw=sys.stdin.buffer.read(65537)
        if len(raw)>65536:
            raise L.PluginError("Task exceeds 64 KiB.")
        return run(raw.decode("utf-8-sig").strip(),edit=op=="remote-edit")
    raise L.PluginError("Unsupported server command.")
