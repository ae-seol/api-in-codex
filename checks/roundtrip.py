"""Codex CLI integration with temporary profiles and a local fixture server only."""
from pathlib import Path
import json,sys,os,uuid,threading,http.server,subprocess,hashlib
import tempfile
from unittest.mock import patch
temp=tempfile.TemporaryDirectory(prefix="api-handoff-",ignore_cleanup_errors=True)
base=Path(temp.name).resolve()
src=Path(__file__).resolve().parents[1]/"plugins/api-in-codex"
sys.path.insert(0,str(src))
import handoff as h, desktop as d,native as n,projects,ledger as L,return_watch
lab=base/("roundtrip-"+uuid.uuid4().hex[:9])
lab.mkdir()
project=lab/"project"
wd=project/"src";wd.mkdir(parents=True)
d.HOME=lab/"regular";d.HOME.mkdir()
n.BASE=lab/"official"; n.PROFILE=n.BASE/"codex";n.UI=n.BASE/"ui";n.prepare()
class Driver(http.server.BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_POST(self):
    params=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
    labels=[t["text"] for m in params["input"] if m.get("role")=="user" for t in m.get("content",[]) if t.get("type")=="input_text" and t["text"].startswith("Test ")]
    print("local fixture model input",labels,flush=True)
    self.send_response(200); self.send_header("Content-Type","text/event-stream");self.end_headers()
    def emit(event,**v):
        self.wfile.write(("event: "+event+"\ndata: "+json.dumps(dict(type=event,**v))+"\n\n").encode());self.wfile.flush()
    emit("response.created",response=dict(id="resp_1",object="response"))
    emit("response.output_item.done",item=dict(type="message",role="assistant",id="msg_"+str(len(labels)),phase="final_answer",content=[dict(type="output_text",text="Reply "+str(len(labels)))]))
    emit("response.completed",response=dict(id="resp_1",status="completed",output=[]))
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Driver)
threading.Thread(target=server.serve_forever,daemon=True).start()
(d.HOME/"config.toml").write_text(f'model="gpt-6-astra"\nmodel_provider="local_test"\n[model_providers.local_test]\nname="Detached fixture"\nbase_url="http://127.0.0.1:{server.server_port}/v1"\nwire_api="responses"\nrequest_max_retries=0\nstream_max_retries=0\n',encoding="utf8")
def run(home,prompt,sid=None):
    env={k:v for k,v in os.environ.items() if not k.startswith(("CODEX_","OPENAI_","API_IN_CODEX")) and "TOKEN" not in k and "SECRET" not in k and "API_KEY" not in k}
    env.update(CODEX_HOME=str(home),CODEX_SQLITE_HOME=str(home),LOCALAPPDATA=str(home),CODEX_DISABLE_AUTO_UPDATE="1")
    env["API_IN_CODEX_WINDOW_TOKEN"]="offline-fixture"
    args=[str(d.codex_executable()),"exec",*d.METADATA_FLAGS,"--skip-git-repo-check","-s","read-only","--json"]
    if sid:args+=["resume",sid]
    p=subprocess.run(args+["-"],cwd=wd,env=env,capture_output=True,input=prompt.encode(),timeout=48)
    if p.returncode: raise ValueError(p.stderr.decode("utf8","replace")[-300:],p.stdout.decode("utf8","replace")[-530:])
    tid=json.loads(p.stdout.splitlines()[0])["thread_id"]
    return tid
def count(home,tid):
    with h.Client(home) as a:return len(a.call("thread/turns/list",dict(threadId=tid,limit=50,itemsView="notLoaded"))["data"])
def sha(home,tid):
    file=next(home.rglob("rollout-*-"+tid+".jsonl"))
    return hashlib.sha256(file.read_bytes()).hexdigest()
def project_of(home,tid):
    with h.Client(home) as app:
        return app.call("thread/read",dict(threadId=tid,includeTurns=False))["thread"].get("projectId")
