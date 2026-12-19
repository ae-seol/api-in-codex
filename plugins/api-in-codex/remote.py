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
    "Return the API answer. End each success with the plugin's requests, serviceTier and requestRef as name=value pairs. "
    "If the plugin fails, report the error and stop. "
    "Do not forward credentials, previous messages, or setup commands. No prompt hooks. "
    "If I include a first task below, handle it immediately after activation.\n\nFirst task (optional)\n"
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
RECEIVE=(
    "On this paired computer I own, install API in Codex in receive mode from a fresh checkout "
    "of https://github.com/ae-seol/api-in-codex (main) outside the project. Review install.py. "
    "Require version 0.14.1 or later. On Windows run .\\Install.cmd --receive. On Linux or macOS "
    "run python3 -I -B install.py install-receiver. It prepares a dedicated setup chat using one "
    "ordinary signed-in Codex turn only when a key is missing. Return the fingerprint and setup link, "
    "or the configured status. Do not call the project API, print a key, retry, change providers or pair devices."
)
DRAFTS={"open":"", "setup":INSTALL, "new":MENTION+" remote new", "run":ACTIVATE, "off":MENTION+" remote off",
        "prepare":RECEIVE}


def activation(speed=None):
    if speed is None:
        return ACTIVATE
    if speed not in ("standard","fast"):
        raise L.PluginError("Choose Standard or Fast.")
    return ACTIVATE.replace("remote on.", "remote on "+speed+". Run the installed remote-on-"+speed+
                            " command." + (" Fast uses a higher API rate." if speed=="fast" else ""))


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


def index(device,*,setup=False):
    path=d.HOME/"sqlite"/"codex.db"
    if not path.is_file():
        return None
    try:
        with closing(projects.readonly_db(path)) as con:
            # A setup lookup never needs other titles or any message content.
            return con.execute("""
                SELECT t.thread_id,t.cwd,t.display_title,t.source_updated_at,t.project_id
                FROM local_thread_catalog t JOIN local_thread_catalog_hosts h ON t.host_id=h.host_id
                WHERE h.host_kind='remote-control' AND t.host_id=? AND t.missing_candidate=0
                AND t.source_kind IN ('vscode','cli','appServer') AND
                    (t.thread_source IS NULL OR t.thread_source='user')
                AND (?=0 OR t.display_title LIKE 'API setup · AIC1P_%')
                ORDER BY t.source_updated_at DESC, t.thread_id DESC""",(device,int(setup))).fetchall()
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


def resolve_link(value):
    """Find a project using only the host and thread in Copy chat link."""
    if not isinstance(value,str) or not value.startswith("codex://threads/") or len(value)>1024:
        raise L.PluginError("Paste a link from Copy chat link.")
    try:
        url=urlsplit(value)
        query=parse_qsl(url.query,keep_blank_values=True,strict_parsing=True,max_num_fields=2) if url.query else []
    except ValueError:
        raise L.PluginError("Invalid Codex link.") from None
    if not query:
        tid=parse_link(value,"local")
        for home,label in ((d.HOME,"Codex"),(native.PROFILE,"API")):
            if not home.is_dir():
                continue
            try:
                with projects.ProjectClient(home) as app:
                    row=app.call("thread/read",{"threadId":tid,"includeTurns":False})["thread"]
                if row.get("id")!=tid or (row.get("modelProvider")==native.PROVIDER)!=(label=="API"):
                    continue
                path=projects.local_root(row.get("cwd"))
                if path:
                    return {"kind":"local","id":tid,"path":path,"profile":label}
            except (L.PluginError,OSError,ValueError,TypeError,KeyError):
                continue
        raise L.PluginError("No local chat found. For a paired chat, include its device ID.")
    if len(query)!=1 or query[0][0]!="hostId" or not projects.REMOTE_HOST.fullmatch(query[0][1]):
        raise L.PluginError("Only plain local or paired Codex chat links are supported.")
    device=query[0][1]
    tid=parse_link(value,device)
    matches=[]
    for ref,host_id,path,name,_ in projects.remote_entries(d.HOME):
        if device!=host_id:
            continue
        if any(r["id"]==tid for r in chats(ref)):
            matches.append(dict(kind="Remote",name=name,path=path,ref=ref,device=L.digest(device)[:6]))
    if len(matches)!=1:
        raise L.PluginError("No unique indexed project. Select the paired project and paste the ID there.")
    return {"kind":"remote","project":matches[0],"id":tid}


def link(device,tid,action,speed=None):
    if (not projects.REMOTE_HOST.fullmatch(device) or not L.THREAD.fullmatch(tid)
            or action not in DRAFTS):
        raise L.PluginError("Unsupported remote action.")
    params={"hostId":device}
    prompt=DRAFTS[action]
    if speed is not None:
        if speed not in ("standard","fast") or action not in ("new","run"):
            raise L.PluginError("Choose a valid API speed.")
        prompt=(activation(speed) if action=="run" else
                MENTION+" remote new "+speed+". Use the installed remote-new-"+speed+
                " action. Return its startLink as a clickable link. No API request yet.")
    if prompt:
        params["prompt"]=prompt
    return "codex://threads/"+tid+"?"+urlencode(params)


