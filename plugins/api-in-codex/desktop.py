"""Private, window-scoped Codex app-server provider. Never changes the desktop config."""
from __future__ import annotations

import hmac
import http.server
import ssl
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
from typing import NamedTuple
import uuid

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import ledger as L
from openai_api import Client, EFFORTS, TIERS
import platform_support as host

MODEL = "gpt-6.3-astra"
HOME = Path(os.getenv("CODEX_HOME") or Path.home()/".codex").resolve()
if HOME == (Path.home()/".api-in-codex/official/codex").resolve():
    HOME = (Path.home()/".codex").resolve()
LOOPBACK = "127.0.0.1"
TOKEN = "API_IN_CODEX_WINDOW_TOKEN"
# Suppress startup work in short-lived metadata processes only. Older releases
# have a separate prefetch flag, which newer versions treat as a retired config.
METADATA_FLAGS = ("--disable","plugins","-c","features.plugin_discovery_prefetch=false")


def codex_executable():
    path=host.codex_path(ROOT)
    if path:
        return path
    raise L.PluginError("Install the Codex CLI on this host.")


def models(cli=None):
    result=subprocess.run([str(cli or codex_executable()),"debug","models",*METADATA_FLAGS],cwd=HOME,
                          env=window_env(HOME),stdin=subprocess.DEVNULL,capture_output=True,
                          timeout=25,creationflags=host.NO_WINDOW)
    return json.loads(result.stdout)["models"]


class PickerRoute(NamedTuple):
    model: str
    tier: str | None
    memoryless: bool = False


def current_message(items):
    """Only accept a final user message. Never fall back to an earlier turn."""
    last=items[-1] if items else None
    if (not isinstance(last,dict) or last.get("role")!="user"
            or last.get("type","message")!="message"):
        raise L.PluginError("Memoryless requires a new user message.")
    parts=last.get("content")
    if isinstance(parts,str):
        parts=[{"type":"input_text","text":parts}]
    if not isinstance(parts,list) or not all(isinstance(p,dict) for p in parts):
        raise L.PluginError("Invalid Memoryless message.")
    content=[]
    for i,part in enumerate(parts):
        kind=part.get("type")
        if kind=="input_text" and isinstance(part.get("text"),str):
            text=part["text"]
            # Codex wraps a local image in text tags containing its absolute path.
            if (text.startswith("<image name=") and text.endswith(">") and i+1<len(parts)
                    and parts[i+1].get("type")=="input_image"):
                continue
            if text=="</image>" and i and parts[i-1].get("type")=="input_image":
                continue
            if text.startswith(("<environment_context>","<external_browser_tabs>",
                                "# AGENTS.md instructions for ")):
                continue
            if text.strip():
                content.append({"type":kind,"text":text})
        elif kind in ("input_image","input_file"):
            # Forward actual attachments only. Never open a path mentioned in chat.
            fields=("file_id","image_url") if kind=="input_image" else ("file_id","file_data","file_url")
            sources=[k for k in fields if isinstance(part.get(k),str) and part[k]]
            if len(sources)!=1:
                raise L.PluginError("Attach an image or file supported by the API.")
            key=sources[0]
            attachment={"type":kind,key:part[key]}
            if kind=="input_image" and part.get("detail") in ("auto","low","high","original"):
                attachment["detail"]=part["detail"]
            if key=="file_data" and isinstance(part.get("filename"),str):
                attachment["filename"]=part["filename"].replace("\\","/").split("/")[-1]
            content.append(attachment)
        else:
            raise L.PluginError("Memoryless supports text, images and API file attachments.")
    if not content:
        raise L.PluginError("Enter a message or attach a file for Memoryless.")
    return {"role":"user","content":content}


def inference_params(params,compact,native_models=None,routes=None):
    """Resolve only picker entries issued by this server. Never infer a route from a suffix."""
    if not isinstance(params,dict) or not isinstance(params.get("input"),list):
        raise L.PluginError("Invalid Codex request.")
    selected=params.get("model")
    if not isinstance(selected,str):
        raise L.PluginError("Select a model from the API profile catalog.")
    model,tier,memoryless=(routes or {}).get(selected,PickerRoute(selected,None))
    if not native_models or model not in native_models:
        raise L.PluginError("Select a model from the API profile catalog.")
    if not compact and params.get("stream") is not True:
        raise L.PluginError("Streaming required.")
    if memoryless:
        if compact:
            raise L.PluginError("Memoryless cannot compact history. Start a new chat.")
        # Build a fresh request. History, instructions, tools, cache keys and
        # response/conversation references can arrive in several different fields.
        request=dict(model=model,service_tier=tier,store=False,stream=True,
                     input=[current_message(params["input"])])
        reasoning=params.get("reasoning")
        if isinstance(reasoning,dict) and reasoning.get("effort") in EFFORTS:
            request["reasoning"]={"effort":reasoning["effort"]}
        return request
    params["model"]=model
    if tier is not None:
        if compact:
            params.pop("service_tier",None)
        else:
            params["service_tier"]=tier
    if not compact:
        params["store"]=False
        if params.get("service_tier")=="fast":
            params["service_tier"]="priority"
    return params


def response_info(params,receipt):
    """Keep requested and served tiers distinct, including when metadata is absent."""
    info={"model":params["model"]}
    tier=params.get("service_tier")
    reasoning=params.get("reasoning")
    if tier in TIERS:
        info["requestedTier"]=tier
    if isinstance(reasoning,dict) and reasoning.get("effort") in EFFORTS:
        info["requestedEffort"]=reasoning["effort"]
    if receipt:
        info.update(receipt)
    return info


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
            body=json.loads(self.rfile.read(size))
            selected=body.get("model") if isinstance(body,dict) else None
            params=inference_params(body,compact,self.server.native_models,self.server.routes)
            client=self.server.client(rid)
            reserved=True
            with self.server.lock:
                if self.server.stopping.is_set():
                    raise L.PluginError("Session closed.")
                self.server.running.add(rid)
            client.desktop_response(compact,L.encode(params),begin,write)
            receipt=getattr(client,"receipt",None)
            if not compact:
                receipt=response_info(params,receipt)
                route=self.server.routes.get(selected)
                if route and route.memoryless:
                    receipt["mode"]="memoryless"
            self.server.last_receipt=receipt
            self.server.finish(rid,"done")
            self.server.report(params,compact,True,receipt)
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
                self.server.report(params,compact,False,None)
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
        self.routes={}
        self.last_receipt=self.last_error=None
        self.report=lambda params,compact,success,receipt:None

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
