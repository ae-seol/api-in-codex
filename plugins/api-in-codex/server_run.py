"""Explicit commands executed on the connected host. No resident service or SSH."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import tempfile
import time
import secrets
import re
import http.client
import ssl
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


def chat_link(tid):
    if not isinstance(tid,str) or not L.THREAD.fullmatch(tid):
        raise L.PluginError("Copy the current chat link in Codex.")
    field="electron-local-remote-control-environment-id"
    env_id=projects._local_metadata(d.HOME,(field,)).get(field)
    url="codex://threads/"+tid
    if isinstance(env_id,str) and projects.REMOTE_HOST.fullmatch("remote-control:"+env_id):
        url+="?"+urlencode({"hostId":"remote-control:"+env_id})
    return url


def new_chat(speed=None):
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
    url=chat_link(tid)
    import remote
    return {"answer":"Open this chat and send the API mode draft. If the draft is missing, use @API in Codex remote on.",
            "thread":tid,"link":url,"startLink":url+("&" if "?" in url else "?")+urlencode({"prompt":remote.activation(speed)})}


def configured():
    if os.getenv(SERVER_KEY):
        return bool(L.KEY_PATTERN.fullmatch(os.environ[SERVER_KEY]))
    return L.state()["ready"]


class RunServer(d.Server):
    """Reuse the desktop transport only while a worker is running."""
    probe=False
    attempted=0

    def client(self,rid):
        with self.lock:
            if self.probe and self.attempted:
                raise L.PluginError("Only one verification request is permitted.")
            self.attempted+=1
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
    if ROOT.parent==L.HOME:
        L.HOME.mkdir(mode=0o700,parents=True,exist_ok=True)
        if not host.safe_folder(L.HOME):
            raise L.PluginError("Check the API settings folder. Do not use a symlink or junction.")
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not host.safe_folder(ROOT):
        raise L.PluginError("The session directory is inaccessible or redirected. Check the host folder permissions.")
    path=ROOT/(key+".lock")
    if path.is_symlink():
        raise L.PluginError("Invalid session lock.")
    with path.open("a+b") as handle:
        try:
            host.lock_file(handle)
        except OSError:
            raise L.PluginError("An API run is already active in this chat.") from None
        yield


def worker(server,session,edit):
    profile=ROOT/"codex"
    profile.mkdir(mode=0o700,exist_ok=True)
    if (not host.safe_folder(ROOT) or not host.safe_folder(profile) or
            (d.HOME.is_dir() and profile.samefile(d.HOME)) or (profile/"config.toml").exists()):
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


def classify(raw):
    """Only emit labels from this fixed set. Never echo a CLI error or its arguments."""
    value=raw.lower()
    for label,markers in (
        ("network blocked",("os error 10013","forbidden by its access permissions","network access is disabled")),
        ("permission denied",("permission denied","access denied","access is denied","os error 5)","read-only file system")),
        ("sandbox unavailable",("sandbox setup","sandbox initialization","blocked by policy","sandbox failed","bubblewrap is unavailable")),
        ("session missing",("no saved session","no rollout found","thread not found","no session found")),
        ("provider mismatch",("modelprovidermismatch","your current provider")),
        ("profile unavailable",("failed to resolve codex_home","failed to initialize sqlite","unable to open database","database is locked","sqlite error")),
        ("CLI options unsupported",("unexpected argument","unknown feature","unrecognized option","unrecognized subcommand")),
        ("invalid configuration",("invalid configuration","invalid value","error loading config","failed to load config","config.toml")),
        ("connection refused",("connection refused","os error 10061","could not connect")),
        ("connection failed",("error sending request","stream disconnected","timed out")),
        ("model unavailable",("model is not supported","model_not_found","unsupported model")),
        ("authentication rejected",("unauthorized","incorrect api key","authentication failed")),
    ):
        if any(s in value for s in markers):
            return label
    return None


def collect(args,env,task,expected):
    """Never relay raw event streams, CLI diagnostics or intermediate tool output."""
    try:
        process=subprocess.Popen(args,cwd=Path.cwd(),env=env,stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                 creationflags=host.NO_WINDOW)
    except OSError:
        raise L.PluginError("Server CLI could not start. Check host execution permissions.") from None
    with process as child:
        tid=answer=None
        complete=False
        issue=None
        diagnostic=[None]
        def drain():
            try:
                for line in iter(lambda:child.stderr.readline(8192),b""):
                    label=classify(line.decode("utf-8","ignore"))
                    if label:
                        diagnostic[0]=label
            except (OSError,ValueError):
                pass
        reader=threading.Thread(target=drain,daemon=True)
        reader.start()
        try:
            try:
                child.stdin.write(task.encode("utf-8"))
                child.stdin.close()
            except BrokenPipeError:
                pass
            for line in child.stdout:
                try:
                    row=json.loads(line)
                except ValueError:
                    raise L.PluginError("Malformed CLI event stream.") from None
                if row.get("type")=="thread.started":
                    tid=row.get("thread_id")
                elif row.get("type") in ("error","turn.failed"):
                    issue=classify(line.decode("utf-8","ignore")) or issue
                elif row.get("type")=="item.completed":
                    item=row.get("item") or {}
                    if item.get("type")=="agent_message":
                        answer=item.get("text")
                elif row.get("type")=="turn.completed":
                    complete=True
            exit_code=child.wait()
            reader.join(2)
            if exit_code or not complete or not isinstance(answer,str) or not answer.strip():
                stage="turn" if tid else "startup"
                reason=issue or diagnostic[0] or ("missing answer" if complete else "no completed turn")
                raise L.PluginError(f"Server CLI {stage} failed ({reason}, exit {exit_code}).")
        finally:
            if child.poll() is None:
                child.kill()
    if not isinstance(tid,str) or not L.THREAD.fullmatch(tid) or (expected and tid!=expected):
        raise L.PluginError("The API session changed. Check the remote chat.")
    if L.SECRET.search(answer):
        raise L.PluginError("The response may contain credentials. Output withheld.")
    return tid,answer


def run(task,edit=False,*,follow=False,probe=False):
    if (not task.strip() or len(task.encode("utf8"))>65536 or "\0" in task or L.SECRET.search(task)
            or any(x in task for x in ("AIC1Q_","AIC1C_","AIC1R_","AIC1P_","AIC1D_"))):
        raise L.PluginError("Enter a task without credentials (up to 64 KiB).")
    if not configured():
        raise L.PluginError("Set the project key on the connected computer first. Never paste it into chat.")
    key=chat_key() if not probe else "verification"
    with exclusive(key):
        with L.db() as db:
            current=L.get(db,"revision_v4",0)
            active=L.get(db,"relay:"+key)==current
            if not probe and not active and (follow or L.get(db,"key_imported")):
                raise L.PluginError("Start API mode in this chat first. Use @API in Codex remote on.")
            session=None if probe else L.get(db,"remote:"+key)
            fast=active and not probe and L.get(db,"speed:"+key)=="fast"
        with RunServer((d.LOOPBACK,0),d.Handler) as server:
            server.probe=probe
            server.native_models=frozenset((d.MODEL,))
            server.routes={d.MODEL:(d.MODEL,"priority" if fast else "default")}
            events=[]
            server.report=lambda params,compact,success,receipt:events.append((compact,success))
            args,env=worker(server,session,edit)
            if probe:
                args[2:2]=["--ephemeral"]
            thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":0.05},daemon=True)
            thread.start()
            try:
                try:
                    tid,answer=collect(args,env,task,session)
                except L.PluginError as exc:
                    error=server.last_error or str(exc)
                    completed=sum(1 for compact,ok in events if ok and not compact)
                    raise L.PluginError(f"{error} Adapter attempts {server.attempted}, completed {completed}.") from None
            finally:
                server.stopping.set()
                server.shutdown()
                thread.join()
            if (False,True) not in events:
                raise L.PluginError("No completed project API request detected.")
        result={"provider":"Server API","model":d.MODEL,"resumed":bool(session),
                "requests":len(events),"edit":edit,"at":int(time.time())}
        if server.last_receipt:
            result.update(server.last_receipt)
        with L.db() as db:
            if L.get(db,"revision_v4",0)!=current:
                raise L.PluginError("The server key changed during the task.")
            if not probe:
                L.put(db,"remote:"+key,tid)
            L.put(db,"last:"+key,L.encode(result))
        return dict(result,answer=answer)


def verify_api():
    """One paid, isolated Codex request. No user prompt, tools or workspace files."""
    expected="API_OK_"+secrets.token_hex(5)
    before=Path.cwd()
    with tempfile.TemporaryDirectory(prefix="aic-check-",ignore_cleanup_errors=True) as folder:
        try:
            os.chdir(folder)
            result=run("Do not use tools. Reply exactly "+expected+".",probe=True)
        finally:
            os.chdir(before)
    if (result["requests"]!=1 or result.get("http")!=200 or result["answer"].strip()!=expected):
        raise L.PluginError("The server check did not return the expected reply. Do not retry automatically.")
    return dict(result,answer="API verified",verified=True)


class _LocalCheck(d.Server):
    """Local fixture for diagnostics. It cannot create a billing client."""
    def client(self,rid):
        return self

    def finish(self,rid,state):
        pass

    def desktop_response(self,compact,body,begin,write):
        if compact:
            raise L.PluginError("Unexpected compaction in a clean diagnostic.")
        begin("text/event-stream")
        def event(name,**values):
            write(b"event: "+name.encode()+b"\ndata: "+L.encode(dict(type=name,**values))+b"\n\n")
        event("response.created",response={"id":"resp_local","object":"response"})
        event("response.output_item.done",item={"type":"message","id":"msg_local","role":"assistant",
              "phase":"final_answer","content":[{"type":"output_text","text":"LOCAL_DIAGNOSTIC"}]})
        event("response.completed",response={"id":"resp_local","status":"completed","output":[]})


def diagnose():
    """Test the same CLI and project folder without a credential or model request."""
    result={"projectApiRequests":0,"test":"local fixture","tls":"not checked",
            "folder":"pending","localStart":False,"localResume":False}
    try:
        with exclusive("diagnosis"):
            result["folder"]="OK"
            with _LocalCheck((d.LOOPBACK,0),d.Handler) as server, tempfile.TemporaryDirectory(
                    prefix="check-",dir=ROOT,ignore_cleanup_errors=True) as tmp:
                server.native_models=frozenset((d.MODEL,))
                listener=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":0.05},daemon=True)
                listener.start()
                try:
                    session=None
                    for name in ("localStart","localResume"):
                        args,env=worker(server,session,False)
                        env.update(CODEX_HOME=tmp,CODEX_SQLITE_HOME=tmp)
                        session,answer=collect(args,env,"Local diagnostic",session)
                        result[name]=answer=="LOCAL_DIAGNOSTIC"
                finally:
                    server.shutdown()
                    listener.join()
    except L.PluginError as exc:
        result["error"]=str(exc)
    except OSError:
        result["error"]="Cannot access the local session folder or connector."
    # TLS handshake only. Do not send HTTP headers, API keys, prompts or files.
    conn=http.client.HTTPSConnection("api.openai.com",timeout=8)
    try:
        conn.connect()
        result["tls"]="OK"
    except ssl.SSLError:
        result["tls"]="certificate or TLS error"
    except OSError:
        result["tls"]="unavailable"
    finally:
        conn.close()
    return result


def mode(enabled,speed=None):
    key=chat_key()
    if enabled and not configured():
        raise L.PluginError("No server key. Use Device setup on the controlling desktop.")
    with exclusive(key),L.db() as con:
        L.put(con,"relay:"+key,L.get(con,"revision_v4",0) if enabled else None)
        if not enabled or speed:
            L.put(con,"speed:"+key,"fast" if enabled and speed=="fast" else None)
        selected="Fast" if L.get(con,"speed:"+key)=="fast" else "Standard"
    return {"answer":"API mode on for this chat · "+selected+". Use API off to stop." if enabled
            else "API mode off. Server context retained.","active":enabled,"speed":selected if enabled else None}


def current_code(prefix,op):
    """Resolve only the requested encrypted/public field in the latest user message."""
    kind={"remote-offer":"Q","remote-import":"D"}.get(op,"C")
    if not re.fullmatch("AIC1"+kind+"_[A-Za-z0-9_-]{16}",prefix):
        raise L.PluginError("Use the transfer code or its 22-character prefix.")
    chat_key()
    tid=os.environ["CODEX_THREAD_ID"]
    with projects.ProjectClient(d.HOME) as app:
        turns=app.call("thread/turns/list",dict(threadId=tid,sortDirection="desc",limit=1,itemsView="full"))["data"]
    message=next((i for i in reversed(turns[0]["items"]) if i.get("type")=="userMessage"),None) if turns else None
    texts=[p.get("text","") for p in (message or {}).get("content",[]) if p.get("type")=="text"]
    if op=="remote-import":
        joined="\n".join(texts)
        if (not re.search(r"(?<![\w-])remote-import\s+"+prefix,joined)
                or joined.count("AIC1D_")!=2 or joined.count("current:"+prefix)!=1):
            raise L.PluginError("Use the original registration draft in this setup chat.")
    matches=re.findall(r"(?<![A-Za-z0-9_-])"+prefix+r"[A-Za-z0-9_-]{32,1024}(?![A-Za-z0-9_-])","\n".join(texts))
    if len(matches)!=1:
        raise L.PluginError("Code unavailable. Pass the original transfer field on stdin.")
    return matches[0]


def exchange(op):
    import device_keys
    raw=sys.stdin.buffer.read(2050)
    if len(raw)>2048:
        raise L.PluginError("The transfer code is too long.")
    value=raw.decode("utf-8-sig").strip()
    if value.startswith("current:"):
        value=current_code(value[8:],op)
    elif op=="remote-import":
        raise L.PluginError("Use the short marker from this setup chat.")
    if op=="remote-import":
        import enrollment
        return enrollment.receive(value)
    if op=="remote-offer":
        return device_keys.offer(value)
    receipt=device_keys.accept(value)
    receipt["installed"]=True
    if op=="remote-accept-test":
        try:
            receipt["test"]=verify_api()
        except L.PluginError as exc:
            receipt["test"]={"verified":False,"error":str(exc)}
        except Exception:
            receipt["test"]={"verified":False,"error":"Check the host CLI. No automatic retry."}
    return receipt


def command(op):
    if os.getenv(WORKER) or d.HOME==(ROOT/"codex").resolve():
        raise L.PluginError("Nested API runs are disabled.")
    if op=="remote-prepare":
        import enrollment
        return enrollment.prepare()
    if op in ("remote-offer","remote-accept","remote-accept-test","remote-import"):
        return exchange(op)
    if op in ("remote-on","remote-off","remote-on-standard","remote-on-fast"):
        return mode(op!="remote-off",op.removeprefix("remote-on-") if op.startswith("remote-on-") else None)
    if op=="remote-check":
        return verify_api()
    if op=="remote-diagnose":
        return diagnose()
    if op=="remote-settings":
        url=chat_link(os.getenv("CODEX_THREAD_ID"))
        result={"answer":"On the controlling desktop, use @API in Codex in a local chat. Choose Change and paste the paired chat link."}
        if "?hostId=" in url:
            result["link"]=url
        else:
            result["answer"]+=" Use Copy chat link in Codex to include the device."
        return result
    if op=="remote-status":
        version=json.loads((d.ROOT/".codex-plugin/plugin.json").read_bytes())["version"]
        try:
            d.codex_executable()
            cli=True
        except L.PluginError:
            cli=False
        chat=bool(L.THREAD.fullmatch(os.getenv("CODEX_THREAD_ID","")))
        with L.db() as con:
            key=chat_key() if chat else None
            active=chat and L.get(con,"relay:"+key)==L.get(con,"revision_v4",0)
            speed="Fast" if active and L.get(con,"speed:"+key)=="fast" else "Standard"
            last=L.get(con,"last:"+key) if chat else None
        return {"answer":"Server API · "+("key configured" if configured() else "key required"),
                "chat":chat,"active":active,"speed":speed,"lastRun":json.loads(last) if last else None,
                "model":d.MODEL,"version":version,"cli":cli}
    if op in ("remote-new","remote-new-standard","remote-new-fast"):
        return new_chat(op.removeprefix("remote-new-") if op.startswith("remote-new-") else None)
    if op=="remote-reset":
        key=chat_key()
        with exclusive(key), L.db() as db:
            L.put(db,"remote:"+key,None)
            L.put(db,"last:"+key,None)
        return {"answer":"The next Run will start a fresh API session in this chat."}
    if op in ("remote-run","remote-edit","remote-next","remote-next-edit"):
        raw=sys.stdin.buffer.read(65537)
        if len(raw)>65536:
            raise L.PluginError("Task exceeds 64 KiB.")
        return run(raw.decode("utf-8-sig").strip(),edit=op.endswith("-edit"),follow=op.startswith("remote-next"))
    raise L.PluginError("Unsupported server command.")
