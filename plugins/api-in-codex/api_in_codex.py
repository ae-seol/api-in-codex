"""Explicit launcher and opt-in remote commands. No prompt hooks."""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import ledger as L
import platform_support as host
import updater
import native
import projects
import handoff
import remote


def project_path(value):
    path=projects.local_root(value) if isinstance(value,str) else None
    if not path:
        raise L.PluginError("Select an available project folder.")
    return Path(path)


def settings(chats=False):
    if not (host.WINDOWS or host.MAC):
        raise L.PluginError("Use a Windows or Mac desktop.")
    args=([str(ROOT/"API in Codex.exe")] if host.WINDOWS else
          [sys.executable,"-I","-B","-X","utf8",str(ROOT/"mac_settings.py")])
    env=dict(os.environ,API_IN_CODEX_PROJECT=str(Path.cwd()))
    child=subprocess.Popen(args+(["--chats"] if chats else []),cwd=ROOT,env=env,
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           creationflags=host.NO_WINDOW)
    try:
        if child.wait(.7):
            raise L.PluginError("Could not open API in Codex.")
    except subprocess.TimeoutExpired:
        pass
    return {"answer":"API · project chats opened" if chats else "API · settings opened"}


def launch(project,profile="API",thread=None):
    if not (host.WINDOWS or host.MAC):
        raise L.PluginError("Use a Windows or Mac desktop.")
    request={"action":"open","profile":profile,"id":thread}
    child=subprocess.Popen([sys.executable,"-I","-B","-X","utf8",str(ROOT/"native.py")],
                           cwd=project,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL,creationflags=host.NO_WINDOW)
    child.stdin.write(L.encode(request)+b"\n")
    child.stdin.close()
    reply=queue.Queue()
    threading.Thread(target=lambda: reply.put(child.stdout.readline(4096)),daemon=True).start()
    try:
        line=reply.get(timeout=65)
    except queue.Empty:
        raise L.PluginError("Desktop startup is taking longer than expected. Check the app.") from None
    child.stdout.close()
    if not line:
        raise L.PluginError("Could not start the API profile.")
    return json.loads(line)


def preferences(data):
    action=data.get("action")
    if action=="device-setup":
        return remote.device_setup(data.get("ref"),data.get("waiting"))
    if action=="resolve-link":
        return remote.resolve_link(data.get("link"))
    if action=="remote-chats":
        return {"chats":remote.chats(data.get("ref"))}
    if action=="linked-project":
        import bridge
        path=bridge.prepare(data.get("ref"),data.get("id"),data.get("automatic") is True)
        return launch(path)
    if action=="remote-open":
        return remote.launch(data.get("ref"),data.get("id"),data.get("intent"),
                             separate=data.get("separate",True) is not False,pasted=data.get("link"),
                             reply=data.get("reply"),check=data.get("check") is True,
                             activate=data.get("activate") is True,invitation=data.get("invitation"),
                             speed=data.get("speed"))
    if action=="projects":
        return {"projects":projects.choices(native.PROFILE)}
    if action=="folder":
        return {"path":str(project_path(data.get("project")))}
    if action=="devices":
        # The signed-in desktop owns pairing and host selection. No project API key is needed.
        return native.open_devices(data.get("ref"))
    if action in ("branch","return"):
        project=project_path(data.get("project"))
        label=data.get("profile")
        if action=="return" and label!="API":
            raise L.PluginError("Select an API conversation.")
        if action=="branch" and label=="Codex" and not L.state()["ready"]:
            raise L.PluginError("Save your project key first.")
        fork=handoff.transfer(project,label,data.get("id"),automatic=action=="return")
        if action=="return":
            return fork
        launched=launch(project,fork["profile"],fork["id"])
        if fork["profile"]=="API" and not launched.get("error"):
            if host.WINDOWS and data.get("auto",True) is True:
                handoff.watch(project,fork["id"])
            else:
                handoff.disarm(project,fork["id"])
        return launched
    if action in ("run","chats","open"):
        project=project_path(data.get("project"))
        if action=="chats":
            warnings=[]
            rows=projects.chats(native.PROFILE,project,rescan=data.get("rescan") is True,
                                unassigned=data.get("unassigned") is True,warnings=warnings)
            return {"chats":rows,"notice":" ".join(warnings)}
        if action=="open":
            if not data.get("id") or data.get("profile") not in ("Codex","API"):
                raise L.PluginError("Select a project chat.")
            return launch(project,data["profile"],data["id"])
        return launch(project)
    if action in ("save","forget"):
        L.preferences(data)
    elif action!="read":
        raise L.PluginError("Unsupported action.")
    return dict(L.state(),speedNotice=native.status()["speedNotice"])


def main(op):
    if op=="paired-status":
        import bridge
        return bridge.status()
    if op=="share":
        import device_keys
        return device_keys.terminal_share()
    if op.startswith("remote-"):
        import server_run
        return server_run.command(op)
    if op=="diagnose":
        return projects.diagnose(native.PROFILE,project_path(str(Path.cwd())))
    if op=="receipts":
        import visible
        return visible.receipts()
    if op=="status":
        if not (host.WINDOWS or host.MAC):
            import server_run
            return server_run.command("remote-status")
        result={"answer":"API in Codex · "+("key saved" if L.state()["ready"] else "key required")}
        result.update(native.status())
        return result
    if op=="update":
        return updater.update()
    if op=="preferences":
        return preferences(json.loads(sys.stdin.buffer.read(16384).decode("utf-8-sig")))
    if not (host.WINDOWS or host.MAC) and op in ("run","window","connect","setup","settings","chats"):
        import server_run
        return server_run.command("remote-settings")
    if op in ("run","window"):
        if not L.state()["ready"]:
            return settings()
        return launch(project_path(str(Path.cwd())))
    if op in ("connect","setup","settings","chats"):
        return settings(op=="chats")
    if op=="hook":
        return {}
    return {"answer":"@API in Codex · settings | run | chats | status | diagnose"}


if __name__=="__main__":
    try:
        if sys.argv[1:]==["remote-tool"]:
            import tool_jobs
            print(tool_jobs.receive(),flush=True)
            sys.exit(0)
        if sys.argv[1:]==["paired-tools"]:
            import paired_tools
            paired_tools.serve()
            sys.exit(0)
        result=main(sys.argv[1] if len(sys.argv)==2 else "help")
    except L.PluginError as exc:
        result={"error":str(exc)}
    except Exception:
        result={"error":"Could not complete this local action."}
    if sys.argv[1:]==["paired-tools"]:
        sys.exit(1)
    print(json.dumps(result,ensure_ascii=False))
