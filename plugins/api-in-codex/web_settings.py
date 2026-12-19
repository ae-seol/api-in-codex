"""On-demand loopback settings for local Codex projects."""
from __future__ import annotations

import hmac
import http.server
import json
import os
from pathlib import Path
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import desktop
import ledger as L
import platform_support as host

ASSETS={
    "/": ("web_settings.html","text/html; charset=utf-8"),
    "/settings.css": ("web_settings.css","text/css; charset=utf-8"),
    "/settings.js": ("web_settings.js","text/javascript; charset=utf-8"),
    "/logo.svg": ("assets/app.svg","image/svg+xml"),
}
ACTIONS={
    "read":set(), "save":{"revision","key"}, "forget":{"revision"},
    "projects":set(), "folder":{"project"}, "resolve-link":{"link"},
    "run":{"project","auto"}, "chats":{"project","unassigned","rescan"},
    "branch":{"project","profile","id","auto"}, "open":{"project","profile","id"},
}
CHAT_LINK=re.compile(r"codex://threads/"+L.THREAD.pattern)
CSP=("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
     "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
LIFETIME=900
LAUNCH_TIMEOUT=120


def public(value):
    """Filter accidental credential-like content, including untrusted project and chat titles."""
    if isinstance(value,dict):
        return {k:public(v) for k,v in value.items() if k!="key" or isinstance(v,bool)}
    if isinstance(value,list):
        return [public(v) for v in value]
    if isinstance(value,str) and (L.SECRET.search(value) or re.search(r"sk-proj-[\w-]{16,}",value)):
        return "[private]"
    return value


class SettingsServer(http.server.ThreadingHTTPServer):
    allow_reuse_address=False
    daemon_threads=True

    def __init__(self,preferences,*,project,view="local",thread=None):
        self.preferences=preferences
        self.context=public(dict(project=str(project),view=view,windows=host.WINDOWS,mac=host.MAC,expiresIn=LIFETIME,
                                 thread=thread if L.THREAD.fullmatch(thread or "") else None))
        self.nonce=secrets.token_urlsafe(32)
        self.session=None
        self.deadline=time.monotonic()+LAUNCH_TIMEOUT
        self.guard=threading.Lock()
        self.busy=threading.Lock()
        self.end=threading.Event()
        self.calls=queue.Queue()
        super().__init__(("127.0.0.1",0),Handler)
        self.address="127.0.0.1:"+str(self.server_port)
        self.origin="http://"+self.address

    def handle_error(self,request,client_address):
        # No tracebacks, URLs or request data in console output.
        pass

    def get_request(self):
        sock,address=super().get_request()
        sock.settimeout(6)
        return sock,address

    def authorize(self,token,exchange,background=False):
        with self.guard:
            expected=self.nonce if exchange else self.session
            if (self.end.is_set() or time.monotonic()>=self.deadline or not expected or
                    not TOKEN.fullmatch(token) or not hmac.compare_digest(token,expected)):
                return None
            if exchange:
                self.nonce=None
                self.session=secrets.token_urlsafe(32)
            if exchange or not background:
                self.deadline=time.monotonic()+LIFETIME
            return self.session

    def serve(self):
        # Serialize settings changes and launches on the main thread.
        listener=threading.Thread(target=self.serve_forever,kwargs={"poll_interval":.1},daemon=True)
        listener.start()
        try:
            while not self.end.is_set() and time.monotonic()<self.deadline:
                try:
                    data,reply=self.calls.get(timeout=.25)
                except queue.Empty:
                    continue
                try:
                    reply.put(public(self.preferences(data)))
                except L.PluginError as exc:
                    reply.put({"error":public(str(exc))})
                except Exception:
                    reply.put({"error":"Could not complete this local action."})
                finally:
                    data.clear()
                    del data,reply
        finally:
            self.end.set()
            self.session=self.nonce=None
            self.shutdown()
            listener.join()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def respond(self,status,data,content_type="application/json"):
        raw=data if isinstance(data,bytes) else L.encode(data)
        self.send_response_only(status)
        self.send_header("Content-Type",content_type)
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy",CSP)
        self.send_header("X-Frame-Options","DENY")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Cross-Origin-Opener-Policy","same-origin")
        self.send_header("Connection","close")
        self.end_headers()
        self.close_connection=True
        if self.command!="HEAD":
            self.wfile.write(raw)

    def send_error(self,code,*args,**kwargs):
        self.respond(code,{"error":"Request rejected."})

    def local(self):
        return (self.client_address[0]=="127.0.0.1" and self.headers.get_all("Host")==[self.server.address]
                and not self.headers.get_all("Transfer-Encoding"))

    def do_GET(self):
        if not self.local() or self.path not in ASSETS:
            return self.send_error(404)
        file,kind=ASSETS[self.path]
        self.respond(200,(ROOT/file).read_bytes(),kind)

    def do_POST(self):
        if (not self.local() or self.path not in ("/exchange","/action","/close") or
                self.headers.get_all("Origin")!=[self.server.origin] or
                self.headers.get_all("Sec-Fetch-Site") not in (None,["same-origin"]) or
                self.headers.get_all("Content-Type")!=["application/json"]):
            return self.send_error(403)
        sizes=self.headers.get_all("Content-Length",[])
        if len(sizes)!=1 or not re.fullmatch("[0-9]{1,5}",sizes[0]) or not 0<int(sizes[0])<=16384:
            return self.send_error(413)
        tokens=self.headers.get_all("X-Settings-Token",[])
        if len(tokens)!=1:
            return self.send_error(403)
        try:
            body=self.rfile.read(int(sizes[0]))
            if len(body)!=int(sizes[0]):
                raise ValueError
            data=json.loads(body.decode("utf-8"))
            del body
            if not isinstance(data,dict):
                raise ValueError
        except (ValueError,RecursionError):
            return self.send_error(400)
        session=self.server.authorize(tokens[0],self.path=="/exchange",
                                      self.headers.get("X-Background")=="1")
        if not session:
            return self.send_error(403)
        if self.path=="/exchange":
            return self.respond(200,dict(session=session,**self.server.context))
        if self.path=="/close":
            self.server.end.set()
            return self.respond(200,{})
        action=data.get("action")
        if (not isinstance(action,str) or action not in ACTIONS or
                data.keys()-{"action"}-ACTIONS[action] or
                any(not isinstance(data[k],bool) for k in ("auto","unassigned","rescan") if k in data)):
            return self.send_error(400)
        if action=="resolve-link" and (not isinstance(data.get("link"),str) or
                                       not CHAT_LINK.fullmatch(data["link"])):
            return self.send_error(400)
        if not self.server.busy.acquire(blocking=False):
            return self.respond(409,{"error":"Another operation is running."})
        try:
            reply=queue.Queue()
            self.server.calls.put((data,reply))
            self.respond(200,reply.get(timeout=240))
        except queue.Empty:
            self.respond(504,{"error":"Check the desktop before trying again."})
        finally:
            self.server.busy.release()


def launch(chats=False,projects=False):
    """Start the settings process without passing a browser token to a shell or caller."""
    view="projects" if projects else "chats" if chats else "local"
    env=desktop.window_env(desktop.HOME)
    tid=os.environ.get("CODEX_THREAD_ID","")
    if L.THREAD.fullmatch(tid):
        env["CODEX_THREAD_ID"]=tid
    child=subprocess.Popen([sys.executable,"-I","-B","-X","utf8",str(ROOT/"web_settings.py"),view],
                           cwd=Path.cwd(),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL,creationflags=host.NO_WINDOW)
    try:
        child.wait(timeout=.8)
    except subprocess.TimeoutExpired:
        return {"answer":"API · settings opened in your browser"}
    raise L.PluginError("Could not open settings. Check your default browser.")


def main(view="local"):
    import api_in_codex
    os.environ.pop("BROWSER",None)
    with SettingsServer(api_in_codex.preferences,project=Path.cwd(),view=view,
                        thread=os.environ.get("CODEX_THREAD_ID")) as server:
        # Fragments never reach the HTTP server and are removed on first load.
        if not webbrowser.open(server.origin+"/#"+server.nonce,new=1):
            return 1
        server.serve()
    return 0


if __name__=="__main__":
    sys.exit(main(sys.argv[1] if sys.argv[1:] in (["local"],["chats"],["projects"]) else "local"))
