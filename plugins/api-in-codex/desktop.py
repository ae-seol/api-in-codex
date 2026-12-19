"""Private, window-scoped Codex app-server provider. Never changes the desktop config."""
from __future__ import annotations

import hmac
import http.server
import ssl
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import uuid

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import ledger as L
from openai_api import Client
import platform_support as host

MODEL = "gpt-6.3-astra"
HOME = Path(os.getenv("CODEX_HOME") or Path.home()/".codex").resolve()
if HOME == (Path.home()/".api-in-codex/official/codex").resolve():
    HOME = (Path.home()/".codex").resolve()
LOOPBACK = "127.0.0.1"
TOKEN = "API_IN_CODEX_WINDOW_TOKEN"


def codex_executable():
    if not host.WINDOWS:
        exe=shutil.which("codex",path=os.pathsep.join(p for p in os.get_exec_path()
                                                    if os.path.isabs(p)))
        if exe and not Path(exe).resolve().is_relative_to(ROOT):
            return Path(exe)
        raise L.PluginError("Install the Codex CLI on this host.")
    local=Path(os.environ["LOCALAPPDATA"])
    folders=[local/"Programs/OpenAI/Codex/bin",local/"OpenAI/Codex/bin"]
    folders.extend(Path(p.strip('"')) for p in os.get_exec_path() if p)
    for folder in folders:
        if (not folder.is_absolute() or not folder.drive.endswith(":") or
                folder.resolve() in (ROOT,Path.cwd().resolve())):
            continue
        path=folder/"codex.exe"
        if path.is_file():
            return path
    raise L.PluginError("Install the Windows Codex CLI.")


def models():
    result=subprocess.run([str(codex_executable()),"debug","models"],cwd=HOME,
                          stdin=subprocess.DEVNULL,capture_output=True,timeout=25,creationflags=host.NO_WINDOW)
    return json.loads(result.stdout)["models"]


def inference_params(params,compact,native_models=None):
    """Forward only the selected model and its actual picker settings."""
    if not isinstance(params,dict) or not isinstance(params.get("input"),list):
        raise L.PluginError("Invalid Codex request.")
    if (not native_models or not isinstance(params.get("model"),str)
            or params["model"] not in native_models):
        raise L.PluginError("Select a model from the API profile catalog.")
    if not compact:
        if not params.get("stream"):
            raise L.PluginError("Streaming required.")
        params["store"]=False
        if params.get("service_tier")=="fast":
            params["service_tier"]="priority"
    return params


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        state=self.server.state
        if (self.headers.get("Host")!=f"{LOOPBACK}:{state['port']}" or self.headers.get("Origin") is not None
                or self.headers.get("Cookie") is not None or self.headers.get("Transfer-Encoding")
                or not hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+state["ticket"])
                or self.path not in ("/v1/responses","/v1/responses/compact")):
            self.send_error(403)
            return
        self.connection.settimeout(30)
        rid="desktop/"+uuid.uuid4().hex
        started=reserved=False
        def begin(content_type):
            nonlocal started
            started=True
            self.send_response(200)
            self.send_header("Content-Type",content_type)
            self.send_header("Cache-Control","no-store")
            self.end_headers()
        def write(chunk):
            self.wfile.write(chunk)
            self.wfile.flush()
        try:
            if self.server.stopping.is_set():
                raise L.PluginError("Session changed.")
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=48*1024*1024 or self.headers.get("Content-Encoding","identity")!="identity":
                raise L.PluginError("Unsupported body size or encoding.")
            compact=self.path.endswith("/compact")
            params=inference_params(json.loads(self.rfile.read(size)), compact, self.server.native_models)
            client=self.server.client(rid)
            reserved=True
            with self.server.lock:
                if self.server.stopping.is_set():
                    raise L.PluginError("Session closed.")
                self.server.running.add(rid)
            client.desktop_response(compact,L.encode(params),begin,write)
            self.server.last_receipt=getattr(client,"receipt",None)
            self.server.finish(rid,"done")
            self.server.report(params,compact,True)
        except Exception as exc:
            if isinstance(exc,L.PluginError):
                self.server.last_error=str(exc)
            elif isinstance(exc,ssl.SSLError):
                self.server.last_error="OpenAI TLS verification or connection failed."
            elif isinstance(exc,TimeoutError):
                self.server.last_error="OpenAI connection timed out."
            elif isinstance(exc,OSError):
                self.server.last_error=("Response stream interrupted." if started else
                    "OpenAI network connection failed. Check the host's network permissions.")
            else:
                self.server.last_error="The API adapter could not process the response."
            if reserved:
                self.server.finish(rid,"error")
                self.server.report(params,compact,False)
            if not started:
                self.send_response(400)
                self.send_header("Content-Type","application/json")
                self.end_headers()
                message=str(exc) if isinstance(exc,L.PluginError) else "Desktop API connection failed."
                self.wfile.write(L.encode({"error":{"message":message}}))
        finally:
            with self.server.lock:
                self.server.running.discard(rid)



class Server(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,*args):
        super().__init__(*args)
        self.state={"port":self.server_port,"ticket":secrets.token_hex(32)}
        self.stopping=threading.Event()
        self.running=set()
        self.lock=threading.Lock()
        self.native_models=None
        self.last_receipt=self.last_error=None
        self.report=lambda params,compact,success:None

    def client(self,rid):
        return Client(L.begin(rid,L.state()["revision"]))

    def finish(self,rid,state):
        L.finish(rid,state)

    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(30)
        return sock,addr

    def handle_error(self,*args):
        # Never log request payloads, access tokens or local paths.
        pass


def window_env(profile,server=None):
    env={k:v for k,v in os.environ.items()
         if not k.upper().startswith(("CODEX_", "OPENAI_", "API_IN_CODEX", "CHATGPT_"))
         and not any(s in k.upper() for s in ("API_KEY","TOKEN","PASSWORD","SECRET"))}
    env.update(CODEX_HOME=str(profile), CODEX_DISABLE_AUTO_UPDATE="1")
    if server is not None:
        env[TOKEN]=server.state["ticket"]
    return env
