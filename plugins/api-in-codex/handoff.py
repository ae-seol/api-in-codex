"""Single-chat handoffs. Copy the required lineage, never rewrite an existing rollout."""
from __future__ import annotations

from pathlib import Path
import os
import json
import shutil
import subprocess
import uuid

import desktop as d
import ledger as L
import native
import platform_support as host
import projects

Client=projects.ProjectClient


def check_id(value):
    if not isinstance(value,str) or not L.THREAD.fullmatch(value):
        raise L.PluginError("Invalid chat identifier.")
    return value


def folder(project,label):
    return native.BASE/"handoffs"/L.digest(projects.norm(project))/label


def unlisted(app,project,label,known):
    directory=folder(project,label)
    if not directory.is_dir():
        return []
    extra=[]
    for marker in directory.glob("*.json"):
        tid=marker.stem
        if tid in known or not L.THREAD.fullmatch(tid):
            continue
        try:
            row=app.call("thread/read",dict(threadId=tid,includeTurns=False))["thread"]
            path=row.get("path","")
            workspace=projects.norm(row.get("cwd",""))
            saved=json.loads(marker.read_bytes())
            expected=saved.get("workspace",L.digest(projects.norm(project)))
            fresh=(label=="API" and saved.get("parent",False) is None and
                   row.get("modelProvider")==native.PROVIDER and not row.get("forkedFromId"))
            if (row.get("id")==tid and L.digest(workspace)==expected
                    and (row.get("forkedFromId") or fresh) and "archived_sessions" not in Path(path).parts):
                extra.append(row)
        except (L.PluginError,TypeError,KeyError,OSError,ValueError,AttributeError):
            continue
    return extra


def locate(home,thread):
    tid=check_id(thread["id"])
    source=Path(os.path.normpath((thread.get("path") or "").removeprefix("\\\\?\\")))
    root=home/"sessions"
    if (not source.is_absolute() or not source.is_relative_to(root)
            or not source.name.endswith("-"+tid+".jsonl") or not source.name.startswith("rollout-")
            or source.parent.resolve()!=source.parent or root.resolve()!=root):
        raise L.PluginError("Only local Codex conversations can be continued.")
    if not source.is_file():
        source=source.with_name(source.name+".zst")
    if source.is_symlink() or not source.is_file() or source.resolve()!=source:
        raise L.PluginError("The local conversation file is unavailable.")
    return source


def copy_log(source,home,dest):
    """Atomically publish an immutable snapshot, without hard links or write sharing."""
    if home.resolve()==dest.resolve() or dest.resolve()!=dest:
        raise L.PluginError("Profiles must be separate.")
    relative=source.relative_to(home/"sessions")
    target=dest/"sessions"/relative
    if target.parent.resolve()!=target.parent or not target.is_relative_to(dest/"sessions"):
        raise L.PluginError("Unsafe chat location.")
    target.parent.mkdir(parents=True,exist_ok=True)
    regular=target.with_suffix("") if target.suffix==".zst" else target
    zipped=regular.with_name(regular.name+".zst")
    if regular.exists() or zipped.exists():
        if not target.is_file() or target.is_symlink():
            raise L.PluginError("Chat snapshot changed. Open the existing copy.")
        with source.open("rb") as a,target.open("rb") as b:
            for chunk in iter(lambda:a.read(1024*1024),b""):
                if b.read(len(chunk))!=chunk:
                    raise L.PluginError("A different snapshot exists. Fork the latest chat and select that fork.")
        return
    before=source.stat()
    if shutil.disk_usage(dest).free < before.st_size+16*1024*1024:
        raise L.PluginError("Not enough space for this conversation.")
    temp=target.with_name("copy-"+uuid.uuid4().hex+".tmp")
    try:
        with source.open("rb") as a,temp.open("xb") as b:
            shutil.copyfileobj(a,b,length=1024*1024)
            b.flush()
            os.fsync(b.fileno())
        after=source.stat()
        if (before.st_size!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns
                or temp.stat().st_size!=before.st_size):
            raise L.PluginError("The conversation is changing. Wait for this turn to finish.")
        if target.exists():
            raise L.PluginError("Another handoff is in progress.")
        # Windows rename fails on an existing file. POSIX rename would replace
        # it, so publish the staged copy with an exclusive link there.
        if os.name=="nt":
            temp.rename(target)
        else:
            os.link(temp,target)
    finally:
        temp.unlink(missing_ok=True)


