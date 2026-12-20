"""Loopback settings security and lifecycle. Uses only an in-memory test backend."""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import web_settings as web


class Settings(unittest.TestCase):
    def setUp(self):
        self.received=[]
        self.secret="sk-proj-"+secrets.token_hex(13)
        self.server=web.SettingsServer(self.fixture,project="/demo",view="projects")
        self.thread=threading.Thread(target=self.server.serve,daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.end.set()
        self.thread.join(2)
        self.server.server_close()
        self.assertFalse(self.thread.is_alive())

    def fixture(self,data):
        self.received.append(data.copy())
        if data["action"]=="projects":
            return {"projects":[{"name":self.secret}],"key":self.secret}
        if data["action"]=="save":
            self.assertEqual(data["key"],self.secret)
            return {"key":True,"revision":2,"ready":True}
        if data["action"]=="run" and "project" not in data:
            raise RuntimeError("Do not disclose "+self.secret)
        return {"ready":False,"revision":1}

    def request(self,path="/action",*,method="POST",token=None,headers=None,data=None,duplicate=None,
                headers_only=False):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
        try:
            body=b"" if method=="GET" else web.L.encode(data if data is not None else {})
            opts={"Host":self.server.address,"Content-Type":"application/json","Sec-Fetch-Site":"same-origin",
                  "Content-Length":str(len(body)),"Origin":self.server.origin}
            if token is not None:
                opts["X-Settings-Token"]=token
            opts.update(headers or {})
            conn.putrequest(method,path,skip_host=True)
            for k,v in opts.items():
                if v is not None:
                    conn.putheader(k,v)
            if duplicate:
                conn.putheader(duplicate,opts[duplicate])
            # On Windows, sending a body after a header-level refusal can reset the TCP connection.
            conn.endheaders(None if headers_only else body)
            result=conn.getresponse()
            return result.status,result.read(),result.headers
        finally:
            conn.close()

    def exchange(self):
        token=self.server.nonce
        code,body,headers=self.request("/exchange",token=token)
        self.assertEqual(code,200)
        self.assertNotIn("Set-Cookie",headers)
        reply=json.loads(body)
        self.assertEqual(reply["view"],"projects")
        self.assertEqual(reply["project"],"/demo")
        self.assertEqual(reply["expiresIn"],web.LIFETIME)
        self.assertNotEqual(reply["session"],token)
        return reply["session"]

    def test_no_browser_subprocess_token_or_provider_secrets(self):
        tid="00000000-1111-2222-3333-444444444444"
        fake={"OPENAI_API_KEY":self.secret,"CODEX_THREAD_ID":tid,"OTHER_TOKEN":self.secret}
        with patch.dict(os.environ,fake,clear=True), patch.object(web.subprocess,"Popen") as start:
            start.return_value.wait.side_effect=web.subprocess.TimeoutExpired("settings",.8)
            web.launch(chats=True)
            params=start.call_args
            self.assertEqual(params.args[0][-1],"chats")
            self.assertEqual(params.kwargs["env"]["CODEX_THREAD_ID"],tid)
            self.assertFalse(any("API_KEY" in k.upper() or "TOKEN" in k.upper() for k in params.kwargs["env"]))
            self.assertFalse(any("#" in arg for arg in params.args[0]))

    def test_static_assets_and_headers(self):
        self.assertEqual(self.server.server_address[0],"127.0.0.1")
        for path in web.ASSETS:
            status,raw,headers=self.request(path,method="GET")
            self.assertEqual(status,200)
            self.assertNotIn(self.server.nonce.encode(),raw)
            self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
            self.assertNotIn("unsafe-inline",headers["Content-Security-Policy"])
            self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertEqual(headers["Referrer-Policy"],"no-referrer")
            self.assertNotIn("Access-Control-Allow-Origin",headers)
        for path in ("/../ledger.py","/settings.js?key=test","/action","/exchange","/settings.py"):
            self.assertEqual(self.request(path,method="GET")[0],404)
        self.assertEqual(self.request("/",method="GET",headers={"Host":"domain.example"})[0],404)
        self.assertFalse(self.received)

    def test_one_use_fragment_and_session(self):
        first=self.server.nonce
        self.assertEqual(self.request("/exchange",token="x"*43)[0],403)
        self.assertEqual(self.request(token=first,data={"action":"read"})[0],403)
        session=self.exchange()
        self.assertIsNone(self.server.nonce)
        self.assertEqual(self.request("/exchange",token=first)[0],403)
        self.assertEqual(self.request(token=first,data={"action":"read"})[0],403)
        self.assertEqual(self.request(token=session,data={"action":"read"})[0],200)
        self.assertEqual(self.received,[{"action":"read"}])

    def test_origin_host_token_and_body_checks(self):
        session=self.exchange()
        for opts in ({"Host":"localhost"},{"Origin":"null"},{"Origin":None},{"Host":None},
                     {"Origin":"https://example.test"},{"Content-Type":"text/plain"},
                     {"Sec-Fetch-Site":"cross-site"},{"Transfer-Encoding":"chunked"}):
            self.assertEqual(self.request(token=session,headers=opts,headers_only=True)[0],403)
        for duplicate in ("X-Settings-Token","Host","Content-Length","Origin","Content-Type","Sec-Fetch-Site"):
            self.assertEqual(self.request(token=session,duplicate=duplicate,headers_only=True)[0],
                             413 if duplicate=="Content-Length" else 403)
        self.assertEqual(self.request(token=None,headers_only=True)[0],403)
        for request in ([],{"action":"return"},{"action":"typo"},{"action":"run","auto":"yes"},
                        {"action":"chats","unassigned":True},{"action":"open","key":self.secret}):
            self.assertEqual(self.request(token=session,data=request)[0],400)
        self.assertEqual(self.request(token=session,headers={"Content-Length":"20000"},
                                      headers_only=True)[0],413)
        self.assertFalse(self.received)

    def test_local_routes_and_return_setting(self):
        session=self.exchange()
        self.assertEqual(set(web.ACTIONS),{"read","save","forget","projects","folder","resolve-link",
                                          "run","chats","branch","open"})
        for i in (True,False):
            for request in ({"action":"run","project":"/demo","auto":i},
                            {"action":"branch","project":"/demo","auto":i,"profile":"Codex","id":"chat"},
                            {"action":"chats","project":"/demo","rescan":i}):
                status,body,_=self.request(token=session,data=request)
                self.assertEqual(status,200)
                self.assertNotIn("error",json.loads(body))
                self.assertEqual(self.received[-1],request)
        for extra in ("hostId","ref","intent","invitation"):
            self.assertEqual(self.request(token=session,data={"action":"run",extra:"a"})[0],400)
        self.assertEqual(len(self.received),6)

    def test_plain_local_link_required(self):
        session=self.exchange()
        link="codex://threads/00000000-1111-2222-3333-444444444444"
        for invalid in (None,"codex://threads/",link+"?hostId=other",link+"?prompt=a",link+"#extra"):
            data={"action":"resolve-link","link":invalid}
            self.assertEqual(self.request(token=session,data=data)[0],400)
        expected={"action":"resolve-link","link":link}
        self.assertEqual(self.request(token=session,data=expected)[0],200)
        self.assertEqual(self.received,[expected])

    def test_secrets_not_returned(self):
        session=self.exchange()
        for action in ("save","projects","run"):
            data={"action":action}
            if action=="save":
                data["key"]=self.secret
            status,raw,_=self.request(token=session,data=data)
            self.assertEqual(status,200)
            self.assertNotIn(self.secret.encode(),raw)
            if action=="run":
                self.assertIn("error",json.loads(raw))

    def test_background_checks_cannot_keep_server_alive(self):
        session=self.exchange()
        deadline=self.server.deadline
        self.request(token=session,headers={"X-Background":"1"},data={"action":"read"})
        self.assertEqual(deadline,self.server.deadline)
        with self.server.guard:
            self.server.deadline=time.monotonic()-.1
        self.assertIsNone(self.server.authorize(session,False))
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())

    def test_close_ends_session(self):
        session=self.exchange()
        self.assertEqual(self.request("/close",token=session)[0],200)
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())
        self.assertIsNone(self.server.session)


if __name__=="__main__":
    unittest.main()
