"""Real local Codex RPC and one simulated setup turn. No signed-in profile or project API."""
import contextlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import threading
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import desktop as d
import device_keys as k
import enrollment as e
import ledger as L
import projects
import remote
import server_run as s


class Once(s._LocalCheck):
    count=0
    def desktop_response(self,compact,body,begin,write):
        request=json.loads(body)
        assert e.NOTICE in [p.get("text") for m in request["input"] if m.get("role")=="user"
                            for p in m.get("content",[])]
        assert b"AIC1D_" not in body and b"sk-proj-" not in body
        self.count+=1
        super().desktop_response(compact,body,begin,write)


def run(base):
    device="remote-control:env_fixture"
    secret="sk-proj-"+secrets.token_urlsafe(32)
    sender,recipient=base/"sending",base/"receiving"
    def switch(name):
        d.HOME=name/"primary"
        d.HOME.mkdir(parents=True,exist_ok=True)
        L.HOME=name/"data"
        s.ROOT=L.HOME/"remote"
    switch(recipient)
    with Once((d.LOOPBACK,0),d.Handler) as gate:
        gate.native_models=frozenset([d.MODEL])
        (d.HOME/"config.toml").write_text(f'model="{d.MODEL}"\nopenai_base_url="http://127.0.0.1:{gate.server_port}/v1"\n',encoding="utf8")
        (d.HOME/"auth.json").write_bytes(L.encode(dict(OPENAI_API_KEY=gate.state["ticket"])))
        # The test profile has only a fake loopback token. Simulate the login type,
        # leaving all real chat creation, persistence and indexing calls in place.
        call=e.SetupClient.call
        def local(self,method,*args,**kwargs):
            if method=="account/read":
                return {"account":{"type":"chatgpt"}}
            return call(self,method,*args,**kwargs)
        listener=threading.Thread(target=gate.serve_forever,daemon=True)
        listener.start()
        try:
            with patch.object(e.SetupClient,"call",local):
                issued=e.prepare()
            assert gate.count==1
            print("One local setup turn and persistent title verified",flush=True)
        finally:
            gate.shutdown()
            listener.join()
    tid=issued["link"].split("/")[-1]
    with projects.ProjectClient(d.HOME) as check:
        rows=list(check.list("thread/list",useStateDbOnly=True))
        row=next(r for r in rows if r["id"]==tid)
        assert row["name"].startswith(e.TITLE) and len(row["name"])<=80
    # Emulate sync of just the public thread metadata to the controller.
    switch(sender)
    L.preferences(dict(action="save",key=secret,revision=0))
    assert e.prepare()["configured"]
    catalog=d.HOME/"sqlite/codex.db"
    catalog.parent.mkdir()
    with contextlib.closing(sqlite3.connect(catalog)) as con,con:
        con.execute("create table local_thread_catalog_hosts(host_id,host_kind)")
        con.execute("create table local_thread_catalog(host_id,thread_id,cwd,display_title,source_updated_at,project_id,missing_candidate,source_kind,thread_source)")
        con.execute("insert into local_thread_catalog_hosts values (?,'remote-control')",(device,))
        con.execute("insert into local_thread_catalog values (?,?,?,?,?,NULL,0,?,?)",
                    (device,tid,row["cwd"],row["name"],row["updatedAt"],row["source"],row.get("threadSource")))
    invite,=e.pending(device)
    assert invite["fingerprint"]==issued["fingerprint"] and not e.pending("remote-control:other")
    with patch.object(k,"confirm",return_value=True) as consent:
        url=remote.registration_link(device,invite["ref"])
        consent.assert_called_once()
    assert secret not in url
    prompt=parse_qs(urlsplit(url).query)["prompt"][0]
    package=prompt.split("remote-import ")[1].split()[0]
    assert package.startswith("AIC1D_") and "current:"+package[:22] in prompt
    switch(recipient)
    with patch.dict(os.environ,{"CODEX_THREAD_ID":tid}):
        assert e.receive(package)["fingerprint"]==invite["fingerprint"]
        assert L.begin("local test",L.state()["revision"])==secret
        L.finish("local test","completed")
        assert e.prepare()["configured"]
        with projects.ProjectClient(d.HOME) as check:
            assert check.call("thread/read",dict(threadId=tid,includeTurns=False))["thread"]["name"]=="API · Device ready"
    print("One encrypted draft, synthetic transfer, title cleanup and existing key guard passed",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp,patch.dict(os.environ,{s.SERVER_KEY:""}):
        run(Path(tmp).resolve())
