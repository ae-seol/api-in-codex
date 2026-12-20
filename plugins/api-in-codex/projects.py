"""Link existing local project folders through Codex project APIs, without copying chats or auth."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import concurrent.futures
from datetime import datetime

import desktop as d
import ledger as L
import platform_support as host


class ProjectClient:
    methods=("initialize","initialized","project/list","project/create","thread/list",
             "thread/read","thread/turns/list","thread/fork","thread/name/set","thread/metadata/update")

    def __init__(self,home):
        self.home=home
        self.seq=0

    def __enter__(self):
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(("CODEX_","OPENAI_","API_IN_CODEX","CHATGPT_"))
             and not any(s in k.upper() for s in ("API_KEY","TOKEN","PASSWORD","SECRET"))}
        env.update(CODEX_HOME=str(self.home), CODEX_SQLITE_HOME=str(self.home), CODEX_DISABLE_AUTO_UPDATE="1")
        # Use the desktop's own history format. Older standalone CLIs leave the
        # preview of a paginated fork empty, hiding it until the next user turn.
        cli=host.desktop_cli() or d.codex_executable()
        args=[str(cli),"app-server","--listen","stdio://",*d.METADATA_FLAGS]
        self.process=subprocess.Popen(args,
            cwd=self.home,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            encoding="utf8",creationflags=host.NO_WINDOW)
        self.timer=threading.Timer(100,self.process.kill)
        self.timer.start()
        try:
            self.call("initialize",dict(clientInfo=dict(name="api-in-codex-projects",version="0.16.2"),
                                        capabilities=dict(experimentalApi=True)))
            self.call("initialized",{},False)
            return self
        except Exception:
            self.__exit__()
            raise

    def __exit__(self,*args):
        self.timer.cancel()
        try:
            self.process.stdin.close()
            self.process.wait(2)
        except (subprocess.TimeoutExpired,OSError):
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()

    def call(self,method,params,reply=True):
        if method not in self.methods:
            raise L.PluginError("Unexpected project operation.")
        if method=="project/create" and self.home.resolve()==d.HOME:
            raise L.PluginError("Cannot register a project in the original profile.")
        self.seq+=1
        request=dict(jsonrpc="2.0",method=method,params=params)
        if reply:
            request["id"]=self.seq
        self.process.stdin.write(json.dumps(request)+"\n")
        self.process.stdin.flush()
        if reply:
            for line in self.process.stdout:
                row=json.loads(line)
                if row.get("id")==self.seq and "method" not in row:
                    if "result" in row:
                        return row["result"]
                    break
            raise L.PluginError("Codex did not accept "+method+". Check the conversation and retry.")

    def list(self,method="project/list",**options):
        cursor=None
        while True:
            part=self.call(method,dict(cursor=cursor,limit=100,**options))
            yield from part["data"]
            cursor=part.get("nextCursor")
            if not cursor:
                break


WSL=re.compile(r"^\\\\(?:wsl\.localhost|wsl\$)\\([^\\/:]+)(?:\\.*)?$",re.I)


def wsl_distros():
    """List installed distributions without starting one."""
    if not host.WINDOWS:
        return []
    try:
        exe=Path(os.environ["SystemRoot"])/"System32/wsl.exe"
        if not exe.is_file():
            return []
        p=subprocess.run([str(exe),"--list","--quiet"],stdin=subprocess.DEVNULL,
                         capture_output=True,timeout=5,creationflags=host.NO_WINDOW)
        if p.returncode:
            return []
        raw=p.stdout.decode("utf-16le" if b"\0" in p.stdout else "utf8",errors="replace")
        return [v for line in raw.lstrip("\ufeff").splitlines()
                if re.fullmatch(r"[\w.-]{1,96}",v:=line.strip()) and v not in (".","..")]
    except (OSError,subprocess.TimeoutExpired):
        return []


def path_type(value):
    if not isinstance(value,str) or any(ord(c)<32 for c in value):
        return None
    if not host.WINDOWS:
        return "Local" if value.startswith("/") and not value.startswith("//") else None
    clean=value.removeprefix("\\\\?\\").replace("/","\\")
    if re.match(r"^[A-Za-z]:\\",clean) and ":" not in clean[2:]:
        return "Local"
    if WSL.fullmatch(clean):
        return "WSL"
    return None


def local_root(value):
    kind=path_type(value)
    if not kind:
        return None
    clean=value if not host.WINDOWS else value.removeprefix("\\\\?\\").replace("/","\\")
    if kind=="WSL" and WSL.fullmatch(clean)[1].casefold() not in {v.casefold() for v in wsl_distros()}:
        return None
    root=Path(clean)
    if not root.is_dir():
        return None
    resolved=str(root.resolve())
    return resolved if path_type(resolved) in ("Local","WSL") else None


def resolve_link(value):
    """Open only a locally indexed Codex chat. Never use link parameters as instructions."""
    if not isinstance(value,str):
        raise L.PluginError("Paste a local chat link.")
    prefix="codex://threads/"
    tid=value.removeprefix(prefix)
    if not value.startswith(prefix) or not L.THREAD.fullmatch(tid):
        raise L.PluginError("Paste a local chat link without prompts or remote devices.")
    import native
    for home,label in ((d.HOME,"Codex"),(native.PROFILE,"API")):
        if not home.is_dir():
            continue
        try:
            with ProjectClient(home) as app:
                row=app.call("thread/read",{"threadId":tid,"includeTurns":False})["thread"]
            if row.get("id")!=tid or (row.get("modelProvider")==native.PROVIDER)!=(label=="API"):
                continue
            path=local_root(row.get("cwd"))
            if path and Scope(path,[],_local_metadata(home)).match(row):
                return {"kind":"local","id":tid,"path":path,"profile":label}
        except (L.PluginError,OSError,ValueError,KeyError,TypeError):
            continue
    raise L.PluginError("Local chat unavailable. Check the folder or refresh the chat list.")


def saved_projects(home):
    if not home.is_dir():
        return []
    try:
        with ProjectClient(home) as app:
            return list(app.list())
    except (OSError,L.PluginError,ValueError):
        return []


def choices(profile):
    """Collect saved folders on this computer and its installed WSL distributions."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        lists=[pool.submit(saved_projects,home) for home in (d.HOME,profile)]
        wsl=pool.submit(wsl_distros)
        seen=set()
        result=[]
        for batch in lists:
            for project in batch.result():
                for root in project.get("roots",[]):
                    path=root.get("path")
                    kind=path_type(path)
                    if not kind or norm(path) in seen:
                        continue
                    seen.add(norm(path))
                    result.append(dict(kind=kind,path=path.removeprefix("\\\\?\\"),
                                       name=project.get("name") or Path(path).name))
        for distro in wsl.result():
            path="\\\\wsl.localhost\\"+distro+"\\"
            if norm(path) not in seen:
                result.append(dict(kind="WSL",name=distro,path=path))
        return result