def last(app,tid,*,allow_empty=False):
    turns=app.call("thread/turns/list",dict(threadId=tid,limit=1,sortDirection="desc",itemsView="notLoaded"))["data"]
    if not turns and allow_empty:
        return None
    if not turns or turns[0]["status"]=="inProgress":
        raise L.PluginError("Wait for the chat to finish before continuing.")
    return turns[0]["id"]


def listed_return(app,tid,project_id):
    """Check the ordinary Codex list, without the plugin's marker fallback."""
    filters=dict(includedThreadIds=[tid],archived=False,sourceKinds=projects.SOURCES,useStateDbOnly=True)
    if project_id:
        filters["projectId"]=project_id
    return any(t["id"]==tid for t in app.list("thread/list",**filters))


def verify_return(project,tid):
    # Reopen the index after the writer exits, as a second desktop client would.
    with Client(d.HOME) as app:
        project_id=projects.project_id(app,project)
        if not listed_return(app,tid,project_id):
            list(app.list("thread/list",useStateDbOnly=False,modelProviders=[]))
            if not listed_return(app,tid,project_id):
                raise L.PluginError("Copy saved. Open it from Copy & Fork by double-clicking the Codex chat.")


def transfer(project,label,tid,automatic=False):
    """No turn/start, no inference and no edits to the source. Always produce a separate fork."""
    check_id(tid)
    if label not in ("Codex","API"):
        raise L.PluginError("Select a local chat.")
    native.prepare()
    target="API" if label=="Codex" else "Codex"
    src,dst=(d.HOME,native.PROFILE) if target=="API" else (native.PROFILE,d.HOME)
    if target=="API" and not (dst/"config.toml").is_file():
        native.prepare_fork()
    if not (dst/"config.toml").is_file():
        raise L.PluginError("Choose Run to set up the API window first.")
    with (native.BASE/"transfer.lock").open("a+b") as lock:
        try:
            host.lock_file(lock)
        except OSError:
            raise L.PluginError("Another transfer is in progress.") from None
        selected=projects.check_chat(native.PROFILE,project,label,tid)
        workspace=projects.local_root(selected["folder"])
        if not workspace:
            raise L.PluginError("This chat's folder is unavailable. Restore the folder before continuing.")
        with Client(src) as read:
            lineage=[]
            here=tid
            while here:
                if len(lineage)>=32 or here in {r["id"] for r in lineage}:
                    raise L.PluginError("Unsupported chat lineage.")
                row=read.call("thread/read",dict(threadId=check_id(here),includeTurns=False))["thread"]
                if row["id"]!=here or projects.norm(row["cwd"])!=projects.norm(selected["folder"]):
                    raise L.PluginError("A parent belongs to a different project.")
                lineage.append(row)
                here=row.get("forkedFromId")
            turn=last(read,tid,allow_empty=automatic)
        if automatic:
            marker=folder(project,label)/(tid+".json")
            record=json.loads(marker.read_bytes())
            if (label!="API" or not record.get("auto") or not turn or record.get("turn")==turn
                    or record.get("workspace",L.digest(projects.norm(workspace)))!=L.digest(projects.norm(workspace))):
                return {"answer":"No pending changes."}
        directory=folder(project,target)
        directory.mkdir(parents=True,exist_ok=True)
        for previous in directory.glob("*.json"):
            record=json.loads(previous.read_bytes())
            if record["parent"]==tid and record["turn"]==turn:
                return {"profile":target,"id":check_id(previous.stem),"answer":"Opened the existing fork."}
        for row in reversed(lineage):
            copy_log(locate(src,row),src,dst)
        with Client(dst) as create:
            project_id=projects.project_id(create,project)
            # Most app servers can find a staged session by ID without rescanning
            # the user's whole history. Older versions need a discovery pass.
            try:
                staged=create.call("thread/read",dict(threadId=tid,includeTurns=False))["thread"]
            except L.PluginError:
                list(create.list("thread/list",modelProviders=[],useStateDbOnly=False))
            else:
                if staged.get("id")!=tid or projects.norm(staged["cwd"])!=projects.norm(workspace):
                    raise L.PluginError("Could not verify the staged conversation.")
            # On a fresh profile the paginated index can be empty until fork hydrates it.
            # Limit the fork to exactly the stable turn verified in the source profile.
            new=create.call("thread/fork",dict(threadId=tid,cwd=workspace,lastTurnId=turn,
                            excludeTurns=True,deferGoalContinuation=True))["thread"]
            fork=check_id(new["id"])
            if fork==tid or new.get("forkedFromId")!=tid or not Path(new["cwd"]).samefile(workspace):
                raise L.PluginError("Could not verify the fork.")
            if (new.get("modelProvider")==native.PROVIDER)!=(target=="API"):
                raise L.PluginError("The target profile uses a different provider.")
            inherited=last(create,fork)
            if inherited!=turn:
                raise L.PluginError("Could not verify the last inherited turn.")
            if project_id and new.get("projectId")!=project_id:
                assigned=create.call("thread/metadata/update",dict(threadId=fork,projectId=project_id))["thread"]
                if assigned.get("id")!=fork or assigned.get("projectId")!=project_id:
                    raise L.PluginError("Could not verify the new branch's project.")
            name=(lineage[0].get("name") or "Continued chat")[:120]
            create.call("thread/name/set",dict(threadId=fork,name=name))
        native.atomic_write(directory/(fork+".json"),L.encode(dict(parent=tid,turn=turn,auto=False,
                            workspace=L.digest(projects.norm(workspace)))))
        if automatic and host.desktop_cli():
            verify_return(project,fork)
        return {"profile":target,"id":fork,"answer":"New conversation branch created."}


