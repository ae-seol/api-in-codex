"""Return opted-in API chats on Windows window close or macOS app quit."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import handoff
import ledger as L
import platform_support as host
import projects


def visible(pid):
    """Match the app's own windows without reading their titles or contents."""
    user=ct.windll.user32
    visitor=ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    user.EnumWindows.argtypes=[visitor,wt.LPARAM]
    user.GetWindowThreadProcessId.argtypes=[wt.HWND,ct.POINTER(wt.DWORD)]
    user.IsWindowVisible.argtypes=[wt.HWND]
    user.GetWindow.argtypes=[wt.HWND,wt.UINT]
    user.GetWindow.restype=wt.HWND
    user.GetClassNameW.argtypes=[wt.HWND,wt.LPWSTR,ct.c_int]
    found=False

    @visitor
    def inspect(hwnd,_):
        nonlocal found
        owner=wt.DWORD()
        user.GetWindowThreadProcessId(hwnd,ct.byref(owner))
        if owner.value==pid and user.IsWindowVisible(hwnd) and not user.GetWindow(hwnd,4):  # GW_OWNER
            # Windows can keep these two unowned input indicators visible even
            # after the last real desktop window is closed. Unknown classes count.
            kind=ct.create_unicode_buffer(128)
            if (user.GetClassNameW(hwnd,kind,len(kind))
                    and kind.value in ("UAC_InputIndicatorOverlayWnd","UAC Input Indicator")):
                return True
            found=True
        return not found

    if not user.EnumWindows(inspect,0) and not found:
        raise ct.WinError()
    return found


def quit_desktop(process):
    """Ask Windows to close only the isolated child. Never force a shutdown."""
    import _winapi as win
    if (process.poll() is not None or not isinstance(process.args,list)
            or "--user-data-dir="+str(handoff.native.UI) not in process.args):
        return False

    class Target(ct.Structure):
        _fields_=[("pid",wt.DWORD),("started",wt.FILETIME)]

    # Restart Manager identifies one process by PID *and creation time*. Never
    # register a shared executable path, a service, or a PID from status.json.
    kernel=ct.WinDLL("kernel32",use_last_error=True)
    handle=win.OpenProcess(win.SYNCHRONIZE|0x1000,False,process.pid)
    try:
        image=ct.create_unicode_buffer(32768)
        size=wt.DWORD(len(image))
        target=Target(process.pid)
        # The Store path may be a junction to a different installation drive.
        app=host.windows_app()
        if (not app or not kernel.QueryFullProcessImageNameW(wt.HANDLE(handle),0,image,ct.byref(size))
                or not Path(image.value).samefile(app)
                or not kernel.GetProcessTimes(wt.HANDLE(handle),ct.byref(target.started),
                                              *(ct.byref(wt.FILETIME()) for _ in range(3)))):
            return False
        rm=ct.WinDLL("rstrtmgr")
        session=wt.DWORD()
        if rm.RmStartSession(ct.byref(session),0,ct.create_unicode_buffer(33)):
            return False
        try:
            if rm.RmRegisterResources(session,0,None,1,ct.byref(target),0,None):
                return False
            if visible(process.pid) or process.poll() is not None:
                return False
            return rm.RmShutdown(session,0,None)==0
        finally:
            rm.RmEndSession(session)
    finally:
        win.CloseHandle(handle)


def wait_windows(process,server,status):
    """Keep the bridge alive while a window is open or a response is streaming."""
    seen=False
    hidden=None
    # At startup the app can replace a splash window with the actual workspace.
    ready=time.monotonic()+6
    while process.poll() is None:
        try:
            shown=visible(process.pid)
        except OSError:
            shown=None
        if shown:
            seen=True
        if shown is not False or not seen or server.running:
            hidden=None
        elif hidden is None:
            hidden=time.monotonic()
        elif time.monotonic()>=max(ready,hidden+1.5):
            with server.lock:
                if server.running:
                    hidden=None
                    continue
                server.stopping.set()
                status.update(state="closing")
                handoff.native.report(status)
            try:
                if quit_desktop(process):
                    process.wait(timeout=4)
            except (OSError,subprocess.TimeoutExpired):
                pass
            if process.poll() is not None:
                break
            # If the app vetoes shutdown, keep serving it. Return opted-in
            # history once and let the user quit the remaining tray instance.
            with server.lock:
                server.stopping.clear()
                status.update(state="running")
                handoff.native.report(status)
            try:
                if not visible(process.pid):
                    status["trayOpen"]=True
                    finish_session(status,hidden)
            except OSError:
                pass
            seen=False
            hidden=None
        try:
            process.wait(timeout=.25)
        except subprocess.TimeoutExpired:
            pass
    return hidden if hidden is not None else time.monotonic()


