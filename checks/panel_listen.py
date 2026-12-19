"""One-shot, loopback-only observation. No data or commands are ever provided to the caller."""
import http.server
import json
import re
import secrets
import time


class Check(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def respond(self,code,origin=""):
        self.send_response_only(code)
        if origin:
            self.send_header("Access-Control-Allow-Origin",origin)
            self.send_header("Access-Control-Allow-Headers","Content-Type, X-Panel-Probe")
            self.send_header("Access-Control-Allow-Methods","POST")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length","0")
        self.end_headers()

    def do_OPTIONS(self):
        return self.observe(False)

    def do_POST(self):
        return self.observe(True)

    def observe(self,post):
        origin=self.headers.get("Origin","")
        if (self.client_address[0]!="127.0.0.1" or self.headers.get_all("Host")!=[f"127.0.0.1:{self.server.server_port}"]
                or self.path!="/probe" or self.headers.get("Cookie") or self.headers.get("Authorization")
                or self.headers.get("Transfer-Encoding") or self.headers.get_all("Origin")!=[origin]):
            return self.respond(403)
        if not re.fullmatch(r"https://[A-Za-z0-9.-]{1,225}",origin):
            print("Panel has no verifiable HTTPS origin. Declined.",flush=True)
            return self.respond(403)
        if not post:
            if self.headers.get("Access-Control-Request-Method")!="POST":
                return self.respond(403)
            print("Panel preflight observed",flush=True)
            return self.respond(204,origin)
        if (self.headers.get_all("X-Panel-Probe")!=["1"] or self.headers.get_all("Content-Type")!=["application/json"]
                or not re.fullmatch(r"[1-9][0-9]{0,2}",self.headers.get("Content-Length",""))):
            return self.respond(403)
        try:
            data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if (set(data)=={"tag","folder","thread"} and data["tag"]==self.server.tag
                    and data["folder"] in ("matched","other") and data["thread"] in ("matched","other","unknown")):
                self.server.observation=(data["folder"],data["thread"])
                return self.respond(204,origin)
        except (TypeError,ValueError):
            pass
        return self.respond(400)


def listen():
    with http.server.HTTPServer(("127.0.0.1",0),Check) as listener:
        listener.timeout=.5
        listener.tag=secrets.token_hex(6)
        listener.observation=None
        print("trial",listener.server_port,listener.tag,flush=True)
        end=time.monotonic()+900
        while not listener.observation and time.monotonic()<end:
            listener.handle_request()
        print("Untrusted observation (folder, thread)",listener.observation,flush=True)


if __name__=="__main__":
    listen()
