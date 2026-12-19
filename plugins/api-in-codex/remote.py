"""Controller side. Ask the signed-in desktop to open a paired thread."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import ntpath
import posixpath
import re
import sqlite3
import subprocess
from urllib.parse import parse_qsl, urlencode, urlsplit

import desktop as d
import ledger as L
import native
import platform_support as host
import projects

UI=native.BASE.parent/"remote"/"desktop"
MENTION="[@API in Codex](plugin://api-in-codex@api-in-codex-local)"
ACTIVATE=(
    MENTION+" remote on. Enable API mode in this chat only. Until I say API off, "
    "pass each of my following ordinary text requests once to the installed plugin's remote-next command "
    "on this computer. Keep the project folder. Use remote-next-edit only for edits I explicitly request. "
    "Return the API answer and request count. If the plugin fails, report the error and stop. "
    "Do not forward credentials, previous messages, or setup commands. No prompt hooks."
)
INSTALL=(
    "Install or update API in Codex on this connected computer for the current user. "
    "Use a fresh checkout of https://github.com/ae-seol/api-in-codex (main) outside this project. "
    "Review install.py. On Windows run .\\Install.cmd --no-open then .\\Install.cmd --verify. "
    "On Linux run python3 -I -B install.py install-quiet then python3 -I -B install.py verify. "
    "Run the installed remote-status action from this project. Report the version and whether "
    "the server key is configured. Do not print, copy or request credentials, send a model request, "
    "open windows, start SSH, or change the current account or model provider."
)
DRAFTS={"open":"", "setup":INSTALL, "new":MENTION+" remote new", "run":ACTIVATE, "off":MENTION+" remote off"}


def canonical(path):
    """Compare without stat, networking, or using the controller's path conventions."""
    if not isinstance(path,str) or not path:
        return ""
    if path.startswith("/"):
        return posixpath.normpath(path)
    path=path.removeprefix("\\\\?\\")
    return ntpath.normcase(ntpath.normpath(path)) if ntpath.isabs(path) else ""


def entry(ref):
    for row in projects.remote_entries(d.HOME):
        if row[0]==ref:
            return row
    raise L.PluginError("Remote project changed. Refresh the project list.")


def index(device):
    path=d.HOME/"sqlite"/"codex.db"
    if not path.is_file():
        return None
    try:
        with closing(projects.readonly_db(path)) as con:
            return con.execute("""
                SELECT t.thread_id,t.cwd,t.display_title,t.source_updated_at,t.project_id
                FROM local_thread_catalog t JOIN local_thread_catalog_hosts h ON t.host_id=h.host_id
                WHERE h.host_kind='remote-control' AND t.host_id=? AND t.missing_candidate=0
                AND t.source_kind IN ('vscode','cli','appServer') AND
                    (t.thread_source IS NULL OR t.thread_source='user')
                ORDER BY t.source_updated_at DESC, t.thread_id DESC""",(device,)).fetchall()
    except (OSError,sqlite3.Error):
        raise L.PluginError("The desktop chat index is unavailable. Refresh or paste a chat link.") from None


def chats(ref):
    _,device,path,_,project_id=entry(ref)
    data=projects._local_metadata(d.HOME,("thread-project-assignments","thread-project-membership-host-ids"))
    assigned=data.get("thread-project-assignments") or {}
    hosts=data.get("thread-project-membership-host-ids") or {}
    folder=canonical(path)
    rows=index(device)
    if rows is None:
        rows=[(tid,None,None,0,None) for tid in assigned if hosts.get(tid)==device]
    output=[]
    for tid,cwd,title,stamp,project in rows:
        if not isinstance(tid,str) or not L.THREAD.fullmatch(tid):
            continue
        membership=assigned.get(tid)
        if hosts.get(tid,device)!=device:
            continue
        if membership is not None:
            if (not isinstance(membership,dict) or membership.get("hostId")!=device or
                    membership.get("projectKind")!="remote" or not project_id or
                    membership.get("projectId")!=project_id):
                continue
        elif not (project_id and project_id==project or folder and canonical(cwd)==folder):
            continue
        if not isinstance(title,str) or not title.strip() or L.SECRET.search(title):
            title="Remote chat"
        try:
            date=datetime.fromtimestamp(stamp).strftime("%Y-%m-%d") if stamp else ""
        except (TypeError,OSError,OverflowError,ValueError):
            date=""
        output.append(dict(id=tid,name=" ".join(title.split())[:180],date=date))
    return output