def disarm(project,tid):
    """An explicit opt-out also applies when the same saved branch is opened again."""
    marker=folder(project,"API")/(check_id(tid)+".json")
    if marker.is_file():
        record=json.loads(marker.read_bytes())
        if record.get("auto"):
            record.pop("quitSession",None)
            record.pop("quitRoot",None)
            native.atomic_write(marker,L.encode(dict(record,auto=False)))


def watch(project,tid):
    """Arm only the selected API branch. The watcher never opens or types into another UI."""
    import sys
    marker=folder(project,"API")/(check_id(tid)+".json")
    record=json.loads(marker.read_bytes())
    status=json.loads((native.BASE/"status.json").read_bytes())
    pid=status.get("pid")
    script=Path(__file__).resolve().with_name("return_watch.py")
    message="Window opened. Use Copy & Fork → Continue with Codex to bring the chat back."
    if (status.get("state")!="running" or type(pid) is not int or not 0<pid<=0xffffffff
            or not script.is_file()):
        raise L.PluginError(message)
    if host.MAC or "quitSession" in status:
        session=status.get("quitSession")
        if status.get("provider")!=native.PROVIDER or not isinstance(session,str) or len(session)!=32:
            raise L.PluginError(message)
        native.atomic_write(marker,L.encode(dict(record,auto=True,quitSession=session,quitRoot=str(project))))
        return
    # A pre-0.18 Windows launcher already running in the tray needs its own watcher.
    keep={"APPDATA","LOCALAPPDATA","USERPROFILE","HOMEDRIVE","HOMEPATH","USERNAME","USERDOMAIN",
          "SYSTEMROOT","SYSTEMDRIVE","WINDIR","COMSPEC","PATH","PATHEXT","TEMP","TMP","PROGRAMDATA",
          "PROGRAMFILES","PROGRAMFILES(X86)","CODEX_HOME","CODEX_DISABLE_AUTO_UPDATE"}
    env={k:v for k,v in d.window_env(d.HOME).items() if k.upper() in keep}
    env.update(API_IN_CODEX_PROJECT=str(project),API_IN_CODEX_WATCH=tid,API_IN_CODEX_PID=str(pid))
    native.atomic_write(marker,L.encode(dict(record,auto=True)))
    try:
        subprocess.Popen([sys.executable,"-I","-B","-X","utf8",str(script)],cwd=script.parent,
                         env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,creationflags=host.NO_WINDOW)
    except OSError:
        native.atomic_write(marker,L.encode(record))
        raise L.PluginError(message) from None
