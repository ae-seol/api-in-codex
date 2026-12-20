"""Return opted-in API chats on Windows window close or macOS app quit."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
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


def return_chat(project,tid):
    retryable=("Wait for the chat","The conversation is changing","Another transfer")
    for attempt in range(12):
        try:
            handoff.transfer(project,"API",tid,automatic=True)
            return 0
        except L.PluginError as exc:
            if attempt==11 or not str(exc).startswith(retryable):
                return 1
            time.sleep(5)


def after_quit(session):
    """Process only markers armed for the exact Mac app instance that exited."""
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
            failed+=return_chat(Path(project),marker.stem)
            handoff.disarm(project,marker.stem)
        except (OSError,KeyError,TypeError,ValueError,L.PluginError):
            failed+=1
    return failed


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