def transfer_draft(device,tid,action,reply,name,check,activate=False):
    import device_keys
    if action=="offer":
        request=device_keys.start(device,tid)
        return ("Set up API in Codex on this paired computer. If 0.14.1 or newer is installed, reuse it. "
                "Otherwise, "+INSTALL+" "
                "In this same chat, from the original project, run the installed remote-offer action. "
                "On Windows use ApiInCodexHost.exe. On Linux use python3 -I -B -X utf8 api_in_codex.py. "
                "Use stdin current:"+request[:22]+" to read this public transfer request: "+request+
                " . If the marker is unavailable, pass the public request itself on stdin. "
                "Return the complete 166-character AIC1R_ public reply on a single line and the fingerprint separately. "
                "If a key already exists, stop without overwriting it. Never reveal credentials.")
    if not (host.WINDOWS or host.MAC):
        raise L.PluginError("Use the interactive terminal on the sending computer.")
    safe_label="".join(x for x in name if x.isprintable())[:60]
    label=safe_label+"  ·  Device "+L.digest(device)[:6]
    if check:
        label+="\nIncludes one paid verification."
    if activate:
        label+="\nStart API mode in this chat after import."
    package=device_keys.seal(device,tid,reply,label)
    command="remote-accept-test" if check else "remote-accept"
    return (MENTION+" "+command+" "+package+"\nUse stdin current:"+package[:22]+" "
            "with the installed "+command+" command in this chat. Return only its status and receipt. "
            "Never display, log or request a key."+
            (" The import includes one paid API verification. No retries." if check else " No API call.")+
            (" Once imported, if verification did not fail, also run remote-on. In this chat only, "
             "relay each later ordinary user message once via remote-next. Use remote-next-edit only for "
             "explicit edits. Include the API receipt. Exclude credentials and setup messages. "
             "Stop on API off." if activate else ""))


def device_setup(ref,waiting=None):
    import enrollment
    _,device,_,_,_=entry(ref)
    if waiting is not None:
        import device_keys
        import visible
        if not host.WINDOWS or not any(r["id"]==waiting for r in chats(ref)):
            raise L.PluginError("Select the original setup chat.")
        prefix=device_keys.reply_prefix(device,waiting)
        if not prefix:
            raise L.PluginError("No pending request in this chat.")
        reply=visible.read(prefix)
        if reply and reply.startswith(prefix) and re.fullmatch("AIC1R_[a-zA-Z0-9_-]{160}",reply):
            request,answer,_=device_keys.validate_reply(device,waiting,reply)
            return {"invitations":[],"reply":reply,"fingerprint":device_keys.mark(request,answer)}
        return {"invitations":[]}
    return {"invitations":enrollment.pending(device)}


def registration_link(device,identifier):
    """Only the approved public invitation determines the recipient and thread."""
    import enrollment
    label="Device "+L.digest(device)[:6]+"\nOne-time setup chat"
    tid,package=enrollment.approve(device,identifier,label)
    draft=(MENTION+" remote-import "+package+"\n"
           "Use stdin current:"+package[:22]+" with the installed remote-import action in this setup chat. "
           "Return only its status and fingerprint. No API check. Do not display the package or any key.")
    return link(device,tid,"open")+"&"+urlencode({"prompt":draft})


def launch(ref,tid,action,*,separate=True,pasted=None,reply=None,check=False,activate=False,invitation=None,speed=None):
    _,device,_,name,_=entry(ref)
    if action=="register":
        if pasted or tid or not isinstance(invitation,str) or not re.fullmatch("[0-9a-f]{64}",invitation):
            raise L.PluginError("Choose an active device invitation.")
    elif pasted:
        if action!="open" and not (action=="run" and isinstance(pasted,str) and "?hostId=" in pasted):
            raise L.PluginError("Use a complete paired chat link to prepare an API draft.")
        tid=parse_link(pasted,device)
    elif not tid or not any(r["id"]==tid for r in chats(ref)):
        raise L.PluginError("Select a chat from this remote project.")
    if action=="register":
        url=registration_link(device,invitation)
    elif action in ("offer","approve"):
        draft=transfer_draft(device,tid,action,reply,name,check,activate)
        url=link(device,tid,"open")+"&"+urlencode({"prompt":draft})
    else:
        url=link(device,tid,action,speed)
    open_url(url,separate)
    return {"answer":"Opening the remote chat." if action=="open" else
            "Check the draft in the remote chat, then press Send."}


def open_url(url,separate=True):
    """Open a plugin-built URL in the authenticated profile. Never use the Project API login."""
    args=[str(native.installed_app())]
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
