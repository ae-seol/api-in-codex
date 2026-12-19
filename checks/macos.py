"""Simulate the macOS launch on POSIX with fake bundles, processes and no sockets."""
import contextlib
import io
import json
import os
from pathlib import Path
import plistlib
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
from urllib.parse import parse_qs,urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import api_in_codex as app
import desktop as d
import ledger as L
import native as n
import platform_support as host
import projects

TID="00000000-1111-2222-3333-444444444444"


@unittest.skipUnless(os.name=="posix" and sys.version_info>=(3,11),"POSIX and Python 3.11+")
class MacLaunch(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.project=self.root/"작업 & notes + #1"
        self.project.mkdir()
        # Match the filesystem's Unicode normalization on macOS.
        with contextlib.chdir(self.project):
            self.project=Path.cwd()
        self.enterContext(contextlib.chdir(self.root))
        self.enterContext(patch.dict(os.environ,dict(HOME=str(self.root),PATH=str(self.root/"bin"),
                OPENAI_API_KEY="unused",CODEX_THREAD_ID=TID,API_IN_CODEX_WINDOW_TOKEN="stale"),clear=True))
        self.enterContext(patch.multiple(host,MAC=True,WINDOWS=False))
        self.enterContext(patch.object(L,"HOME",host.data_dir()))
        self.enterContext(patch.object(L,"state",return_value={"ready":True}))
        self.enterContext(patch.object(d,"HOME",self.root/".codex"))
        base=self.root/".api-in-codex/official"
        self.enterContext(patch.multiple(n,BASE=base,PROFILE=base/"codex",UI=base/"desktop"))
        d.HOME.mkdir()
        (d.HOME/"config.toml").write_bytes(b"# regular")
        (d.HOME/"auth.json").write_bytes(b"{}")

        self.bundle=self.make_bundle("Codex","com.openai.codex")
        self.bundles=[self.bundle]
        self.trusted={self.bundle}
        self.enterContext(patch.object(host,"mac_bundles",return_value=self.bundles))
        self.enterContext(patch.object(socket,"socket",side_effect=AssertionError("unexpected socket")))
        self.enterContext(patch("webbrowser.open",side_effect=AssertionError("unexpected browser")))
        self.enterContext(patch.object(subprocess,"run",side_effect=self.command))
        self.worker=self.enterContext(patch.object(subprocess,"Popen",side_effect=self.launch_worker))
        self.desktop=Mock()
        self.desktop.return_value.pid=321
        self.desktop.return_value.wait.side_effect=[subprocess.TimeoutExpired("fixture",2),0]
        self.server=self.enterContext(patch.object(d,"Server"))
        stub=self.server.return_value.__enter__.return_value
        stub.server_port=43210
        stub.state={"ticket":"temporary-ticket"}
        stub.running=set()
        self.enterContext(patch.object(n,"new_return_chat",side_effect=AssertionError("Return unchecked")))
        self.enterContext(patch.object(app.handoff,"watch",side_effect=AssertionError("Return unchecked")))
        client=self.enterContext(patch.object(projects,"ProjectClient"))
        client.return_value.__enter__.return_value.list.side_effect=self.list_rows

    def tearDown(self):
        self.assertEqual({f.name:f.read_bytes() for f in d.HOME.iterdir()},
                         {"config.toml":b"# regular","auth.json":b"{}"})

    def make_bundle(self,name,identifier):
        bundle=self.root/"Applications"/(name+".app")
        for f in (bundle/"Contents/MacOS"/name,host.bundled_cli(bundle)[0]):
            f.parent.mkdir(parents=True)
            f.write_bytes(b"fixture")
            f.chmod(0o700)
        info=dict(CFBundleExecutable=name,CFBundleIdentifier=identifier)
        (bundle/"Contents/Info.plist").write_bytes(plistlib.dumps(info))
        return bundle

    def command(self,args,**kwargs):
        if args[0]=="/usr/bin/codesign":
            self.assertIn("--verify",args)
            self.assertIn("--strict",args)
            self.assertIn("2DC432GLL2"," ".join(args))
            return subprocess.CompletedProcess(args,int(Path(args[-1]) not in self.trusted))
        self.assertEqual(args,[str(host.bundled_cli(self.bundle)[0]),"debug","models",*d.METADATA_FLAGS])
        self.assertEqual(kwargs["cwd"],d.HOME)
        self.assertNotIn(d.TOKEN,kwargs["env"])
        model=dict(slug=d.MODEL,visibility="list",supported_in_api=True)
        return subprocess.CompletedProcess(args,0,L.encode({"models":[model]}))

    def list_rows(self,method="project/list",**opts):
        if method=="project/list":
            return [dict(id="project",name="Selected",roots=[dict(path=str(self.project))])]
        self.assertEqual(method,"thread/list")
        return [dict(id=TID,cwd=str(self.project))]

    def launch_worker(self,args,*,cwd,env,**kwargs):
        """Pipe the real launch request through native.run in-process."""
        self.assertEqual(args,[sys.executable,"-I","-B","-X","utf8",str(app.ROOT/"native.py")])
        self.assertEqual(cwd,self.project)
        self.assertNotIn(d.TOKEN,env)
        worker=Mock()
        def dispatch():
            data=worker.stdin.write.call_args.args[0]
            self.assertFalse(json.loads(data)["auto"])
            output=io.StringIO()
            with contextlib.chdir(cwd),patch.dict(os.environ,env,clear=True),\
                    patch.object(sys,"stdin",Mock(buffer=io.BytesIO(data))),\
                    patch.object(subprocess,"Popen",self.desktop),contextlib.redirect_stdout(output):
                n.run()
            worker.stdout=io.BytesIO(output.getvalue().encode())
        worker.stdin.close.side_effect=dispatch
        return worker

    def api_launch(self):
        self.desktop.assert_called_once()
        args=self.desktop.call_args.args[0]
        env=self.desktop.call_args.kwargs["env"]
        self.assertEqual(args[:-1],[str(self.bundle/"Contents/MacOS/Codex"),"--user-data-dir="+str(n.UI)])
        self.assertEqual(env["CODEX_HOME"],str(n.PROFILE))
        self.assertEqual(env["CODEX_SQLITE_HOME"],str(n.PROFILE))
        self.assertEqual(env["CODEX_ELECTRON_USER_DATA_PATH"],str(n.UI))
        self.assertNotIn("OPENAI_API_KEY",env)
        self.assertNotIn("CODEX_THREAD_ID",env)
        return args[-1],env

    def test_project_selection_and_isolated_launch(self):
        import tomllib
        self.assertEqual(L.HOME,self.root/"Library/Application Support/API in Codex")
        rows=app.preferences(dict(action="projects"))["projects"]
        self.assertEqual(rows,[dict(kind="Local",name="Selected",path=str(self.project))])
        folder=app.preferences(dict(action="folder",project=rows[0]["path"]))["path"]
        result=app.preferences(dict(action="run",project=folder,auto=False))
        self.assertIn("new chat",result["answer"])
        url,env=self.api_launch()
        parts=urlsplit(url)
        self.assertEqual((parts.scheme,parts.netloc,parts.path),("codex","threads","/new"))
        self.assertEqual(parse_qs(parts.query),{"path":[folder]})
        self.assertEqual(env[d.TOKEN],"temporary-ticket")
        text=(n.PROFILE/"config.toml").read_text("utf8")
        self.assertNotIn(env[d.TOKEN],text)
        self.assertNotIn("prefer_mxc",text)
        cfg=tomllib.loads(text)
        self.assertEqual(cfg["model_provider"],n.PROVIDER)
        self.assertEqual(cfg["model_providers"][n.PROVIDER]["base_url"],"http://127.0.0.1:43210/v1")
        self.assertEqual(json.loads((n.BASE/"status.json").read_bytes())["state"],"closed")

    def test_existing_api_chat_keeps_profile_and_uses_no_new_ticket(self):
        n.prepare()
        self.desktop.return_value.wait.side_effect=[0]
        with (n.BASE/"instance.lock").open("a+b") as lock:
            host.lock_file(lock)
            app.preferences(dict(action="open",profile="API",id=TID,project=str(self.project)))
        url,env=self.api_launch()
        self.assertEqual(url,"codex://threads/"+TID)
        self.assertNotIn(d.TOKEN,env)
        self.server.assert_not_called()

    def test_only_explicit_codex_open_uses_regular_profile(self):
        self.desktop.return_value.wait.side_effect=[0]
        app.preferences(dict(action="open",profile="Codex",id=TID,project=str(self.project)))
        self.desktop.assert_called_once()
        self.assertEqual(self.desktop.call_args.args[0],
                         [str(self.bundle/"Contents/MacOS/Codex"),"codex://threads/"+TID])
        env=self.desktop.call_args.kwargs["env"]
        self.assertEqual(env["CODEX_HOME"],str(d.HOME))
        self.assertTrue({d.TOKEN,"CODEX_SQLITE_HOME","CODEX_ELECTRON_USER_DATA_PATH"}.isdisjoint(env))
        self.server.assert_not_called()

    def test_existing_profile_timeout_does_not_retry_in_regular_app(self):
        n.prepare()
        with (n.BASE/"instance.lock").open("a+b") as lock:
            host.lock_file(lock)
            with self.assertRaisesRegex(L.PluginError,"Check the API window"):
                app.preferences(dict(action="run",project=str(self.project),auto=False))
        self.api_launch()
        self.server.assert_not_called()

    def test_early_exit_does_not_retry_in_regular_app(self):
        self.desktop.return_value.wait.side_effect=[0]
        with self.assertRaisesRegex(L.PluginError,"process exited"):
            app.preferences(dict(action="run",project=str(self.project),auto=False))
        self.api_launch()

    def test_unverified_app_does_not_launch(self):
        self.trusted.clear()
        with self.assertRaisesRegex(L.PluginError,"signed"):
            app.preferences(dict(action="run",project=str(self.project),auto=False))
        self.desktop.assert_not_called()

    def test_bundled_cli_also_skips_unverified_app(self):
        rejected=self.make_bundle("ChatGPT","com.openai.chat")
        self.bundles.insert(0,rejected)
        self.assertEqual(n.installed_app(),self.bundle/"Contents/MacOS/Codex")
        self.assertEqual(d.codex_executable(),host.bundled_cli(self.bundle)[0])
        self.trusted.clear()
        self.assertIsNone(host.codex_path())

    def test_redirected_api_profile_is_refused(self):
        n.BASE.mkdir(parents=True)
        n.PROFILE.symlink_to(d.HOME,target_is_directory=True)
        with self.assertRaisesRegex(L.PluginError,"isolate"):
            app.preferences(dict(action="run",project=str(self.project),auto=False))
        self.desktop.assert_not_called()

    def test_reject_nonlocal_or_missing_folders(self):
        for folder in ("relative","//host/path","ssh://host/path",r"C:\work",str(self.root/"missing")):
            with self.assertRaises(L.PluginError):
                app.preferences(dict(action="run",project=folder))
        self.worker.assert_not_called()


if __name__=="__main__":
    unittest.main()
