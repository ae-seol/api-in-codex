"""Linked project protocol. No real account, GUI, network or paired device."""
from pathlib import Path
from unittest.mock import patch
import json
import os
import stat
import sys
import tempfile
import time
import unittest
import uuid
from urllib.parse import parse_qs,urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import bridge as b
import ledger as L
import paired_tools as mcp
import projects
import remote
import tool_jobs as j


class Tools(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.before=Path.cwd()
        self.addCleanup(os.chdir,self.before)
        self.workspace=self.root/"demo"
        self.workspace.mkdir()
        os.chdir(self.workspace)
        for obj,name,value in ((L,"HOME",self.root/"data"),(b,"ROOT",self.root/"linked")):
            p=patch.object(obj,name,value)
            p.start()
            self.addCleanup(p.stop)
        self.ref=L.digest("sample")
        self.tid=str(uuid.uuid4())
        self.device="remote-control:env_e_demo"
        self.folder=str(self.workspace)
        self.link=dict(ref=self.ref,tid=self.tid,automatic=True)
        self.target=dict(title="Demo",label="demo",tid=self.tid,device=self.device,path=self.folder)
        self.info={"operations":[{"op":"info"}]}
        self.job,_=self.make("inspect",self.info)

    def make(self,name,args):
        return j.new(name,args,self.tid,self.device,self.folder)

    def test_strict_prompt(self):
        text=j.draft(self.job)
        self.assertEqual(self.job,j.check_prompt(text,self.tid,self.folder,self.device))
        for change,tid,path,device in (
                (text+" more",self.tid,self.folder,None),(text,"other",self.folder,None),
                (text,self.tid,self.folder+"1",None),(text,self.tid,self.folder,"remote-control:other"),
                (text.replace("remote-tool","something else"),self.tid,self.folder,None),
                (j.draft(dict(self.job,at=int(time.time())-j.TTL-5)),self.tid,self.folder,None)):
            with self.assertRaises(L.PluginError):
                j.check_prompt(change,tid,path,device)

    def test_reply_binding(self):
        data={"items":[{"lines":["line one","line two"]}]}
        text=j.reply(self.job,data)
        self.assertEqual(j.parse(self.job,text),data)
        for alt in (text.replace("one","two"),text[:64],text+"\n"+text,j.reply(dict(self.job,id="0"*20),data)):
            with self.assertRaises(L.PluginError):
                j.parse(self.job,alt)

    def test_request_limits(self):
        for op in ({"op":"info","path":"."},{"op":"run"},{"op":"list"},{"op":"read","path":"."},
                   {"op":"list","path":".","count":False},{"op":"read","path":"file","count":99}):
            with self.assertRaises(L.PluginError):
                self.make("inspect",{"operations":[op]})
        with self.assertRaises(L.PluginError):
            self.make("inspect",{"operations":[{"op":"info"}]*7})
        for argv in ([],["a\nb"],["x","Bearer "+"a"*60],["x","--password=private"],[1],"shell"):
            with self.assertRaises(L.PluginError):
                self.make("exec",{"argv":argv})

    def test_paths(self):
        for path in ("../secret","/etc/passwd","a/../b","z:stream","a\\b",".env","id_rsa","a/.ssh/config",
                     "file.pem","credentials.json","CON","x/lpt1.dat","test ","f/.git/token","a/.","folder//item"):
            with self.assertRaises(L.PluginError,msg=path):
                j.relative(path)
        self.assertEqual(j.relative("src/foo.py"),["src","foo.py"])

    def test_files(self):
        Path(".env").write_text("example")
        Path("a.txt").write_bytes("line 1\nline 2\n한글\n".encode())
        job,_=self.make("inspect",{"operations":[{"op":"list","path":"."},
                           {"op":"read","path":"a.txt","start":2,"count":2}]})
        result=j.parse(job,j.run_once(job))
        self.assertEqual(result["items"],[{"entries":["a.txt"],"total":1},{"lines":["line 2","한글"],"total":3}])

    def test_skip_links(self):
        private=self.root/"private.txt"
        private.write_bytes(b"other folder")
        try:
            Path("alias").hardlink_to(private)
        except OSError:
            self.skipTest("hard links not supported")
        with self.assertRaises(L.PluginError):
            j.inspect_item(dict(op="read",path="alias"))
        try:
            Path("link").symlink_to(private)
        except OSError:
            return
        with self.assertRaises(L.PluginError):
            j.checked_path("link")

    def test_no_private_outputs(self):
        secret="sk-proj-"+"Q"*39
        Path("demo.py").write_text("api_key = '"+secret+"'")
        job,_=self.make("inspect",{"operations":[{"op":"read","path":"demo.py"}]})
        for text in (j.reply(job,{"output":secret}),j.run_once(job),j.reply(job,dict(output="x"*4500))):
            self.assertIn("error",j.parse(job,text))
            self.assertNotIn(secret,text)

    def test_execute_and_no_replay(self):
        job,mode=self.make("exec",{"argv":["pwd"]})
        self.assertEqual(mode,"check")
        self.assertTrue(Path(j.parse(job,j.run_once(job))["output"]).samefile(self.workspace))
        self.assertIn("error",j.parse(job,j.run_once(job)))
        custom,action=self.make("exec",dict(argv=[sys.executable,"-I","-c","print(4+5)"]))
        self.assertEqual(action,"command")
        self.assertEqual(j.parse(custom,j.run_once(custom)),dict(exit=0,output="9"))

    def test_inspection_does_not_execute(self):
        with patch.object(j.subprocess,"run",side_effect=AssertionError("subprocess")):
            data=j.parse(self.job,j.run_once(self.job))
            self.assertEqual(data["items"][0]["folder"],"demo")

    def test_current_message_only(self):
        prompt=j.draft(self.job)
        with patch.dict(os.environ,{"CODEX_THREAD_ID":self.tid,"API_IN_CODEX_WORKER":""}),\
                patch.object(projects,"ProjectClient") as client,patch.object(projects,"_local_metadata",return_value={}):
            call=client.return_value.__enter__.return_value.call
            msg={"type":"userMessage","content":[{"type":"text","text":prompt}]}
            for items in ([],[dict(msg,type="agentMessage")],[msg,msg],[dict(msg,content=msg["content"]*2)]):
                call.return_value={"data":[{"items":items}]}
                with self.assertRaises(L.PluginError):
                    j.receive()
            call.return_value={"data":[{"items":[msg]}]}
            self.assertIn("items",j.parse(self.job,j.receive()))
            self.assertEqual(call.call_args.args[1]["limit"],1)

    def test_mcp_list(self):
        self.assertIsNone(mcp.handle({"method":"notifications/initialized"}))
        init=mcp.handle(dict(id=1,method="initialize",params={"protocolVersion":"2025-06-18"}))
        self.assertEqual(init["result"]["protocolVersion"],"2025-06-18")
        tools=mcp.handle(dict(id=2,method="tools/list"))["result"]["tools"]
        self.assertEqual([t["name"] for t in tools],["inspect","exec"])
        self.assertIn("error",mcp.handle(dict(id=3,method="not-a-tool")))

    def test_controller(self):
        b.ROOT.mkdir()
        for tool,args,automatic,sends in (("inspect",self.info,True,1),("inspect",self.info,False,0),
                ("exec",dict(argv=["python","--version"]),True,1),("exec",dict(argv=["other"]),True,0)):
            with patch.object(b,"binding",return_value=dict(self.link,automatic=automatic)),\
                    patch.object(b,"destination",return_value=self.target),patch.object(b,"unique_title",return_value=True),\
                    patch.object(remote,"open_url") as launch,patch.object(b,"ready") as ready,\
                    patch.object(b,"submit") as submit,patch.object(b,"wait_reply",return_value={"ok":True}),\
                    patch.object(j,"execute",side_effect=AssertionError("controller ran an argument vector")):
                msg=mcp.handle(dict(id=4,method="tools/call",params=dict(name=tool,arguments=args)))["result"]
                self.assertFalse(msg["isError"])
                self.assertEqual(ready.call_count,1)
                self.assertEqual(submit.call_count,sends)
                first,second=[urlsplit(c.args[0]) for c in launch.call_args_list]
                self.assertEqual(first.path,second.path)
                self.assertNotIn("prompt",parse_qs(first.query))
                parsed=parse_qs(second.query)
                self.assertEqual(parsed["hostId"],[self.device])
                job=j.check_prompt(parsed["prompt"][0],self.tid,self.folder,self.device)
                self.assertEqual(job["args"],args)

    def test_window_mismatch_stops(self):
        with patch.object(b,"window",return_value="mismatch") as window:
            with self.assertRaises(L.PluginError):
                b.submit("Demo",self.job["id"],j.draft(self.job))
            window.assert_called_once()
        with patch.object(b,"window",return_value="occupied"):
            with self.assertRaises(L.PluginError):
                b.ready("Demo",self.job["id"])

    def test_changed_target(self):
        b.ROOT.mkdir()
        with patch.object(b,"binding",return_value=self.link),patch.object(b,"unique_title",return_value=True),\
                patch.object(b,"destination",side_effect=[self.target,dict(self.target,tid="other")]),\
                patch.object(remote,"open_url") as launch,patch.object(b,"ready"),patch.object(b,"submit") as submit:
            with self.assertRaises(L.PluginError):
                b.call("inspect",self.info)
            self.assertEqual(launch.call_count,1)
            submit.assert_not_called()

    def test_disabled_when_no_link(self):
        with self.assertRaises(L.PluginError):
            b.binding()
        result=mcp.handle(dict(id=1,method="tools/call",params={"name":"inspect","arguments":self.info}))
        self.assertTrue(result["result"]["isError"])

    def test_unique_title(self):
        with patch.object(projects,"remote_entries",return_value=[(None,self.device,"","","")]),\
                patch.object(remote,"index") as read:
            one=(self.tid,self.folder,self.target["title"],0,None)
            read.return_value=[one]
            self.assertTrue(b.unique_title(self.target))
            read.return_value=[one,("else",self.folder,"demo",0,None)]
            self.assertFalse(b.unique_title(self.target))


if __name__=="__main__":
    unittest.main()