def monitor(pid,exited):
    seen=visible(pid)
    hidden=0
    while not exited(2500):
        if visible(pid):
            seen=True
            hidden=0
        elif seen:
            hidden+=1
            if hidden>=4:
                break


def wait_closed(pid):
    # Keep the verified process handle throughout, even if the PID is later reused.
    import _winapi as win
    handle=win.OpenProcess(win.SYNCHRONIZE|0x1000,False,pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    try:
        query=ct.WinDLL("kernel32").QueryFullProcessImageNameW
        query.argtypes=[wt.HANDLE,wt.DWORD,wt.LPWSTR,ct.POINTER(wt.DWORD)]
        image=ct.create_unicode_buffer(32768)
        size=wt.DWORD(len(image))
        if not query(handle,0,image,ct.byref(size)) or Path(image.value).name.casefold()!="chatgpt.exe":
            return False
        monitor(pid,lambda ms:win.WaitForSingleObject(handle,ms)==win.WAIT_OBJECT_0)
        return True
    finally:
        win.CloseHandle(handle)


def return_chat(project,tid,stats=None):
    retryable=("Wait for the chat","The conversation is changing","Another transfer")
    for attempt in range(12):
        try:
            result=handoff.transfer(project,"API",tid,automatic=True)
            if stats is not None and result.get("profile")=="Codex":
                stats["returned"]+=1
            return 0
        except L.PluginError as exc:
            if attempt==11 or not str(exc).startswith(retryable):
                return 1
            time.sleep(5)


def after_quit(session,stats=None):
    """Process only markers armed for the exact desktop instance that exited."""
    if not isinstance(session,str) or len(session)!=32:
        return 0
    failed=0
    for marker in (handoff.native.BASE/"handoffs").glob("*/API/*.json"):
        try:
            if marker.resolve()!=marker or marker.is_symlink() or not L.THREAD.fullmatch(marker.stem):
                continue
            record=json.loads(marker.read_bytes())
            if not isinstance(record,dict) or record.get("quitSession")!=session or record.get("auto") is not True:
                continue
            project=projects.local_root(record.get("quitRoot"))
            if not project or handoff.folder(project,"API")!=marker.parent:
                failed+=1
                continue
            failed+=return_chat(Path(project),marker.stem,stats)
            handoff.disarm(project,marker.stem)
        except (OSError,KeyError,TypeError,ValueError,L.PluginError):
            failed+=1
    return failed


def finish_session(status,started):
    stats={"returned":0}
    failed=after_quit(status["quitSession"],stats)
    status.update(returnFailures=failed,returned=stats["returned"],
                  closeMs=round((time.monotonic()-started)*1000))
    handoff.native.report(status)


def main():
    tid=handoff.check_id(os.environ["API_IN_CODEX_WATCH"])
    pid=int(os.environ["API_IN_CODEX_PID"])
    project=projects.local_root(os.environ["API_IN_CODEX_PROJECT"])
    if not host.WINDOWS or not project or not 0<pid<=0xffffffff:
        return 1
    L.HOME.mkdir(parents=True,exist_ok=True)
    lock=L.HOME/("return-"+tid.replace("-","")+".lock")
    # Match the old watcher's lock name and release the file on final handle close.
    with os.fdopen(os.open(lock,os.O_CREAT|os.O_RDWR|os.O_TEMPORARY),"r+b") as single:
        try:
            host.lock_file(single)
        except (BlockingIOError,PermissionError):
            return 0  # msvcrt.locking reports EACCES when another watcher owns this chat.
        if not wait_closed(pid):
            return 1
        return return_chat(Path(project),tid)


if __name__=="__main__":
    try:
        sys.exit(main())
    except (KeyError,ValueError,OSError,L.PluginError):
        sys.exit(1)
