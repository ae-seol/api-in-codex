"""Exercise Codex model/list, typed model changes and resumption without an API key."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import desktop as d
import ledger as L
import native
import projects

class Fixture(d.Server):
    def client(self,rid):
        return self

    def finish(self,rid,state):
        pass

    def desktop_response(self,compact,body,begin,write):
        assert not compact
        request=json.loads(body)
        self.last_request=request
        self.seen.append((request["model"],request.get("service_tier"),request["reasoning"]["effort"]))
        begin("text/event-stream")
        def event(name,**kwargs):
            write(b"event: "+name.encode()+b"\ndata: "+L.encode(dict(type=name,**kwargs))+b"\n\n")
        event("response.created",response={"id":"resp_local","object":"response"})
        event("response.output_item.done",item={"type":"message","id":"msg_local","role":"assistant",
              "phase":"final_answer","content":[{"type":"output_text","text":"PICKER_OK"}]})
        event("response.completed",response={"id":"resp_local","status":"completed","output":[]})


class Driver(projects.ProjectClient):
    methods=projects.ProjectClient.methods+("model/list","thread/start","thread/resume","turn/start")

    def answer(self,tid,model,effort,tier,*,prompt="Reply PICKER_OK",image=None):
        parts=[dict(type="text",text=prompt,text_elements=[])]
        if image:
            parts.insert(0,dict(type="localImage",path=str(image)))
        turn=self.call("turn/start",dict(threadId=tid,model=model,effort=effort,serviceTier=tier,
                        input=parts))["turn"]
        for line in self.process.stdout:
            event=json.loads(line)
            assert "id" not in event, "Unexpected RPC"
            p=event.get("params",{})
            if event.get("method")=="turn/completed" and p.get("threadId")==tid and p["turn"]["id"]==turn["id"]:
                assert p["turn"]["status"]=="completed"
                return
        raise RuntimeError("The test session ended unexpectedly.")


def main():
    with tempfile.TemporaryDirectory(prefix="aic-picker-",ignore_cleanup_errors=True) as tmp,\
            Fixture((d.LOOPBACK,0),d.Handler) as server:
        root=Path(tmp).resolve()
        profile=root/"codex"
        work=root/"work"
        profile.mkdir()
        work.mkdir()
        rows=native.model_catalog()
        default_effort=next(r["default_reasoning_level"] for r in rows if r["slug"]==d.MODEL)
        native.configure(profile,server,rows)
        path=profile/"config.toml"
        # A stale Fast default from an earlier installation must not override Standard.
        path.write_text(path.read_text("utf8").replace('service_tier = "default"','service_tier = "fast"'),"utf8")
        native.configure(profile,server,rows)
        server.seen=[]
        listener=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":0.05},daemon=True)
        listener.start()
        fast=d.MODEL+"-api-fast"
        single=d.MODEL+"-api-memoryless"
        params=dict(cwd=str(work),sandbox="read-only",approvalPolicy="never")
        try:
            # ProjectClient removes all inherited token variables. Bind the disposable
            # loopback fixture to a test-only environment variable.
            path.write_text(path.read_text("utf8").replace(d.TOKEN,"AIC_PICKER_DEMO"),"utf8")
            with patch.dict(os.environ,{"AIC_PICKER_DEMO":server.state["ticket"]}):
                with Driver(profile) as app:
                    catalog=app.call("model/list",dict(limit=100))["data"]
                    names={r["model"]:r["displayName"] for r in catalog if not r["hidden"]}
                    assert names[d.MODEL].endswith(" · Standard") and names[fast].endswith(" · Fast")
                    assert names[single].endswith(" · Memoryless")
                    assert set(server.routes)==set(names)
                    print("Picker entries",len(names),names[d.MODEL],names[fast],flush=True)
                    out=app.call("thread/start",dict(params,threadSource="user"))
                    tid=out["thread"]["id"]
                    app.answer(tid,d.MODEL,None,"priority")
                    app.answer(tid,fast,"max","default")
                    app.answer(tid,single,"medium","priority",prompt="Image only here",
                               image=Path(__file__).resolve().parents[1]/"docs/settings.png")
                    message,=server.last_request["input"]
                    image,text=message["content"]
                    assert message["role"]=="user" and image["type"]=="input_image"
                    assert image["image_url"].startswith("data:image/")
                    assert text==dict(type="input_text",text="Image only here")
                    assert server.last_receipt["mode"]=="memoryless"
                with Driver(profile) as app:
                    restored=app.call("thread/resume",dict(params,threadId=tid,excludeTurns=True))
                    assert restored["thread"]["id"]==tid
                    app.answer(tid,single,"low","default",prompt="Fresh start")
                    assert server.last_request==dict(model=d.MODEL,stream=True,store=False,
                        service_tier="default",reasoning={"effort":"low"},
                        input=[dict(role="user",content=[dict(type="input_text",text="Fresh start")])])
                    app.answer(tid,d.MODEL,"high","default")
                    assert len(server.last_request["input"])>1 and "mode" not in server.last_receipt
                assert server.seen==[(d.MODEL,"default",default_effort),(d.MODEL,"priority","max"),
                                     (d.MODEL,"default","medium"),(d.MODEL,"default","low"),
                                     (d.MODEL,"default","high")],server.seen
            print("PICKER_CLI_OK",server.seen)
        finally:
            server.shutdown()
            listener.join()


if __name__=="__main__":
    main()
