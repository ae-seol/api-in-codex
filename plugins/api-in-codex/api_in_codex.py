"""Launch the local settings or the official app. No prompt hooks."""
from __future__ import annotations

import json
from pathlib import Path
import queue
import subprocess
import sys
import threading

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import ledger as L
import desktop
import platform_support as host
import updater
import native
import projects
import handoff


def project_path(value):
    path=projects.local_root(value) if isinstance(value,str) else None
    if not path:
        raise L.PluginError("Select an available project folder.")
    return Path(path)


def settings(chats=False,projects=False):
    if not (host.WINDOWS or host.MAC):
        raise L.PluginError("Use a Windows or Mac desktop.")
    import web_settings
    return web_settings.launch(chats=chats,projects=projects)


def launch(project,profile="API",thread=None,*,auto=False):
    if not (host.WINDOWS or host.MAC):
        raise L.PluginError("Use a Windows or Mac desktop.")
    request={"action":"open","profile":profile,"id":thread,"auto":auto is True and host.WINDOWS}
    child=subprocess.Popen([sys.executable,"-I","-B","-X","utf8",str(ROOT/"native.py")],
                           cwd=project,env=desktop.window_env(desktop.HOME),
                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,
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
    result=json.loads(line)
    tid=result.pop("returnThread",None)
    if tid and not result.get("error") and auto and profile=="API" and not thread and host.WINDOWS:
        handoff.watch(project,tid)
    return result


def preferences(data):
    action=data.get("action")
    if action=="resolve-link":
        return projects.resolve_link(data.get("link"))
    if action=="projects":
        return {"projects":projects.choices(native.PROFILE)}
    if action=="folder":
        return {"path":str(project_path(data.get("project")))}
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
        return launch(project,auto=data.get("auto",True) is True)
    if action in ("save","forget"):
        L.preferences(data)
    elif action!="read":
        raise L.PluginError("Unsupported action.")
    return dict(L.state(),speedNotice=native.status()["speedNotice"])


def main(op):
    if op=="diagnose":
        return projects.diagnose(native.PROFILE,project_path(str(Path.cwd())))
    if op=="status":
        result={"answer":"API in Codex · "+("key saved" if L.state()["ready"] else "key required")}
        result.update(native.status())
        return result
    if op=="update":
        return updater.update()
    if op=="preferences":
        return preferences(json.loads(sys.stdin.buffer.read(16384).decode("utf-8-sig")))
    if op in ("run","window"):
        if not L.state()["ready"]:
            return settings()
        return launch(project_path(str(Path.cwd())),auto=True)
    if op in ("connect","setup","settings","chats","projects"):
        return settings(op=="chats",projects=op=="projects")
    if op=="hook":
        return {}
    return {"answer":"@API in Codex · settings | run | chats | status | diagnose"}


if __name__=="__main__":
    try:
        result=main(sys.argv[1] if len(sys.argv)==2 else "help")
    except L.PluginError as exc:
        result={"error":str(exc)}
    except Exception:
        result={"error":"Could not complete this local action."}
    print(json.dumps(result,ensure_ascii=False))
