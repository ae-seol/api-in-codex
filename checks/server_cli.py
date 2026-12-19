"""Run the real CLI on a disposable host with a local Responses fixture. No project key."""
import json
import os
from pathlib import Path
import secrets
import re
import sys
import tempfile
import uuid
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import desktop as d
import ledger as L
import server_run as s

seen=[]
secret="sk-proj-"+secrets.token_urlsafe(32)


class Fixture:
    def __init__(self,key):
        assert key==secret

    def desktop_response(self,compact,body,begin,write):
        assert secret.encode() not in body and not compact
        data=json.loads(body)
        self.receipt={"http":200,"requestRef":"fixture-only","serviceTier":data["service_tier"]}
        challenge=re.search(r"Reply exactly (API_OK_[a-f0-9]+)",body.decode())
        prompts=[p["text"] for m in data["input"] if m.get("role")=="user"
                 for p in m["content"] if p.get("text","").startswith("Demo ")]
        assert data["model"]==d.MODEL
        assert data["store"] is False
        assert data["reasoning"]["effort"]=="max"
        begin("text/event-stream")
        def emit(event,**kwargs):
            write(("event: "+event+"\ndata: "+json.dumps(dict(type=event,**kwargs))+"\n\n").encode())
        emit("response.created",response={"id":"resp_test","object":"response"})
        if prompts in (["Demo 1"],["Demo 4"]):
            edit=prompts==["Demo 4"]
            call_id="call_edit" if edit else "call_read"
            outputs=[i["output"] for i in data["input"] if i.get("type")=="function_call_output"
                     and i.get("call_id")==call_id]
            if not outputs:
                if os.name=="nt":
                    cmd="Set-Content -LiteralPath marker.txt -Value OK" if edit else "Get-Content -LiteralPath proof.txt"
                else:
                    cmd="printf OK > marker.txt" if edit else "cat proof.txt"
                emit("response.output_item.done",item={"type":"function_call","name":"exec_command",
                     "call_id":call_id,"arguments":json.dumps({"cmd":cmd,"login":False,"max_output_tokens":120})})
                emit("response.completed",response={"id":"resp_test","status":"completed","output":[]})
                return
            assert "Process exited with code 0" in outputs[-1]
            if not edit:
                assert "SERVER_WORKSPACE_TEST" in outputs[-1]
        if not challenge:
            seen.append(prompts)
        emit("response.output_item.done",item={"type":"message","role":"assistant",
             "id":"msg_"+str(len(seen)),"phase":"final_answer",
             "content":[{"type":"output_text","text":challenge[1] if challenge else "Fixture "+str(len(seen))}]})
        emit("response.completed",response={"id":"resp_test","status":"completed","output":[]})


def test():
    Path("proof.txt").write_text("SERVER_WORKSPACE_TEST")
    starter=s.new_chat()
    assert L.THREAD.fullmatch(starter["thread"])
    assert starter["link"]=="codex://threads/"+starter["thread"]
    print("Blank native remote chat verified after restart",flush=True)
    assert s.command("remote-check")["verified"]
    assert s.command("remote-on")["active"]
    print("Isolated API verification and opt-in checked",flush=True)
    parent=os.environ["CODEX_THREAD_ID"]
    def submit(n,expected,edit=False):
        result=s.run("Demo "+str(n),edit)
        assert result["serviceTier"]==result["requestedTier"]==("priority" if n==2 else "default")
        assert result["answer"]=="Fixture "+str(n) and result["resumed"]==(len(expected)>1)
        assert result["requests"]==(2 if n in (1,4) else 1) and result["edit"]==edit
        assert seen[-1]==["Demo "+str(i) for i in expected]
        print("Verified server turn",n,"context",expected,flush=True)
    submit(1,[1])
    assert s.command("remote-on-fast")["speed"]=="Fast"
    assert s.command("remote-status")["speed"]=="Fast"
    submit(2,[1,2])
    assert s.command("remote-status")["lastRun"]["http"]==200
    assert not s.command("remote-off")["active"]
    assert s.command("remote-status")["speed"]=="Standard"
    try:
        s.run("Off",follow=True)
        raise AssertionError("Follow-up accepted after off")
    except L.PluginError:
        pass
    os.environ["CODEX_THREAD_ID"]=str(uuid.uuid4())
    submit(3,[3])
    os.environ["CODEX_THREAD_ID"]=parent
    s.command("remote-reset")
    submit(4,[4],edit=True)
    assert Path("marker.txt").read_text().strip()=="OK"
    assert not (s.ROOT/"codex/auth.json").exists()
    profile=s.ROOT/"codex"
    log_files=list((profile/"sessions").rglob("*.jsonl"))+list(profile.glob("*.sqlite*"))
    for f in log_files:
        if f.is_file() and f.stat().st_size<16*1024*1024:
            assert secret.encode() not in f.read_bytes(), "server key leaked to worker history"
    assert not list((profile/".tmp").glob("plugins-clone-*")), "unexpected worker marketplace checkout"
    print("Worker profile bytes",sum(p.stat().st_size for p in profile.rglob("*") if p.is_file()),flush=True)
    print("Remote CLI checks passed",flush=True)


if __name__=="__main__":
    here=Path.cwd()
    with tempfile.TemporaryDirectory(prefix="api-host-",ignore_cleanup_errors=True) as tmp:
        base=Path(tmp).resolve()
        d.HOME=base/"primary"
        d.HOME.mkdir()
        (d.HOME/"config.toml").write_text('model="gpt-6.3-astra"\nopenai_base_url="http://127.0.0.1:1/v1"\n',encoding="utf8")
        L.HOME=base/"data"
        s.ROOT=L.HOME/"remote"
        folder=base/"test project";folder.mkdir()
        os.chdir(folder)
        try:
            with patch.dict(os.environ,{s.SERVER_KEY:secret,"CODEX_THREAD_ID":str(uuid.uuid4())}),patch.object(d,"Client",Fixture):
                test()
        finally:
            os.chdir(here)
