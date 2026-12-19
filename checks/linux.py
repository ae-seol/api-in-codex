"""Linux smoke checks. Uses disposable homes, no GUI or provider credentials."""
import hmac
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
PLUGIN=ROOT/"plugins/api-in-codex"
sys.path.insert(0,str(PLUGIN))


@unittest.skipUnless(sys.platform=="linux","Requires Linux")
class Linux(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="aic-linux-")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.home=self.root/"home"
        self.codex=self.root/"codex"
        for folder in (self.home,self.codex,self.root/"project"):
            folder.mkdir(mode=0o700)
        self.env=dict(HOME=str(self.home),CODEX_HOME=str(self.codex),XDG_DATA_HOME=str(self.root/"data"),
                      PATH=os.environ.get("PATH",os.defpath),LANG="C.UTF-8",CODEX_DISABLE_AUTO_UPDATE="1")

    def test_wrapping_file(self):
        with patch.dict(os.environ,self.env,clear=True):
            import keybox
            key=keybox._file_key(create=True)
            path=self.home/".config/api-in-codex/local.wrap"
            self.assertEqual(len(key),32)
            self.assertEqual(path.stat().st_uid,os.getuid())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode),0o700)
            self.assertTrue(hmac.compare_digest(key,keybox._file_key(create=False)))
            path.chmod(0o640)
            with self.assertRaisesRegex(keybox.L.PluginError,"permissions"):
                keybox._file_key(create=False)
            path.chmod(0o600)
            os.link(path,self.root/"second-link")
            with self.assertRaisesRegex(keybox.L.PluginError,"permissions"):
                keybox._file_key(create=False)

    @unittest.skipUnless(shutil.which("codex"),"Requires a plugin-capable Codex CLI")
    def test_install_verify_and_headless_commands(self):
        def invoke(script,action):
            result=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(script),action],
                                  cwd=self.root/"project",env=self.env,stdin=subprocess.DEVNULL,
                                  capture_output=True,text=True,timeout=120)
            self.assertEqual(result.returncode,0,result.stderr)
            return result.stdout
        version=json.loads((PLUGIN/".codex-plugin/plugin.json").read_bytes())["version"]
        app=self.codex/"plugins/cache/api-in-codex-local/api-in-codex"/version/"api_in_codex.py"
        invoke(ROOT/"install.py","install-quiet")
        self.assertIn(version,invoke(ROOT/"install.py","verify"))
        self.assertIn("key required",json.loads(invoke(app,"status"))["answer"])
        self.assertIn("answer",json.loads(invoke(app,"diagnose")))
        for action in ("setup","run"):
            self.assertIn("desktop",json.loads(invoke(app,action))["error"].lower())
        self.assertFalse((self.codex/"auth.json").exists())
        self.assertFalse((self.home/".codex").exists())


if __name__=="__main__":
    unittest.main()