def project_id(app,project):
    """Reuse a matching project. Only the API profile may register the selected folder."""
    import native
    folder=Path(project).resolve(strict=True)
    def matches(record):
        for entry in record["roots"]:
            path=entry.get("path")
            kind=path_type(path)
            if not kind or kind!=path_type(str(folder)):
                continue
            if kind=="WSL" and norm(path)!=norm(folder):
                continue  # Do not wake up other distributions.
            try:
                if Path(path).samefile(folder):
                    return True
            except (OSError,ValueError):
                continue
        return False
    for record in app.list():
        if matches(record):
            return record["id"]
    if app.home.resolve()!=native.PROFILE.resolve():
        return None
    created=app.call("project/create",dict(name=folder.name or str(folder),roots=[dict(path=str(folder))],
                     idempotencyKey="api-project-"+L.digest(norm(folder))))["project"]
    if not matches(created):
        raise L.PluginError("The API project points to another folder.")
    return created["id"]


def norm(value):
    path=os.path.normpath(str(value).removeprefix("\\\\?\\"))
    match=WSL.fullmatch(path)
    if match:
        # The distribution name is a Windows share. Linux filenames can be case-sensitive.
        return "\\\\wsl.localhost\\"+match[1].casefold()+path[match.end(1):].rstrip("\\")
    return os.path.normcase(path)


def _inside(child,parent):
    return child==parent or child.startswith(parent.rstrip(os.sep)+os.sep)