try:
 print("test",lab)
 original=d.HOME
 # Create the fixture project before treating it as the read-only source.
 with patch.object(d,"HOME",lab/"unused"),h.Client(original) as fixture:
    local_id=fixture.call("project/create",dict(idempotencyKey="fixture",name="Sample",roots=[dict(path=str(project))]))["project"]["id"]
 sid=run(d.HOME,"Test one")
 assert run(d.HOME,"Test two",sid)==sid
 old=sha(d.HOME,sid)
 print("original turns",count(d.HOME,sid))
 assert any(r["id"]==sid and r["match"]=="subfolder" for r in projects.chats(n.PROFILE,project))
 assert not (n.PROFILE/"config.toml").exists()
 api=h.transfer(project,"Codex",sid)
 assert n.MARKER in (n.PROFILE/"config.toml").read_text("utf-8")
 n.configure(n.PROFILE,server,n.model_catalog())
 print("First Continue created an isolated profile and model catalog")
 aid=api['id']
 print("API inherited",count(n.PROFILE,aid), "list",len(projects.chats(n.PROFILE,project)))
 with h.Client(n.PROFILE) as c:
    assert projects.norm(c.call("thread/read",dict(threadId=aid,includeTurns=False))["thread"]["cwd"])==projects.norm(wd)
    api_id=projects.project_id(c,project)
    assert api_id!=local_id and len(list(c.list()))==1
 assert project_of(n.PROFILE,aid)==api_id
 n.first_workspace(project)
 state=projects._local_metadata(n.PROFILE,("local-projects","project-order"))
 assert state["project-order"]==[api_id]
 assert Path(state["local-projects"][api_id]["rootPaths"][0]).samefile(project)
 assert any(t["id"]==aid for t in projects.chats(n.PROFILE,project))
 assert count(n.PROFILE,aid)==2
 assert h.transfer(project,"Codex",sid)["id"]==aid
 marker=h.folder(project,"API")/(aid+".json")
 n.atomic_write(marker,L.encode(dict(json.loads(marker.read_bytes()),auto=True)))
 assert h.transfer(project,"API",aid,automatic=True)=={"answer":"No pending changes."}
 assert run(n.PROFILE,"Test API third",aid)==aid
 print("after API",count(n.PROFILE,aid))
 assert sha(d.HOME,sid)==old
 assert run(d.HOME,"Test local alternative",sid)==sid
 old=sha(d.HOME,sid)
 if n.host.MAC:
    session=uuid.uuid4().hex
    n.report(dict(state="running",pid=os.getpid(),provider=n.PROVIDER,quitSession=session))
    h.watch(project,aid)
    assert return_watch.after_quit(session)==0
    assert not json.loads(marker.read_bytes())["auto"]
    copies=[m.stem for m in h.folder(project,"Codex").glob("*.json")]
    assert len(copies)==1
    bid=copies[0]
    assert h.transfer(project,"API",aid,automatic=True)=={"answer":"No pending changes."}
 else:
    bid=h.transfer(project,"API",aid,automatic=True)["id"]
 assert project_of(d.HOME,bid)==local_id
 if n.host.desktop_cli():
    with h.Client(d.HOME) as app:
       assert any(r["id"]==bid for r in app.list("thread/list",projectId=local_id,useStateDbOnly=True))
    print("Desktop project list includes the return before its next message")
 print("regular inherited",count(d.HOME,bid),"list",[(r["profile"],r["id"][-4:]) for r in projects.chats(n.PROFILE,project)])
 assert count(d.HOME,bid)==3
 assert run(d.HOME,"Test returned fourth",bid)==bid
 assert count(d.HOME,bid)==4 and count(n.PROFILE,aid)==3
 assert sha(d.HOME,sid)==old
 assert h.transfer(project,"API",aid)['id']==bid
 print("Test return logic with a named blank API chat",flush=True)
 blank=n.new_return_chat(wd)
 marker=h.folder(wd,"API")/(blank+".json")
 record=json.loads(marker.read_bytes())
 assert record["auto"] is False and record["parent"] is None
 assert count(n.PROFILE,blank)==0
 assert project_of(n.PROFILE,blank) not in (None,api_id,local_id)
 assert any(t["id"]==blank for t in projects.chats(n.PROFILE,wd))
 n.atomic_write(marker,L.encode(dict(record,auto=True)))
 assert h.transfer(wd,"API",blank,automatic=True)=={"answer":"No pending changes."}
 h.disarm(wd,blank)
 assert run(n.PROFILE,"Test first API-only turn",blank)==blank
 assert h.transfer(wd,"API",blank,automatic=True)=={"answer":"No pending changes."}
 n.atomic_write(marker,L.encode(dict(record,auto=True)))
 returned=h.transfer(wd,"API",blank,automatic=True)
 assert returned["profile"]=="Codex" and returned["id"]!=blank
 assert count(d.HOME,returned["id"])==1 and count(n.PROFILE,blank)==1
 assert h.transfer(wd,"API",blank,automatic=True)["id"]==returned["id"]
 with h.Client(d.HOME) as app:
    assert [p["id"] for p in app.list()]==[local_id]
 assert sha(d.HOME,sid)==old
 print("ROUNDTRIP OK",flush=True)
finally:
 server.shutdown()
 server.server_close()