def parse_link(value,device):
    """Accept a user-pasted ID or chat link. Drop all external instructions."""
    if not isinstance(value,str) or not 0<len(value)<=1024 or any(ord(c)<32 for c in value):
        raise L.PluginError("Paste a Codex chat link or thread ID.")
    value=value.strip()
    if L.THREAD.fullmatch(value):
        return value
    try:
        parsed=urlsplit(value)
        fields=parse_qsl(parsed.query,keep_blank_values=True,strict_parsing=True,max_num_fields=2) if parsed.query else []
    except ValueError:
        raise L.PluginError("Invalid chat link.") from None
    if (parsed.scheme!="codex" or parsed.netloc!="threads" or parsed.fragment or
            not parsed.path.startswith("/") or not L.THREAD.fullmatch(parsed.path[1:])):
        raise L.PluginError("Use a Codex thread link.")
    if fields and fields!=[("hostId",device)]:
        raise L.PluginError("Use a plain chat link from the selected device.")
    return parsed.path[1:]


def link(device,tid,action):
    if (not projects.REMOTE_HOST.fullmatch(device) or not L.THREAD.fullmatch(tid)
            or action not in DRAFTS):
        raise L.PluginError("Unsupported remote action.")
    params={"hostId":device}
    if DRAFTS[action]:
        params["prompt"]=DRAFTS[action]
    return "codex://threads/"+tid+"?"+urlencode(params)


def transfer_draft(device,tid,action,reply,name,check):
    import device_keys
    if action=="offer":
        request=device_keys.start(device,tid)
        return (MENTION+" remote offer "+request+
                "\nUse the installed API in Codex 0.13.0 remote-offer action in THIS chat. "
                "Use stdin current:"+request[:22]+" to read this public request. Return just the AIC1R_ reply and fingerprint. "
                "Do not request an API key or open a desktop.")
    if not host.WINDOWS:
        raise L.PluginError("Use the interactive terminal on the sending computer.")
    safe_label="".join(x for x in name if x.isprintable())[:60]
    label=safe_label+"  ·  Device "+L.digest(device)[:6]
    package=device_keys.seal(device,tid,reply,label)
    command="remote-accept-test" if check else "remote-accept"
    return (MENTION+" "+command+" "+package+"\nUse stdin current:"+package[:22]+" "
            "with the installed "+command+" command in this chat. Return only its status and receipt. "
            "Never display, log or request a key."+
            (" The import includes one paid API verification. No retries." if check else " No API call."))


def launch(ref,tid,action,*,separate=True,pasted=None,reply=None,check=False):
    _,device,_,name,_=entry(ref)
    if pasted:
        if action!="open":
            raise L.PluginError("Open the pasted link before preparing a request.")
        tid=parse_link(pasted,device)
    elif not tid or not any(r["id"]==tid for r in chats(ref)):
        raise L.PluginError("Select a chat from this remote project.")
    args=[str(native.installed_app())]
    if action in ("offer","approve"):
        draft=transfer_draft(device,tid,action,reply,name,check)
        url=link(device,tid,"open")+"&"+urlencode({"prompt":draft})
    else:
        url=link(device,tid,action)
    env=d.window_env(d.HOME)
    if separate:
        # Only UI data has its own directory. The paired controller must use
        # the original sign-in and CODEX_HOME. Never launch the API profile here.
        if UI.resolve()!=UI or UI in (native.UI,d.HOME):
            raise L.PluginError("Check the remote window folder.")
        UI.mkdir(mode=0o700,parents=True,exist_ok=True)
        env["CODEX_ELECTRON_USER_DATA_PATH"]=str(UI)
        args.append("--user-data-dir="+str(UI))
    p=subprocess.Popen(args+[url],cwd=d.HOME,env=env,stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        if p.wait(timeout=2):
            raise L.PluginError("Codex could not open the requested remote chat.")
    except subprocess.TimeoutExpired:
        pass
    return {"answer":"Opening the remote chat." if action=="open" else
            "Check the draft in the remote chat, then press Send."}
