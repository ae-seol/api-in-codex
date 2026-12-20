"""Exercise return on close with temporary markers and a disposable process only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import handoff as h
import return_watch as w

TID="00000000-1111-2222-3333-444444444444"


class Tests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(w.L,"HOME",self.root/"locks"))
        self.enterContext(patch.object(h.d,"HOME",self.root/"regular"))
        self.enterContext(patch.object(h.native,"BASE",self.root/"api"))
        self.enterContext(patch.object(w.host,"MAC",False))
        self.marker=h.folder(self.root,"API")/(TID+".json")
        self.marker.parent.mkdir(parents=True)
        self.marker.write_bytes(w.L.encode(dict(turn="initial",auto=False)))
        h.native.report(dict(state="running",pid=1234))

    def test_isolated_watcher(self):
        secrets={"OPENAI_API_KEY":"test","API_IN_CODEX_WINDOW_TOKEN":"test","OTHER_TOKEN":"test",
                 "PRIVATE_KEY":"test","OTHER_CREDENTIAL":"test"}
        with patch.dict(os.environ,secrets),patch.object(subprocess,"Popen") as child:
            h.watch(self.root,TID)
        args=child.call_args.args[0]
        self.assertEqual(args,[sys.executable,"-I","-B","-X","utf8",str(Path(w.__file__).resolve())])
        env=child.call_args.kwargs["env"]
        self.assertTrue(secrets.keys().isdisjoint(env))
        self.assertEqual(env["CODEX_HOME"],str(h.d.HOME))
        self.assertEqual(env["API_IN_CODEX_PROJECT"],str(self.root))
        self.assertEqual(env["API_IN_CODEX_PID"],"1234")
        self.assertEqual(env["API_IN_CODEX_WATCH"],TID)
        self.assertEqual(json.loads(self.marker.read_bytes()),dict(turn="initial",auto=True))

    def test_no_arm_on_failure(self):
        with patch.object(subprocess,"Popen",side_effect=OSError) as child:
            with self.assertRaises(w.L.PluginError):
                h.watch(self.root,TID)
            for pid in (True,0,-1,2**32):
                h.native.report(dict(state="running",pid=pid))
                with self.assertRaises(w.L.PluginError):
                    h.watch(self.root,TID)
            child.assert_called_once()
        self.assertFalse(json.loads(self.marker.read_bytes())["auto"])

    def test_mac_return_is_bound_to_instance_and_folder(self):
        session="a"*32
        with patch.object(w.host,"MAC",True),patch.object(subprocess,"Popen") as child,\
                patch.object(w,"return_chat",return_value=0) as bring_back:
            with self.assertRaises(w.L.PluginError):
                h.watch(self.root,TID)
            h.native.report(dict(state="running",pid=1234,provider=h.native.PROVIDER,quitSession=session))
            h.watch(self.root,TID)
            child.assert_not_called()
            self.assertEqual(w.after_quit("b"*32),0)
            bring_back.assert_not_called()
            record=json.loads(self.marker.read_bytes())
            self.marker.write_bytes(w.L.encode(dict(record,quitRoot=str(self.root.parent))))
            self.assertEqual(w.after_quit(session),1)
            bring_back.assert_not_called()
            self.marker.write_bytes(w.L.encode(record))
            self.assertEqual(w.after_quit(session),0)
            self.assertEqual(w.after_quit(session),0)
            bring_back.assert_called_once_with(self.root,TID,None)
            self.assertEqual(json.loads(self.marker.read_bytes()),dict(turn="initial",auto=False))
            h.watch(self.root,TID)
            h.disarm(self.root,TID)
            self.assertEqual(w.after_quit(session),0)
            bring_back.assert_called_once()

    def test_hidden_only_after_seen_and_resets(self):
        sequence=[False]*6+[True]+[False]*3+[True]+[False]*4
        exited=Mock(return_value=False)
        with patch.object(w,"visible",side_effect=sequence) as visible:
            w.monitor(1234,exited)
        self.assertEqual(visible.call_count,len(sequence))
        self.assertEqual(exited.call_count,len(sequence)-1)
        exited.assert_called_with(2500)

    def test_owner_waits_for_last_window_and_idle_bridge(self):
        proc=Mock(pid=1234)
        server=Mock(running=set(),lock=threading.Lock(),stopping=threading.Event())
        tick=0
        busy=True
        def wait(timeout):
            nonlocal tick,busy
            if not busy:
                return 0
            tick+=1
            if tick==47:server.running.add("request")
            if tick==59:server.running.clear()
            self.assertLess(tick,70)
            raise subprocess.TimeoutExpired("fixture",timeout)
        def close(child):
            nonlocal busy
            self.assertIs(child,proc)
            self.assertTrue(server.stopping.is_set())
            self.assertEqual(tick,65)
            busy=False
            return True
        proc.wait.side_effect=wait
        proc.poll.side_effect=lambda:None if busy else 0
        with patch.object(w.time,"monotonic",side_effect=lambda:tick/4),\
             patch.object(w,"visible",side_effect=lambda pid:tick in (27,28,33,38,42)),\
             patch.object(w,"quit_desktop",side_effect=close) as quit_app:
            self.assertEqual(w.wait_windows(proc,server,{}),59/4)
            quit_app.assert_called_once_with(proc)

    def test_refused_quit_leaves_bridge_usable(self):
        proc=Mock(pid=1234)
        server=Mock(running=set(),lock=threading.Lock(),stopping=threading.Event())
        proc.wait.side_effect=subprocess.TimeoutExpired("fixture",.25)
        proc.poll.side_effect=[None,None,None,None,0]
        status={}
        with patch.object(w.time,"monotonic",side_effect=[0,8,10,12]),\
             patch.object(w,"visible",side_effect=[True,False,False,False]),\
             patch.object(w,"quit_desktop",return_value=False),patch.object(w,"finish_session") as fallback:
            w.wait_windows(proc,server,status)
            fallback.assert_called_once_with(status,8)
        self.assertTrue(status["trayOpen"])
        self.assertFalse(server.stopping.is_set())
        proc.terminate.assert_not_called()
        proc.kill.assert_not_called()

    def test_windows_session_returns_without_a_second_process(self):
        session="f"*32
        status=dict(state="running",provider=h.native.PROVIDER,pid=1234,quitSession=session)
        h.native.report(status)
        # Keep the host's path syntax when exercising the same session on POSIX.
        with patch.object(subprocess,"Popen") as child,\
             patch.object(h,"transfer",return_value={"profile":"Codex"}) as transfer:
            h.watch(self.root,TID)
            child.assert_not_called()
            status["state"]="closed"
            w.finish_session(status,w.time.monotonic()-2)
            self.assertEqual(h.native.status()["returned"],1)
            self.assertGreaterEqual(h.native.status()["closeMs"],2000)
            self.assertEqual(w.after_quit(session),0)
            transfer.assert_called_once_with(self.root,"API",TID,automatic=True)

    def test_only_matching_visible_unowned_window(self):
        # Fake user32 callbacks avoid opening or enumerating desktop windows.
        user=Mock()
        pids={1:999,2:1234,3:1234,4:1234}
        def identify(hwnd,output):
            output._obj.value=pids[hwnd]
        user.GetWindowThreadProcessId.side_effect=identify
        user.IsWindowVisible.side_effect=lambda hwnd:hwnd!=2
        user.GetWindow.side_effect=lambda hwnd,relation:hwnd==3
        user.EnumWindows.side_effect=lambda visitor,data:all(visitor(n,data) for n in pids)
        with patch.object(w.ct,"windll",create=True,user32=user),\
                patch.object(w.ct,"WINFUNCTYPE",w.ct.CFUNCTYPE,create=True):
            self.assertTrue(w.visible(1234))
            del pids[4]
            self.assertFalse(w.visible(1234))

    def test_input_indicator_is_not_a_chat_window(self):
        user=Mock()
        classes=["UAC_InputIndicatorOverlayWnd","UAC Input Indicator"]
        def identify(hwnd,output):
            output._obj.value=1234
        def kind(hwnd,buf,size):
            buf.value=classes[hwnd-1]
            return len(buf.value)
        user.GetWindowThreadProcessId.side_effect=identify
        user.GetClassNameW.side_effect=kind
        user.IsWindowVisible.return_value=True
        user.GetWindow.return_value=0
        user.EnumWindows.side_effect=lambda visitor,data:all(visitor(h+1,data) for h in range(len(classes)))
        with patch.object(w.ct,"windll",create=True,user32=user),\
                patch.object(w.ct,"WINFUNCTYPE",w.ct.CFUNCTYPE,create=True):
            self.assertFalse(w.visible(1234))
            classes.append("Chrome_WidgetWin_1")
            self.assertTrue(w.visible(1234))
            classes[-1]=""  # A failed class query must not trigger a premature return.
            self.assertTrue(w.visible(1234))

    def test_exit_before_window(self):
        with patch.object(w,"visible",return_value=False) as visible:
            w.monitor(1234,lambda ms:True)
        visible.assert_called_once_with(1234)

    def test_retry_only_transient_failures(self):
        delay=self.enterContext(patch.object(w.time,"sleep"))
        busy=w.L.PluginError("Wait for the chat to finish before continuing.")
        with patch.object(h,"transfer",side_effect=[busy,{}]) as transfer:
            self.assertEqual(w.return_chat(self.root,TID),0)
            transfer.assert_called_with(self.root,"API",TID,automatic=True)
            delay.assert_called_once_with(5)
        with patch.object(h,"transfer",side_effect=busy) as transfer:
            self.assertEqual(w.return_chat(self.root,TID),1)
            self.assertEqual(transfer.call_count,12)
        with patch.object(h,"transfer",side_effect=w.L.PluginError("Invalid chat.")) as transfer:
            self.assertEqual(w.return_chat(self.root,TID),1)
            transfer.assert_called_once()

    @unittest.skipUnless(w.host.WINDOWS,"Win32 process and lock")
    def test_duplicate_watcher(self):
        env=dict(API_IN_CODEX_WATCH=TID,API_IN_CODEX_PID="1234",API_IN_CODEX_PROJECT=str(self.root))
        with patch.dict(os.environ,env),patch.object(w,"wait_closed") as wait,patch.object(h,"transfer") as transfer:
            def second_watcher(pid):
                wait.side_effect=AssertionError("duplicate watcher")
                self.assertEqual(w.main(),0)
                return True
            wait.side_effect=second_watcher
            self.assertEqual(w.main(),0)
            wait.assert_called_once_with(1234)
            transfer.assert_called_once_with(self.root,"API",TID,automatic=True)
        self.assertFalse(list(w.L.HOME.glob("return-*.lock")))

    @unittest.skipUnless(w.host.WINDOWS,"Win32 process")
    def test_disposable_process_identity_and_exit(self):
        env=h.d.window_env(h.d.HOME)
        env.update(LOCALAPPDATA=str(self.root),USERPROFILE=str(self.root),APPDATA=str(self.root))
        with subprocess.Popen([sys.executable,"-I","-B","-c","import sys; sys.stdin.read()"],
                              env=env,stdin=subprocess.PIPE,creationflags=w.host.NO_WINDOW) as child:
            self.assertFalse(w.wait_closed(child.pid))
            self.assertIsNone(child.poll())
            # Simulate the image name and release our dummy on the first visibility check.
            kernel=Mock()
            def image_name(handle,flags,buffer,size):
                buffer.value=r"C:\fixture\ChatGPT.exe"
                return True
            kernel.QueryFullProcessImageNameW.side_effect=image_name
            def release(pid):
                child.stdin.close()
                return False
            with patch.object(w.ct,"WinDLL",return_value=kernel),patch.object(w,"visible",side_effect=release):
                self.assertTrue(w.wait_closed(child.pid))
            self.assertEqual(child.wait(timeout=5),0)


if __name__=="__main__":
    unittest.main()
