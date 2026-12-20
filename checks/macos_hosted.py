"""Real Mac integration checks for an isolated, ephemeral GitHub-hosted VM only."""
import io
import ctypes as ct
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from unittest.mock import patch


def check_keychain(api):
    """Only exercise the disposable keychain created by this hosted job."""
    path=Path.home()/"Library/Keychains/test.keychain-db"
    def check(label,code):
        if code:
            raise RuntimeError(f"{label} returned OSStatus {code}")
    ref,opened=ct.c_void_p(),ct.c_void_p()
    status=ct.c_uint32()
    buf=ct.create_string_buffer(4096)
    size=ct.c_uint32(len(buf))
    # Launch agents can start without a default login keychain. Configure the test
    # chain inside this process and confirm its identity before touching any item.
    check("Open",api.SecKeychainOpen(os.fsencode(path),ct.byref(opened)))
    check("Unlock",api.SecKeychainUnlock(opened,7,b"fixture",True))
    check("SetDefault",api.SecKeychainSetDefault(opened))
    check("CopyDefault",api.SecKeychainCopyDefault(ct.byref(ref)))
    check("GetPath",api.SecKeychainGetPath(ref,ct.byref(size),buf))
    assert path.samefile(os.fsdecode(buf.value))
    check("GetStatus",api.SecKeychainGetStatus(ref,ct.byref(status)))
    assert status.value & 1
    print(f"::notice::Temporary default keychain status {status.value}")
    signer=subprocess.run(["/usr/bin/codesign","-dv","--verbose=4",str(Path(sys.executable).resolve())],
                          capture_output=True,text=True)
    team=next((line for line in signer.stderr.splitlines() if line.startswith("TeamIdentifier=")),"unsigned")
    print("::notice::Test Python signing identity · "+team)


def main(action):
    if (sys.platform!="darwin" or os.getenv("RUNNER_ENVIRONMENT")!="github-hosted"
            or os.getenv("GITHUB_ACTIONS")!="true" or not Path.home().name.startswith("aic-ci-")):
        raise SystemExit("This check only runs in the disposable CI home on macOS.")
    plugin=Path(os.environ["TEST_PLUGIN"]).resolve()
    assert plugin.is_relative_to(Path.home()/".codex/plugins/cache")
    sys.path.insert(0,str(plugin))
    import desktop as d
    import keybox
    import handoff
    import ledger as L
    import native as n
    assert d.HOME==Path.home()/".codex"
    if action in ("store","read"):
        # In CI, fail with OSStatus instead of waiting for a Keychain dialog.
        allowed=keybox._security().SecKeychainSetUserInteractionAllowed
        allowed.argtypes=[ct.c_ubyte]
        allowed.restype=ct.c_int32
        assert allowed(0)==0
        check_keychain(keybox._security())
        print("::notice::Security.framework ready for "+action)
    if action=="store":
        assert not L.state()["ready"]
        keybox.sodium()
        print("::notice::Verified native encryption runtime")
        key="sk-proj-"+secrets.token_hex(20)
        L.preferences(dict(action="save",revision=0,key=key))
        with L.db() as db:
            record=L.get(db,"key")
            assert record.startswith(keybox._KEYCHAIN_V1) and key.encode() not in record
        assert not (Path.home()/".config/api-in-codex/local.wrap").exists()
        (Path.home()/"check").write_text(L.digest(key))
        print("::notice::Synthetic credential saved with Keychain and libsodium")
    elif action=="read":
        key=L.begin("test",L.state()["revision"])
        assert secrets.compare_digest(L.digest(key),(Path.home()/"check").read_text())
        L.finish("test","done")
        L.preferences(dict(action="forget",revision=L.state()["revision"]))
        assert not L.state()["ready"]
        print("::notice::New process decrypted the fixture and removed it")
    elif action=="window":
        app=n.installed_app()
        assert app.is_relative_to(Path.home()/"Applications")
        with patch("os.get_exec_path",return_value=[]):
            cli=d.codex_executable()
            assert cli.is_relative_to(app.parents[1])
            subprocess.run([str(cli),"--version"],check=True)
        print("::notice::Verified signed desktop app and its CLI",flush=True)
        project=Path.home()/"Project & sample"
        project.mkdir()
        os.chdir(project)
        # Keep the real app, model catalog, profile and launcher. Disable inference.
        launched=[]
        selected=[]
        start=subprocess.Popen
        def child(args,**options):
            if args[0]==str(app):
                # Inspect the plugin's initial workspace before the app imports it.
                state=json.loads((n.PROFILE/".codex-global-state.json").read_bytes())
                pid,=state["project-order"]
                assert Path(state["local-projects"][pid]["rootPaths"][0]).samefile(project)
                print("::notice::Selected workspace is present on first launch")
            proc=start(args,**options)
            if args[0]==str(app):
                launched.append(proc)
                tid=handoff.check_id(args[-1].removeprefix("codex://threads/"))
                assert args==n.arguments(app,project,tid)
                selected.append(tid)
                assert options["env"]["CODEX_HOME"]==str(n.PROFILE)
                assert options["env"]["CODEX_ELECTRON_USER_DATA_PATH"]==str(n.UI)
            return proc
        def blocked(*args):
            raise L.PluginError("Inference disabled in CI.")
        def observe(**result):
            assert len(launched)==1 and "error" not in result
            print("::notice::Official app process running")
            proc=launched[0]
            try:
                status=json.loads((n.BASE/"status.json").read_bytes())
                assert proc.pid==status["pid"] and status["provider"]==n.PROVIDER
                assert selected==[result["returnThread"]]
                handoff.watch(project,selected[0])
                probe=Path(os.environ["RUNNER_TEMP"])/"check-window"
                subprocess.run([str(probe),str(proc.pid)],timeout=50,check=True)
                assert proc.poll() is None and any(n.UI.iterdir())
                assert (n.PROFILE/"config.toml").is_file()
                print("::notice::Verified isolated app process, user data and window",flush=True)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(12)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        command=io.TextIOWrapper(io.BytesIO(b'{"action":"open","profile":"API","auto":true}\n'))
        with patch.object(L,"state",return_value={"ready":True}),patch.object(d.Server,"client",blocked),\
                patch.object(subprocess,"Popen",child),patch.object(sys,"stdin",command),\
                patch.object(n,"send_result",observe):
            n.run()
        status=json.loads((n.BASE/"status.json").read_bytes())
        assert len(launched)==1 and status["state"]=="closed" and status["returnFailures"]==0
        marker=handoff.folder(project,"API")/(selected[0]+".json")
        assert not json.loads(marker.read_bytes())["auto"]
        assert not list(handoff.folder(project,"Codex").glob("*.json"))
        print("::notice::App quit handled without returning an empty chat")
        assert not (d.HOME/"auth.json").exists()
    else:
        raise ValueError("Unknown CI check")


if __name__=="__main__":
    try:
        main(sys.argv[1])
    except Exception as exc:
        import traceback
        line=traceback.extract_tb(exc.__traceback__)[-1]
        detail=str(exc) if type(exc).__name__=="PluginError" or "returned OSStatus" in str(exc) else type(exc).__name__
        print(f"::error::{Path(line.filename).name} at {line.lineno} · {detail}")
        raise
