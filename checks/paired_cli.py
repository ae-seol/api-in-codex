"""Use the real Codex RPC, disposable profiles and a local response to test a paired tool turn."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import bridge
import desktop as d
import ledger as L
import native
import projects
import server_run as server
import tool_jobs as jobs


class Session(projects.ProjectClient):
    methods=projects.ProjectClient.methods+("thread/start","turn/start")


class OneTurn(server._LocalCheck):
    done=False

    def desktop_response(self,compact,body,begin,write):
        try:
            # The host helper must see the active user message from a fresh RPC process.
            with patch.dict(os.environ,{"CODEX_THREAD_ID":self.tid}):
                line=jobs.receive()
            data=jobs.parse(self.job,line)
            assert data["items"][0]["folder"]==Path.cwd().name
            assert not L.state()["ready"]
            self.done=True
        except Exception as exc:
            print("Receiver",type(exc).__name__,str(exc)[:160],flush=True)
        super().desktop_response(compact,body,begin,write)


def run(home):
    device="remote-control:demo"
    path=home/"demo project"
    path.mkdir()
    os.chdir(path)
    d.HOME=home/"receive"
    d.HOME.mkdir()
    L.HOME=home/"data"
    with OneTurn((d.LOOPBACK,0),d.Handler) as fixture:
        fixture.native_models=frozenset([d.MODEL])
        (d.HOME/"config.toml").write_text(f'model="{d.MODEL}"\nopenai_base_url="http://127.0.0.1:{fixture.server_port}/v1"\n',encoding="utf8")
        (d.HOME/"auth.json").write_bytes(L.encode(dict(OPENAI_API_KEY=fixture.state["ticket"])))
        listener=threading.Thread(target=fixture.serve_forever,daemon=True)
        listener.start()
        try:
            with Session(d.HOME) as app:
                record=app.call("thread/start",dict(cwd=str(path),threadSource="user"))["thread"]
                fixture.tid=tid=record["id"]
                fixture.job,_=jobs.new("inspect",dict(operations=[dict(op="info")]),tid,device,str(path))
                prompt=jobs.draft(fixture.job)
                turn=app.call("turn/start",dict(threadId=tid,input=[dict(type="text",text=prompt)]))["turn"]
                for line in app.process.stdout:
                    event=json.loads(line)
                    assert "id" not in event
                    if event.get("method")=="turn/completed":
                        assert event["params"]["turn"]["status"]=="completed"
                        break
                assert fixture.done
                print("Live user message verified. No receiver project key needed.",flush=True)
        finally:
            fixture.shutdown()
            listener.join()
    if not bridge.host.WINDOWS:
        return
    base=home/"controller"
    native.BASE=base/"official"
    native.PROFILE=native.BASE/"codex"
    native.UI=native.BASE/"desktop"
    bridge.ROOT=base/"linked"
    target=dict(device=device,path=str(path),label="demo",title="Demo QA",tid=tid)
    with patch.object(bridge,"destination",return_value=target),patch.object(bridge,"unique_title",return_value=True),\
         patch.object(L,"state",return_value={"ready":True}):
        ref=L.digest("project")
        directory=bridge.prepare(ref,tid)
        assert directory==bridge.prepare(ref,tid,False)
        os.chdir(directory)
        assert not bridge.binding()["automatic"]
        rows=projects.saved_projects(native.PROFILE)
        assert len(rows)==1 and rows[0]["name"].startswith("demo")
        print("Paired project import, refresh and binding passed",flush=True)
        (directory/"AGENTS.md").write_text("unrelated",encoding="utf8")
        try:
            bridge.binding()
            raise AssertionError("Modified linked folder accepted")
        except L.PluginError:
            pass


if __name__=="__main__":
    before=Path.cwd()
    with tempfile.TemporaryDirectory(prefix="linked-demo-",ignore_cleanup_errors=True) as tmp:
        try:
            run(Path(tmp).resolve())
        finally:
            os.chdir(before)