def readonly_db(path):
    if not path.is_file() or path.is_symlink() or path.resolve()!=path.absolute():
        raise OSError("Unexpected catalog location.")
    con=sqlite3.connect(path.absolute().as_uri()+"?mode=ro",uri=True,timeout=1)
    con.execute("PRAGMA query_only=ON")
    return con


def _local_metadata(home,keys=("thread-project-assignments","thread-project-membership-host-ids",
                               "projectless-thread-ids","app-server-project-id-by-legacy-project-id-by-host",
                               "local-projects")):
    # Once desktop migrates, the JSON can survive for months with removed devices.
    # Never combine the two, even when the database is temporarily unavailable.
    db=home/".codex-global-state.sqlite"
    if db.exists() or db.is_symlink():
        try:
            from contextlib import closing
            with closing(readonly_db(db)) as con:
                slots=",".join("?" for _ in keys)
                rows=con.execute("SELECT key,value FROM settings WHERE scope='global' AND key IN ("+slots+")",keys)
                return {k:json.loads(v) for k,v in rows}
        except (sqlite3.Error,OSError,ValueError,TypeError):
            return {}
    path=home/".codex-global-state.json"
    try:
        if path.is_file() and not path.is_symlink():
            data=json.loads(path.read_bytes())
            if isinstance(data,dict):
                return {k:data[k] for k in keys if k in data}
    except (OSError,ValueError):
        pass
    return {}


class Scope:
    """Resolve explicit project membership before using component-boundary path matches."""
    def __init__(self,project,groups,meta):
        self.path=norm(project)
        self.roots={}
        self.folders={}
        for group in groups:
            for entry in group["roots"]:
                if path_type(entry.get("path")):
                    path=norm(entry["path"])
                    self.roots[path]=group["id"]
                    self.folders.setdefault(group["id"],set()).add(path)
        self.selected=self.roots.get(self.path)
        def mapping(name):
            value=meta.get(name)
            return value if isinstance(value,dict) else {}
        self.assign=mapping("thread-project-assignments")
        self.hosts=mapping("thread-project-membership-host-ids")
        detached=meta.get("projectless-thread-ids")
        self.detached={x for x in detached if isinstance(x,str)} if isinstance(detached,list) else set()
        self.legacy={}
        for host_id,table in mapping("app-server-project-id-by-legacy-project-id-by-host").items():
            if host_id.startswith("local:") and isinstance(table,dict):
                self.legacy.update({k:v for k,v in table.items() if isinstance(v,str)})
        for legacy,entry in mapping("local-projects").items():
            if not isinstance(entry,dict):
                continue
            for p in entry.get("rootPaths") or []:
                if path_type(p) and norm(p) in self.roots:
                    self.legacy.setdefault(legacy,self.roots[norm(p)])
        self.sorted_roots=sorted(self.roots,key=len,reverse=True)

    def match(self,row):
        tid=row.get("id","")
        assignment=self.assign.get(tid) or {}
        if not isinstance(assignment,dict):
            assignment={}
        if (str(self.hosts.get(tid,"")).startswith("remote-")
                or str(assignment.get("hostId","")).startswith("remote-")
                or assignment.get("projectKind")=="remote"):
            return None
        cwd=row.get("cwd") or ""
        if not path_type(cwd):
            return None
        current=norm(cwd)
        assigned=row.get("projectId")
        if not assigned and assignment.get("projectKind")=="local":
            old=assignment.get("projectId")
            if isinstance(old,str):
                assigned=self.legacy.get(old,old)
        if assigned and self.selected and assigned in self.folders and assigned!=self.selected:
            return None
        exact=current==self.path
        # A more specific saved root owns its own subtree. Drive-wide matches need opt-in.
        base=next((r for r in self.sorted_roots if _inside(current,r)),None)
        nested=not exact and _inside(current,self.path) and (not base or _inside(self.path,base))
        if tid in self.detached and not assigned:
            return "unassigned" if exact or nested else None
        if exact:
            return "folder"
        if nested:
            return "subfolder" if os.path.splitdrive(self.path)[1].strip(os.sep) else "drive"
        if self.selected and assigned==self.selected:
            return "project"
        return None


