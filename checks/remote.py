"""Controller routing, data boundaries and remote command checks without real profiles."""
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
import json
import io
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import install
import api_in_codex as app
import desktop as d
import ledger as L
import native
import projects
import remote
import server_run as server
import visible


class Remote(unittest.TestCase):
    def test_visible_receipts_are_only_sanitized_reports(self):
        raw=("private=do not copy\nhttp=200\nrequests=1\nresumed=false\nrequestref=abcd12345678\n"
             "servicetier=default\neffort=max\nhttp=200\nrequests=1\nresumed=true\n"
             "requestref=001122334455\nservicetier=fast\nverified=true\nindexed=true")
        with patch.object(visible.host,"WINDOWS",True),patch.object(visible,"read",return_value=raw):
            result=app.main("receipts")
            self.assertEqual([row["serviceTier"] for row in result["receipts"]],["default","fast"])
            self.assertNotIn("verified",result)
            self.assertNotIn("private",str(result))
            self.assertTrue(visible.receipts("a1b2c3d4e5")["indexed"])
            with self.assertRaises(L.PluginError):
                visible.receipts("arbitrary text")
        for data in ("requestref=invalid","http=200\nmessage=private","requestref=001122334455"):
            self.assertEqual(visible.parse(data)[0],[])
        with patch.object(visible.host,"WINDOWS",False),patch.object(visible.subprocess,"run",side_effect=AssertionError("reader")):
            self.assertEqual(visible.read("receipts"),"")

    def setUp(self):
        box=tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.home=Path(box.name).resolve()
        self.host="remote-control:env_e_fixture"
        self.other="remote-control:env_e_different"
        self.path=r"C:\test folder"
        self.id=str(uuid.uuid4())
        self.foreign=str(uuid.uuid4())
        self.row=dict(id="p1",hostId=self.host,label="Host project",remotePath=self.path)
        self.data={"remote-projects":[self.row,dict(self.row,hostId=self.other,id="p2"),
                    dict(self.row,hostId="remote-ssh-codex-managed:server"),
                    dict(self.row,hostId=self.host+"&prompt=bad"),dict(self.row,hostId="local")]}
        self.data["thread-project-assignments"]={}
        self.data["thread-project-membership-host-ids"]={}
        for mod,name,value in ((d,"HOME",self.home),(L,"HOME",self.home/"keys"),
                               (remote,"UI",self.home/"remote/ui"),(server,"ROOT",self.home/"worker")):
            p=patch.object(mod,name,value)
            p.start()
            self.addCleanup(p.stop)
        env=patch.dict(os.environ,{"CODEX_THREAD_ID":str(uuid.uuid4()),server.SERVER_KEY:"sk-proj-"+"x"*22})
        env.start()
        self.addCleanup(env.stop)
        self.db=self.home/".codex-global-state.sqlite"
        self.catalog=self.home/"sqlite/codex.db"
        self.catalog.parent.mkdir()
        self.save()
        self.ref=projects.remote_projects(self.home)[0]["ref"]

    def save(self):
        con=sqlite3.connect(self.db)
        try:
            with con:
                con.execute("create table if not exists settings(scope text,key text,value text)")
                con.execute("delete from settings")
                con.executemany("insert into settings values('global',?,?)",[(k,json.dumps(v)) for k,v in self.data.items()])
                con.execute("insert into settings values('other','remote-projects','{}')")
        finally:
            con.close()

    def populate(self):
        con=sqlite3.connect(self.catalog)
        try:
            with con:
                con.execute("create table local_thread_catalog_hosts(host_id,host_kind)")
                con.execute("create table local_thread_catalog(host_id,thread_id,cwd,display_title,source_updated_at,project_id,missing_candidate,source_kind,thread_source)")
                for h in (self.host,self.other):
                    con.execute("insert into local_thread_catalog_hosts values (?,'remote-control')",(h,))
                con.executemany("insert into local_thread_catalog values(?,?,?,?,12500,NULL,?,?,?)",[
                    (self.host,self.id,r"\\?\C:\TEST FOLDER","Example",0,"vscode","user"),
                    (self.other,self.foreign,self.path,"Other computer",0,"vscode",None),
                    (self.host,str(uuid.uuid4()),self.path+"-other","Wrong folder",0,"cli",None),
                    (self.host,str(uuid.uuid4()),self.path,"Internal",0,"subagent",None),
                    (self.host,str(uuid.uuid4()),self.path,"Archived",1,"vscode",None)])
        finally:
            con.close()

    def test_live_index_supersedes_stale_json(self):
        (self.home/".codex-global-state.json").write_bytes(L.encode({"remote-projects":[dict(self.row,label="Old")]}))
        rows=projects.remote_projects(self.home)
        self.assertEqual(len(rows),2)
        self.assertNotEqual(rows[0]["ref"],rows[1]["ref"])
        self.assertNotIn("Old",str(rows))
        self.assertNotIn(self.host,str(rows))
        self.data["remote-projects"]=[]
        self.save()
        self.assertEqual(projects.remote_projects(self.home),[])

    def test_catalog_is_host_and_project_scoped(self):
        self.populate()
        self.assertEqual([x["id"] for x in remote.chats(self.ref)],[self.id])
        self.data["thread-project-assignments"][self.id]=dict(hostId=self.host,projectId="different",projectKind="remote")
        self.save()
        self.assertEqual(remote.chats(self.ref),[])

    def test_local_and_linux_path_matching(self):
        self.assertNotEqual(remote.canonical("/home/user/Repo"),remote.canonical("/home/user/repo"))
        self.assertEqual(remote.canonical(r"\\?\D:\code\project"),remote.canonical("d:/code/project/"))
        self.assertFalse(remote.canonical("relative/path"))

    def test_legacy_assignments_only(self):
        self.data["thread-project-assignments"][self.id]=dict(hostId=self.host,projectKind="remote",projectId="p1")
        self.save()
        self.assertEqual(remote.chats(self.ref),[])
        self.data["thread-project-membership-host-ids"][self.id]=self.host
        self.save()
        self.assertEqual(remote.chats(self.ref)[0]["id"],self.id)

    def test_direct_links_and_drafts(self):
        for intent,prompt in remote.DRAFTS.items():
            value=remote.link(self.host,self.id,intent)
            u=urlsplit(value)
            self.assertEqual((u.scheme,u.netloc,u.path),("codex","threads","/"+self.id))
            self.assertEqual(parse_qs(u.query),dict(hostId=[self.host],**({"prompt":[prompt]} if prompt else {})))
        plain=remote.link(self.host,self.id,"open")
        for x in (plain,self.id,"codex://threads/"+self.id):
            self.assertEqual(remote.parse_link(x,self.host),self.id)
        for x in (plain+"#test",plain+"&prompt=send",plain+"&hostId=bad",plain.replace("codex:","http:"),
                  plain.replace("threads/","threads:5/"),"codex://threads/new",self.id+"\nmore",None,
                  remote.link(self.other,self.id,"open")):
            with self.assertRaises(L.PluginError):
                remote.parse_link(x,self.host)

    def test_find_chat_in_project_picker(self):
        self.populate()
        link=remote.link(self.host,self.id,"open")
        with patch.object(remote,"launch",side_effect=AssertionError("unexpected launch")):
            result=app.preferences({"action":"resolve-link","link":link})
            self.assertEqual(result["project"]["ref"],self.ref)
            self.assertEqual(result["id"],self.id)
            self.assertNotIn(self.host,str(result))
            for value in (link+"&prompt=run",remote.link(self.other,self.id,"open"),
                          link.replace("remote-control","remote-ssh"),link.replace("codex://","https://")):
                with self.assertRaises(L.PluginError):
                    remote.resolve_link(value)

    def test_local_link_resolves_only_local_profile(self):
        with patch.object(projects,"ProjectClient") as rpc,patch.object(projects,"local_root",return_value=self.path):
            rpc.return_value.__enter__.return_value.call.return_value={
                "thread":{"cwd":self.path,"id":self.id,"modelProvider":"openai"}}
            result=remote.resolve_link("codex://threads/"+self.id)
            self.assertEqual(result,dict(kind="local",path=self.path,id=self.id,profile="Codex"))
            with self.assertRaises(L.PluginError):
                remote.resolve_link("codex://threads/"+self.foreign)

    def test_launch_keeps_login_and_filters_keys(self):
        self.populate()
        with patch.dict(os.environ,{"CODEX_ELECTRON_USER_DATA_PATH":"other","OPENAI_API_KEY":"bad",
                                     "CODEX_SQLITE_HOME":"other",d.TOKEN:"bad"}),\
             patch.object(native,"installed_app",return_value="alias"),patch.object(remote.subprocess,"Popen") as start,\
             patch.object(L,"begin",side_effect=AssertionError("read key")),\
             patch.object(app,"launch",side_effect=AssertionError("opened local API")):
            start.return_value.wait.return_value=0
            for separate in (True,False):
                app.preferences({"action":"remote-open","ref":self.ref,"id":self.id,"intent":"run","separate":separate})
                args=start.call_args.args[0]
                self.assertEqual(args[0],"alias")
                self.assertEqual(args[-1],remote.link(self.host,self.id,"run"))
                env=start.call_args.kwargs["env"]
                self.assertEqual(env["CODEX_HOME"],str(self.home))
                for key in (d.TOKEN,"OPENAI_API_KEY",server.SERVER_KEY,"CODEX_SQLITE_HOME"):
                    self.assertNotIn(key,env)
                self.assertEqual("CODEX_ELECTRON_USER_DATA_PATH" in env,separate)
                self.assertEqual(len(args),3 if separate else 2)
            remote.launch(self.ref,None,"open",pasted=self.foreign)
            for ref,tid,action,pasted in [("stale",self.id,"open",None),(self.ref,self.foreign,"open",None),
                                         (self.ref,self.id,"setup",self.id),(self.ref,self.id,"send",None)]:
                with self.assertRaises(L.PluginError):
                    remote.launch(ref,tid,action,pasted=pasted)
            self.assertEqual(start.call_count,3)

    def test_status_and_empty_request_are_free(self):
        with patch.object(d,"Client",side_effect=AssertionError("network")),\
                patch.object(server,"RunServer",side_effect=AssertionError("started service")):
            state=server.command("remote-status")
            self.assertNotIn(os.getenv(server.SERVER_KEY),str(state))
            for task in ("",os.getenv(server.SERVER_KEY),"x"*65537):
                with self.assertRaises(L.PluginError):
                    server.run(task)
            with patch.dict(os.environ,{"CODEX_THREAD_ID":""}):
                with self.assertRaises(L.PluginError):
                    server.run("one")
            with patch.dict(os.environ,{server.WORKER:"1"}):
                with self.assertRaises(L.PluginError):
                    server.command("remote-status")

    def test_worker_scope_and_lock(self):
        key=server.chat_key()
        with server.exclusive(key),patch.object(d,"codex_executable",return_value="codex"):
            with self.assertRaises(L.PluginError):
                with server.exclusive(key):
                    self.fail("collision allowed")
            with server.RunServer((d.LOOPBACK,0),d.Handler) as gate:
                for edit in (False,True):
                    args,env=server.worker(gate,self.id,edit)
                    self.assertNotIn(os.getenv(server.SERVER_KEY),str((args,env)))
                    self.assertNotIn(gate.state["ticket"],str(args))
                    self.assertNotIn("CODEX_THREAD_ID",env)
                    self.assertEqual(args[args.index("--disable")+1],"plugins")
                    self.assertEqual(args[-3:],["resume",self.id,"-"])
                    self.assertIn("workspace-write" if edit else "read-only",args)
                    self.assertIn("127.0.0.1",str(args))
                    self.assertIn('shell_environment_policy.set.'+server.WORKER+'="1"',args)
                    self.assertEqual(env["CODEX_HOME"],env["CODEX_SQLITE_HOME"])
                    self.assertNotEqual(env["CODEX_HOME"],str(d.HOME))

    def test_zero_billing_cannot_claim_api_success(self):
        with patch.object(d,"codex_executable",return_value="codex"),\
                patch.object(server,"collect",return_value=(self.id,"unverified")):
            with self.assertRaisesRegex(L.PluginError,"No completed"):
                server.run("one")
        with L.db() as con:
            self.assertIsNone(L.get(con,"remote:"+server.chat_key()))

    def test_redirected_storage_is_rejected(self):
        other=self.home/"other"
        other.mkdir()
        try:
            server.ROOT.symlink_to(other,target_is_directory=True)
        except OSError:
            if os.name!="nt":
                raise
            import _winapi
            _winapi.CreateJunction(str(other),str(server.ROOT))
        self.assertFalse(install.host.safe_folder(server.ROOT))
        with self.assertRaises(L.PluginError):
            with server.exclusive("redirect"):
                self.fail("Used redirected storage")
        self.assertEqual(list(other.iterdir()),[])

    @unittest.skipUnless(os.name=="nt","Windows 8.3 alias")
    def test_server_mode_with_short_windows_path(self):
        import ctypes
        base=self.home/"A long Windows User Profile"
        base.mkdir()
        buf=ctypes.create_unicode_buffer(4096)
        self.assertTrue(ctypes.windll.kernel32.GetShortPathNameW(str(base),buf,len(buf)))
        short=Path(buf.value)
        if short==base:
            short=Path("\\\\?\\"+str(base))
        self.assertTrue(short.samefile(base))
        folder=short/"API in Codex"
        with patch.object(L,"HOME",folder),patch.object(server,"ROOT",folder/"remote"),\
             patch.object(d,"codex_executable",return_value="codex"):
            self.assertTrue(server.mode(True)["active"])
            with server.exclusive("short"),server.RunServer((d.LOOPBACK,0),d.Handler) as listener:
                _,env=server.worker(listener,None,False)
                self.assertTrue(Path(env["CODEX_HOME"]).samefile(base/"API in Codex/remote/codex"))
            self.assertFalse(server.mode(False)["active"])

    def test_one_draft_for_install_and_public_offer(self):
        import device_keys as k
        with patch.object(k,"start",return_value="AIC1Q_"+"X"*118):
            draft=remote.transfer_draft(self.host,self.id,"offer",None,"Fixture",False)
            self.assertIn("Install.cmd",draft)
            self.assertIn("remote-offer",draft)
            self.assertIn("reuse it",draft)
            self.assertNotIn("sk-proj-",draft)
        if os.name=="nt":
            with patch.object(k,"seal",return_value="AIC1C_"+"Y"*200):
                activation=remote.transfer_draft(self.host,self.id,"approve","public","Fixture",True,True)
                self.assertIn("remote-on",activation)
                self.assertIn("remote-accept-test",activation)
                minimal=remote.transfer_draft(self.host,self.id,"approve","public","Fixture",False)
                self.assertNotIn("remote-on",minimal)
                self.assertNotIn("remote-accept-test",minimal)

    def test_worker_cannot_request_another_run(self):
        with patch.object(d,"HOME",(server.ROOT/"codex").resolve()),\
                patch.object(server,"new_chat",side_effect=AssertionError("recursive worker")):
            with self.assertRaisesRegex(L.PluginError,"Nested"):
                server.command("remote-new")

    def test_failed_cli_uses_only_safe_error_categories(self):
        with self.assertRaises(L.PluginError) as failure:
            server.collect([sys.executable,"-I","-c",
                            "import sys;sys.stderr.write('permission denied /private diagnostics');sys.exit(2)"],
                           dict(os.environ),"nonsecret fixture",None)
        self.assertIn("permission denied",str(failure.exception))
        self.assertNotIn("private",str(failure.exception))
        self.assertNotIn("diagnostics",str(failure.exception))
        self.assertIsNone(server.classify("unrelated custom output"))
        self.assertEqual(server.classify("os error 10013"),"network blocked")

    def test_headless_setup_rejects_pipe(self):
        with patch.object(install.host,"WINDOWS",True),patch.object(sys,"stdin",io.StringIO("untrusted")),\
                patch.object(L,"preferences",side_effect=AssertionError("accepted piped key")):
            with self.assertRaisesRegex(RuntimeError,"interactive terminal"):
                install.set_server_key()

    @unittest.skipUnless(os.name=="nt","Windows DPAPI only")
    def test_private_terminal_setup_and_cancel(self):
        from contextlib import redirect_stdout
        fake=os.environ[server.SERVER_KEY]
        result=io.StringIO()
        with patch.object(sys.stdin,"isatty",return_value=True),patch.object(sys.stderr,"isatty",return_value=True),\
                patch("getpass.getpass",return_value=fake) as prompt,redirect_stdout(result):
            install.set_server_key()
            with patch("builtins.input",return_value="n"):
                install.set_server_key()
            prompt.assert_called_once()
        self.assertNotIn(fake,result.getvalue())
        with L.db() as con:
            self.assertNotIn(fake.encode(),L.get(con,"key"))
        self.assertEqual(L.begin("probe",L.state()["revision"]),fake)
        L.finish("probe","done")


if __name__=="__main__":
    unittest.main()
