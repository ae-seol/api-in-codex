"""No live credentials, account changes or external connections."""
import http.client
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import api_in_codex as app
import desktop as d
import handoff as h
import ledger as L
import native as n
import projects


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        for mod,name,value in ((L,"HOME",self.home/"settings"),(d,"HOME",self.home/"original"),
                               (n,"BASE",self.home/"official"),(n,"PROFILE",self.home/"official/codex"),
                               (n,"UI",self.home/"official/display")):
            p=patch.object(mod,name,value)
            p.start()
            self.addCleanup(p.stop)
        n.prepare()
        self.model={"slug":d.MODEL,"supported_in_api":True,"visibility":"list"}

    def test_no_hook_or_prompt(self):
        self.assertNotIn("hooks",json.loads((app.ROOT/".codex-plugin/plugin.json").read_bytes()))
        self.assertFalse((app.ROOT/"hooks/hooks.json").exists())
        with patch.object(d.Client,"desktop_response",side_effect=AssertionError("network")):
            self.assertEqual(app.main("hook"),{})
            self.assertNotIn("summary",app.main("current"))

    def test_native_uses_private_data_dir(self):
        with d.Server(("127.0.0.1",0),d.Handler) as server:
            with patch.dict(os.environ,{"OPENAI_API_KEY":"fixture","CODEX_THREAD_ID":"fixture","OTHER_TOKEN":"fixture"}):
                env=n.environment(server)
            for k in ("OPENAI_API_KEY","CODEX_THREAD_ID","OTHER_TOKEN"):
                self.assertNotIn(k,env)
            self.assertEqual(env["CODEX_HOME"],str(n.PROFILE))
            self.assertEqual(env["CODEX_ELECTRON_USER_DATA_PATH"],str(n.UI))
            args=n.arguments("alias",Path(r"C:\a b"))
            self.assertIn("--user-data-dir="+str(n.UI),args)
            self.assertIn("path=",args[-1])
            self.assertNotIn(env[d.TOKEN],str(args))
            self.assertFalse(d.HOME.exists())

    def test_mac_installed_bundle_and_cli(self):
        import plistlib
        import platform_support as host
        bundle=self.home/"ChatGPT.app"
        executable=bundle/"Contents/MacOS/ChatGPT"
        cli=host.bundled_cli(bundle)[0]
        for path in (executable,cli):
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b"fixture")
        metadata={"CFBundleIdentifier":"com.openai.codex","CFBundleExecutable":"ChatGPT"}
        (bundle/"Contents/Info.plist").write_bytes(plistlib.dumps(metadata))
        with patch.object(host,"MAC",True),patch.object(host,"WINDOWS",False),\
                patch.object(host,"mac_bundles",return_value=[bundle]),\
                patch("os.access",return_value=True),patch("os.get_exec_path",return_value=[]),\
                patch("subprocess.run") as check:
            check.return_value.returncode=0
            self.assertEqual(d.codex_executable(),cli)
            self.assertEqual(n.installed_app(),executable)
            self.assertIn("/usr/bin/codesign",check.call_args.args[0])
            check.return_value.returncode=1
            with self.assertRaises(L.PluginError):
                n.installed_app()
            self.assertEqual(projects.wsl_distros(),[])
            self.assertEqual(projects.path_type("/Users/example/project"),"Local")
            self.assertIsNone(projects.path_type("relative"))
            self.assertIsNone(projects.path_type("//remote/share"))

    def test_restart_keeps_model_and_unrelated_options(self):
        cfg=n.PROFILE/"config.toml"
        with d.Server(("127.0.0.1",0),d.Handler) as server:
            n.configure(n.PROFILE,server,[self.model])
            self.assertNotIn(server.state["ticket"],cfg.read_text("utf8"))
            before=cfg.read_text("utf8")
            self.assertNotIn("model_reasoning_effort",before)
            before='model_reasoning_effort = "max"\n'+before
            cfg.write_text(before+'\n[ui]\nexample=true\n',encoding="utf8")
        with d.Server(("127.0.0.1",0),d.Handler) as server:
            n.configure(n.PROFILE,server,[self.model])
            after=cfg.read_text("utf8")
            self.assertIn('model_reasoning_effort = "max"',after)
            self.assertIn("example=true",after)
            self.assertIn(":"+str(server.server_port)+"/v1",after)
            self.assertFalse(d.HOME.exists())

    def test_unmanaged_configuration_refused(self):
        cfg=n.PROFILE/"config.toml"
        cfg.write_text("model='test'",encoding="utf8")
        with d.Server(("127.0.0.1",0),d.Handler) as server:
            with self.assertRaises(L.PluginError):
                n.configure(n.PROFILE,server,[self.model])
        self.assertEqual(cfg.read_text("utf8"),"model='test'")

    def test_first_workspace_seeds_only_the_selected_folder_once(self):
        project=self.home/"Workspace & 한글"
        project.mkdir()
        pid="00000000-1111-2222-3333-444444444444"
        path=n.PROFILE/".codex-global-state.json"
        with patch.object(projects,"ProjectClient") as client:
            client.return_value.__enter__.return_value.list.return_value=[
                dict(id=pid,roots=[dict(path=str(project))])]
            n.first_workspace(project)
            state=json.loads(path.read_bytes())
            self.assertEqual(set(state),{"local-projects","project-order"})
            self.assertEqual(state["project-order"],[pid])
            self.assertEqual(state["local-projects"][pid]["rootPaths"],[str(project)])
            n.first_workspace(self.home)
            client.assert_called_once_with(n.PROFILE)
        self.assertEqual(state,json.loads(path.read_bytes()))
        self.assertFalse(d.HOME.exists())
        self.assertFalse((n.PROFILE/"auth.json").exists())
        self.assertFalse((n.PROFILE/"config.toml").exists())

    def test_empty_desktop_store_keeps_other_settings(self):
        from contextlib import closing
        pid="00000000-1111-2222-3333-444444444444"
        legacy=n.PROFILE/".codex-global-state.json"
        legacy.write_bytes(b'{"local-projects":{"stale":{}}}')
        path=n.PROFILE/".codex-global-state.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE settings(scope TEXT NOT NULL,key TEXT NOT NULL,value TEXT NOT NULL,"
                       "PRIMARY KEY(scope,key)) WITHOUT ROWID")
            db.executemany("INSERT INTO settings VALUES (?,?,?)",[
                ("global","local-projects","{}"),("global","language",'"ko"'),("other","local-projects","{}")])
            db.commit()
            with patch.object(projects,"ProjectClient") as client:
                client.return_value.__enter__.return_value.list.return_value=[
                    dict(id=pid,roots=[dict(path=str(self.home))])]
                n.first_workspace(self.home)
                n.first_workspace(n.BASE)
                client.assert_called_once_with(n.PROFILE)
            saved={(scope,k):json.loads(v) for scope,k,v in db.execute("SELECT * FROM settings")}
        self.assertEqual(saved["global","project-order"],[pid])
        self.assertEqual(saved["global","local-projects"][pid]["rootPaths"],[str(self.home)])
        self.assertEqual(saved["global","language"],"ko")
        self.assertEqual(saved["other","local-projects"],{})
        self.assertEqual(legacy.read_bytes(),b'{"local-projects":{"stale":{}}}')

    def test_skip_foreign_or_redirected_desktop_settings(self):
        d.HOME.mkdir()
        original=d.HOME/".codex-global-state.json"
        original.write_bytes(b"{}")
        dest=n.PROFILE/original.name
        with patch.object(projects,"ProjectClient",side_effect=AssertionError("unexpected write")):
            os.link(original,dest)
            n.first_workspace(self.home)
            self.assertTrue(original.samefile(dest))
            dest.unlink()
            for raw in (b'{',b'{"project-order":["p"]}',b'{"electron-saved-workspace-roots":["folder"]}'):
                dest.write_bytes(raw)
                n.first_workspace(self.home)
                self.assertEqual(dest.read_bytes(),raw)
            store=n.PROFILE/".codex-global-state.sqlite"
            store.write_bytes(b"not a settings database")
            n.first_workspace(self.home)
            self.assertEqual(store.read_bytes(),b"not a settings database")
            with patch.object(n,"PROFILE",d.HOME),self.assertRaises(L.PluginError):
                n.first_workspace(self.home)
        self.assertEqual(original.read_bytes(),b"{}")

    def test_catalog_visibility(self):
        rows=[self.model,dict(self.model,slug="gpt-other"),dict(self.model,visibility="hide"),
              dict(self.model,supported_in_api=False)]
        with patch.object(d,"models",return_value=rows):
            self.assertEqual([m["slug"] for m in n.model_catalog()],[d.MODEL,"gpt-other"])

    def test_missing_model_in_older_cli_uses_verified_desktop_catalog(self):
        cli=self.home/"standalone"
        app_cli=self.home/"bundled"
        cli.touch()
        app_cli.touch()
        with patch.object(d,"codex_executable",return_value=cli),\
                patch.object(n.host,"desktop_cli",return_value=app_cli),\
                patch.object(d,"models",side_effect=[[dict(self.model,slug="gpt-old")],[self.model]]) as read:
            self.assertEqual(n.model_catalog(),[self.model])
            read.assert_called_with(app_cli)
        with patch.object(d,"models",return_value=[dict(self.model,supported_in_api=False)]),\
                patch.object(n.host,"desktop_cli",side_effect=AssertionError("unsupported model")):
            with self.assertRaises(L.PluginError):
                n.model_catalog()

    def test_only_api_profile_can_add_a_folder(self):
        app=projects.ProjectClient(d.HOME)
        project=self.home/"project"
        project.mkdir()
        with patch.object(app,"list",return_value=[]),patch.object(app,"call") as request:
            self.assertIsNone(projects.project_id(app,project))
            request.assert_not_called()
        with self.assertRaises(L.PluginError):
            app.call("project/create",{})
        record=dict(id="original",roots=[dict(path=str(project/".."/"project"))])
        with patch.object(app,"list",return_value=[record]):
            self.assertEqual(projects.project_id(app,project),"original")
        app=projects.ProjectClient(n.PROFILE)
        wrong=dict(id="api",roots=[dict(path=str(self.home))])
        with patch.object(app,"list",return_value=[]),patch.object(app,"call",return_value={"project":wrong}):
            with self.assertRaises(L.PluginError):
                projects.project_id(app,project)

    def test_per_request_selection(self):
        q=dict(model="gpt-test",input=[],stream=True,reasoning={"effort":"medium"},service_tier="fast")
        p=d.inference_params(q,False,{"gpt-test"})
        self.assertEqual(p["service_tier"],"priority")
        self.assertEqual(p["reasoning"]["effort"],"medium")
        self.assertFalse(p["store"])
        with self.assertRaises(L.PluginError):
            d.inference_params(q,False,{d.MODEL})

    def test_gateway_auth(self):
        server=d.Server(("127.0.0.1",0),d.Handler)
        server.native_models={d.MODEL}
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def send(path="/v1/responses",**headers):
            c=http.client.HTTPConnection(d.LOOPBACK,server.server_port,timeout=4)
            try:
                c.request("POST",path,L.encode(dict(model=d.MODEL,input=[],stream=True)),headers)
                r=c.getresponse()
                return r.status,r.read()
            finally:
                c.close()
        auth={"Authorization":"Bearer "+server.state["ticket"]}
        seen=[]
        def collect(self,compact,body,start,write):
            seen.append(compact)
            start("text/event-stream")
            write(b"ok")
        with patch.object(L,"begin",return_value="test"),patch.object(d.Client,"desktop_response",collect):
            self.assertEqual(send()[0],403)
            self.assertEqual(send(Origin="https://example.com",**auth)[0],403)
            self.assertEqual(send(Cookie="anything",**auth)[0],403)
            self.assertEqual(send("/v1/arbitrary",**auth)[0],403)
            self.assertEqual(send(**auth),(200,b"ok"))
            self.assertEqual(send("/v1/responses/compact",**auth)[0],200)
            self.assertEqual(seen,[False,True])

    def test_original_transcript_stays_intact(self):
        p=d.HOME/"sessions/2026/12/20/demo.jsonl"
        p.parent.mkdir(parents=True)
        p.write_bytes(b"fixture")
        h.copy_log(p,d.HOME,n.PROFILE)
        target=n.PROFILE/p.relative_to(d.HOME)
        self.assertEqual(target.read_bytes(),p.read_bytes())
        self.assertFalse(p.samefile(target))
        p.write_bytes(b"concurrent update")
        with self.assertRaises(L.PluginError):
            h.copy_log(p,d.HOME,n.PROFILE)
        self.assertEqual(target.read_bytes(),b"fixture")

    def test_no_unscoped_transfer(self):
        with self.assertRaises(L.PluginError):
            h.transfer(self.home,"API","../other")
        with self.assertRaises(L.PluginError):
            h.locate(d.HOME,dict(id="00000000-1111-2222-3333-444444444444",path=str(n.UI/"other.jsonl")))
        with self.assertRaises(L.PluginError):
            projects.check_chat(n.PROFILE,self.home,"Cloud","unknown")

    def test_separate_new_chat_and_resume_links(self):
        from urllib.parse import urlparse,parse_qs
        tid="00000000-1111-2222-3333-444444444444"
        new=n.arguments("alias",Path(r"C:\Work\test & sample"))
        resume=n.arguments("alias",Path(r"C:\Work\test & sample"),tid)
        self.assertEqual(new[1],resume[1])
        self.assertEqual(urlparse(new[-1]).path,"/new")
        self.assertEqual(parse_qs(urlparse(new[-1]).query)["path"],[r"C:\Work\test & sample"])
        self.assertEqual(resume[-1],"codex://threads/"+tid)
        with self.assertRaises(L.PluginError):
            n.arguments("alias",self.home,"../arbitrary")

    def test_existing_profile_is_reused(self):
        import io
        with patch.object(n,"installed_app",return_value="alias"),patch.object(L,"state",return_value={"ready":True}),\
                patch.object(n,"activate") as activate, patch.object(n,"model_catalog") as catalog,\
                patch.object(n,"send_result") as result,patch.object(n,"first_workspace") as initial:
            with (n.BASE/"instance.lock").open("a+b") as lock:
                n.host.lock_file(lock)
                for _ in range(2):
                    with patch.object(sys,"stdin") as stdin:
                        stdin.buffer=io.BytesIO(b'{"action":"open","profile":"API"}\n')
                        n.run()
            self.assertEqual(activate.call_count,2)
            self.assertTrue(all(c.args[2] is None for c in activate.call_args_list))
            self.assertEqual(result.call_count,2)
            catalog.assert_not_called()
            initial.assert_not_called()

    def test_auto_return_default_and_explicit_off(self):
        tid="00000000-1111-2222-3333-444444444444"
        data=dict(action="branch",profile="Codex",id=tid,project=str(self.home))
        with patch.object(h,"transfer",return_value={"profile":"API","id":tid}),\
                patch.object(app,"launch",return_value={"answer":"ok"}) as launch,patch.object(h,"watch") as watch,\
                patch.object(L,"state",return_value={"ready":True}):
            app.preferences(data)
            if n.host.WINDOWS or n.host.MAC:
                watch.assert_called_once_with(self.home,tid)
            else:
                watch.assert_not_called()
            watch.reset_mock()
            marker=h.folder(self.home,"API")/(tid+".json")
            marker.parent.mkdir(parents=True)
            marker.write_bytes(L.encode({"auto":True,"turn":"fake"}))
            app.preferences(dict(data,auto=False))
            self.assertFalse(json.loads(marker.read_bytes())["auto"])
            app.preferences(dict(data,action="open"))
            app.preferences(dict(data,action="run"))
            launch.assert_called_with(self.home,auto=True)
            app.preferences(dict(data,action="run",auto=False))
            launch.assert_called_with(self.home,auto=False)
            watch.assert_not_called()

    @unittest.skipUnless(n.host.WINDOWS,"Windows drive and UNC paths")
    def test_windows_wsl_and_unc(self):
        self.assertEqual(projects.path_type(r"C:\work"),"Local")
        self.assertEqual(projects.path_type(r"\\?\C:\work"),"Local")
        self.assertEqual(projects.path_type(r"\\wsl.localhost\Ubuntu\home\app"),"WSL")
        self.assertEqual(projects.norm(r"\\wsl.localhost\Ubuntu\home\app"),
                         projects.norm(r"\\wsl$\Ubuntu\home\app"))
        with patch.object(Path,"is_dir",side_effect=AssertionError("unexpected file access")),\
                patch.object(projects,"wsl_distros",return_value=["Ubuntu"]):
            for path in (r"\\server\share",r"\\?\UNC\server\share",r"\\wsl$\unknown\work",
                         r"\\.\pipe\name",r"ssh://host/folder","/linux/path","D:name","file://server/share"):
                self.assertIsNone(projects.local_root(path))

    def test_only_projects_on_this_computer(self):
        d.HOME.mkdir()
        data={"remote-projects":[
            dict(hostId="remote-control:abc",remotePath=r"C:\work",label="Device project"),
            dict(hostId="remote-ssh-discovered:other",remotePath="/private",label="Ignore"),
            dict(hostId="remote-control:def",remotePath="invalid\npath",label="Reject")],
            "auth":"test-value-that-must-not-leave-the-file"}
        (d.HOME/".codex-global-state.json").write_bytes(L.encode(data))
        folders=[dict(name="Example",roots=[dict(path=str(self.home))])]
        with patch.object(projects,"saved_projects",return_value=folders),\
                patch.object(projects,"wsl_distros",return_value=["Ubuntu"]):
            rows=projects.choices(n.PROFILE)
        self.assertEqual([r["kind"] for r in rows],["Local","WSL"])
        self.assertNotIn("remote-control:abc",str(rows))
        self.assertNotIn("test-value",str(rows))
        for action in ("devices","remote-open","execution-run","device-setup"):
            with self.assertRaises(L.PluginError):
                app.preferences({"action":action})
        with patch.object(projects,"ProjectClient",side_effect=AssertionError("Must reject before lookup")):
            for suffix in ("?hostId=remote-control:abc","?prompt=bad","?hostId=ssh:abc","/bad","#prompt"):
                with self.assertRaises(L.PluginError):
                    projects.resolve_link("codex://threads/00000000-1111-2222-3333-444444444444"+suffix)

    def test_project_rpc_error_is_not_silenced(self):
        import io
        with patch("subprocess.Popen") as p:
            client=projects.ProjectClient(self.home)
            client.process=p.return_value
            client.process.stdout=io.StringIO('{"id":1,"error":{"message":"private"}}\n')
            with self.assertRaisesRegex(L.PluginError,"project/list"):
                client.call("project/list",{})
            with self.assertRaises(L.PluginError):
                client.call("turn/start",{})

    @unittest.skipUnless(n.host.WINDOWS,"Windows drive and case rules")
    def test_folder_membership_and_separate_roots(self):
        def record(pid,path):
            return dict(id=pid,roots=[{"path":path}])
        groups=[record("drive","C:\\"),record("top",r"C:\work"),record("child",r"C:\work\repo")]
        scope=projects.Scope(r"C:\work",groups,{
            "thread-project-assignments":{"old":dict(projectKind="local",projectId="old-project"),
                                          "other":dict(projectKind="remote")},
            "app-server-project-id-by-legacy-project-id-by-host":{"local:pc":{"old-project":"top"}},
            "thread-project-membership-host-ids":{"remote":"remote-control:abc"},
            "projectless-thread-ids":["free"]})
        match=lambda path,tid="a",pid=None:scope.match(dict(cwd=path,id=tid,projectId=pid))
        self.assertEqual(match(r"\\?\C:\WORK"),"folder")
        self.assertEqual(match("C:/Work/lib"),"subfolder")
        self.assertEqual(match(r"C:\work","free"),"folder")
        self.assertIsNone(match(r"C:\work\lib","free"))
        self.assertEqual(match(r"C:\work\lib","free","top"),"subfolder")
        self.assertEqual(match(r"C:\linked-worktree","old"),"project")
        self.assertIsNone(match(r"C:\work\repo\test"))
        self.assertIsNone(match(r"C:\workbench"))
        self.assertIsNone(match(r"C:\work","remote"))
        self.assertIsNone(match(r"C:\work","other"))
        self.assertIsNone(match(r"C:\work","a","child"))
        drive=projects.Scope("C:\\",groups,{})
        self.assertEqual(drive.match(dict(id="a",cwd=r"C:\temp\test")),"drive")
        self.assertIsNone(drive.match(dict(id="b",cwd=r"C:\work\repo")))

    @unittest.skipUnless(n.host.WINDOWS,"Windows WSL aliases")
    def test_wsl_keeps_linux_case(self):
        scope=projects.Scope(r"\\wsl$\Ubuntu\home\proj",[],{})
        self.assertEqual(scope.match(dict(id="a",cwd=r"\\wsl.localhost\ubuntu\home\proj\src")),"subfolder")
        self.assertIsNone(scope.match(dict(id="b",cwd=r"\\wsl.localhost\ubuntu\home\Proj")))

    def test_only_exact_projectless_chats_are_listed(self):
        root=self.home/"workspace"
        tids=["00000000-1111-2222-3333-44444444444"+str(i) for i in range(2)]
        with patch.object(projects,"ProjectClient") as client,\
                patch.object(projects,"_local_metadata",return_value={"projectless-thread-ids":tids}):
            mock=client.return_value.__enter__.return_value
            mock.list.side_effect=lambda method="project/list",**kw: [] if method=="project/list" else [
                dict(id=tids[0],cwd=str(root)),dict(id=tids[1],cwd=str(root/"src"))]
            for refresh in (False,True):
                for folder,tid in zip((root,root/"src"),tids):
                    rows=projects.index(self.home,folder,"Codex",rescan=refresh)
                    self.assertEqual([t["id"] for t in rows],[tid])

    def test_return_verification_checks_project_after_rescan(self):
        with patch.object(h,"Client") as client,patch.object(projects,"project_id",return_value="local"):
            reader=client.return_value.__enter__.return_value
            reader.list.side_effect=[[],[],[{"id":"copy"}]]
            h.verify_return(self.home,"copy")
            self.assertEqual(reader.list.call_args.kwargs["projectId"],"local")
            self.assertEqual(reader.list.call_args.kwargs["includedThreadIds"],["copy"])
            reader.list.side_effect=[[],[],[]]
            with self.assertRaisesRegex(L.PluginError,"Copy saved"):
                h.verify_return(self.home,"copy")

    def test_scan_only_when_requested_preserves_indexed_rows(self):
        tid=lambda i:"00000000-1111-2222-3333-44444444444"+str(i)
        def row(i):
            return dict(id=tid(i),cwd=str(self.home/"workspace"/"src"),preview="synthetic")
        def reply(method="project/list",**options):
            if method=="project/list":return []
            if options.get("archived"):return [row(4)]
            if options.get("modelProviders")==[]:return [row(1),row(2),row(3)]
            if options["useStateDbOnly"]:return [row(1)]
            return [row(2)]
        with patch.object(projects,"ProjectClient") as client:
            mock=client.return_value.__enter__.return_value
            mock.list.side_effect=reply
            normal=projects.index(self.home,self.home/"workspace","Codex")
            self.assertEqual(len(normal),1)
            self.assertEqual(mock.list.call_count,2)
            stats={}
            extra=projects.index(self.home,self.home/"workspace","Codex",diagnostics=stats)
            self.assertEqual({v["id"] for v in extra},{tid(1),tid(2)})
            self.assertEqual(stats,dict(extra=1,archived=1,other=1))

    def test_partial_failure_keeps_other_profile_visible(self):
        def query(home,*args,**kwargs):
            if home==n.PROFILE:raise L.PluginError("unavailable")
            return [{"id":"demo","ts":0}]
        warnings=[]
        with patch.object(projects,"index",side_effect=query):
            rows=projects.chats(n.PROFILE,self.home,warnings=warnings)
        self.assertEqual(rows,[{"id":"demo","ts":0}])
        self.assertEqual(warnings,["API history unavailable. Refresh to try again."])


if __name__=="__main__":
    unittest.main()