SOURCES=["vscode","cli","appServer","exec"]


def index(home,project,label,*,rescan=False,unassigned=False,diagnostics=None):
    """Ordinary refresh is index-only. A requested rescan asks Codex to repair metadata."""
    if not home.is_dir():
        return []
    result=[]
    with ProjectClient(home) as app:
        scope=Scope(project,app.list(),_local_metadata(home))
        def listing(fast, archived=False, **options):
            return {t["id"]:t for t in app.list("thread/list",archived=archived,
                    useStateDbOnly=fast,sourceKinds=SOURCES,**options) if L.THREAD.fullmatch(t.get("id") or "")}
        rows=listing(True)
        if rescan or diagnostics is not None:
            scanned=listing(False)
            if diagnostics is not None:
                diagnostics["extra"]=sum(bool(scope.match(t)) for k,t in scanned.items() if k not in rows)
                diagnostics["archived"]=sum(bool(scope.match(t)) for t in listing(True,True).values())
                diagnostics["other"]=sum(bool(scope.match(t)) for k,t in listing(True,modelProviders=[]).items()
                                         if k not in rows and k not in scanned)
            rows.update(scanned)
        # A new paginated fork may be absent from the normal list until the first new turn.
        import handoff
        for row in handoff.unlisted(app,project,label,set(rows)):
            rows[row["id"]]=row
        for row in rows.values():
            match=scope.match(row)
            if not match or (match in ("unassigned","drive") and not unassigned):
                continue
            tid=row.get("id","")
            if not L.THREAD.fullmatch(tid):
                continue
            name=" ".join((row.get("name") or row.get("preview") or "Continued chat").split())
            name="Private chat" if L.SECRET.search(name) else name[:110]
            ts=row.get("recencyAt") or row.get("updatedAt") or row.get("createdAt") or 0
            result.append({"profile":label,"id":tid,"name":name,"ts":ts,"match":match,
                           "folder":row["cwd"].removeprefix("\\\\?\\"),
                           "date":datetime.fromtimestamp(ts).strftime("%b %d · %H:%M")})
    return result


def chats(profile,project,*,rescan=False,unassigned=False,warnings=None):
    if profile.resolve()==d.HOME:
        raise L.PluginError("Profiles must be separate.")
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(index,d.HOME,project,"Codex",rescan=rescan,unassigned=unassigned)
        b=pool.submit(index,profile,project,"API",rescan=rescan,unassigned=unassigned)
        results=[]
        for name,batch in (("Codex",a),("API",b)):
            try:
                results.extend(batch.result())
            except (L.PluginError,OSError,ValueError,KeyError):
                if warnings is None:
                    raise
                warnings.append(name+" history unavailable. Refresh to try again.")
        return sorted(results,key=lambda item:item["ts"],reverse=True)


def diagnose(profile,project):
    """Count profile and folder differences on the executing PC without exposing chat contents."""
    lines=[]
    for home,label in [(d.HOME,"Codex"),(profile,"API")]:
        if not home.is_dir():
            lines.append(label+" · profile not initialized")
            continue
        stats={}
        rows=index(home,project,label,unassigned=True,diagnostics=stats)
        detached=sum(t["match"]=="unassigned" for t in rows)
        nested=sum(t["match"]=="subfolder" for t in rows)
        drive=sum(t["match"]=="drive" for t in rows)
        count=len(rows)-detached-drive
        lines.append(f"{label} · {count} {'chat' if count==1 else 'chats'} · {nested} in subfolders · "
                     f"{detached} unassigned · {drive} drive-level matches · "
                     f"{stats['archived']} archived · {stats['other']} from other providers · "
                     f"{stats['extra']} found by scan")
    return {"answer":"\n".join(lines),"notice":"This PC and project only. No remote connection or model call."}


def check_chat(profile,project,label,tid):
    if label not in ("API","Codex") or not L.THREAD.fullmatch(tid):
        raise L.PluginError("Select a chat from this project.")
    home=profile if label=="API" else d.HOME
    for rescan in (False,True):
        for row in index(home,project,label,rescan=rescan,unassigned=True):
            if row["id"]==tid:
                return row
    raise L.PluginError("This chat moved. Refresh the list.")
