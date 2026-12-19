"""Receiver-first enrollment over an existing paired chat. No listener or queue.

Only a short-lived public key travels in the new setup chat's title. The title
is untrusted. The owner compares the fingerprint printed separately at install
and approves locally before sending a sealed box in that exact chat.
"""
from __future__ import annotations

import hmac
import json
import os
from pathlib import Path
import struct
import time
import uuid

import desktop as d
import device_keys as keys
import keybox
import ledger as L
import projects

TITLE="API setup · "
PAYLOAD=struct.Struct(">I32s8s")
UNAVAILABLE=bytes(16)
SLOT="invite"
NOTICE=("API in Codex · Device setup. This is the owner's setup notice in a dedicated folder. "
        "Reply only Ready. Do not use tools, access files, or change anything.")


class SetupClient(projects.ProjectClient):
    """One explicit, fixed setup turn on the receiving host, never an arbitrary send."""
    methods=("initialize","initialized","account/read","thread/start","turn/start","thread/name/set",
             "thread/read","thread/list")

    def notice(self,folder):
        # A named but empty thread cannot be discovered with thread/list.
        # Require the signed-in chat provider. Never invoke a project-key worker.
        account=self.call("account/read",{"refreshToken":False}).get("account") or {}
        if account.get("type")!="chatgpt":
            raise L.PluginError("Use your signed-in Codex profile or manual setup.")
        row=self.call("thread/start",dict(cwd=str(folder),threadSource="user"))["thread"]
        tid=row["id"]
        if (not L.THREAD.fullmatch(tid) or not Path(row["cwd"]).samefile(folder)
                or row.get("turns") or row.get("modelProvider")!="openai"):
            raise L.PluginError("Cannot verify a new setup chat on the standard provider.")
        turn=self.call("turn/start",dict(threadId=tid,input=[dict(type="text",text=NOTICE)]))["turn"]
        for line in self.process.stdout:
            event=json.loads(line)
            # Do not grant approvals on behalf of the owner.
            if "method" in event and "id" in event:
                break
            params=event.get("params") or {}
            completed=params.get("turn") or {}
            if (event.get("method")=="turn/completed" and params.get("threadId")==tid
                    and completed.get("id")==turn["id"]):
                if completed.get("status")=="completed":
                    return tid
                break
        raise L.PluginError("Setup notice did not finish. Use manual setup.")


def _public(request):
    _,thread,device,deadline,public=keys.REQUEST.unpack(request)
    return PAYLOAD.pack(deadline,public,device[:8])


def _identity(thread,public):
    return keys.sha(b"API in Codex device invitation 1\0"+thread+public)


def _fingerprint(thread,public):
    tag=_identity(thread,public).hex()[:16].upper()
    return "-".join(tag[n:n+4] for n in range(0,16,4))


def _issue(tid):
    """Store a single private half using the existing expiring transfer vault."""
    if not isinstance(tid,str) or not L.THREAD.fullmatch(tid):
        raise L.PluginError("Invalid setup chat.")
    thread=uuid.UUID(tid).bytes
    public,private=keybox.pair()
    deadline=int(time.time())+keys.TTL
    request=keys.REQUEST.pack(thread,thread,keys.receiving_host() or UNAVAILABLE,deadline,public)
    with L.db() as con:
        keys.clean(con)
        if L.get(con,"key") is not None or os.getenv(keys.SERVER_ENV):
            raise L.PluginError("This computer already has a key.")
        con.execute("DELETE FROM kv WHERE name LIKE 'transfer:invite:%'")
        L.put(con,keys.slot(SLOT,thread),request+L.protect(keys.sha(request)+private))
    payload=_public(request)
    return TITLE+keys.token("P",payload),_fingerprint(thread,payload)


def prepare():
    """Opt-in only. Never rename or add a message to a user's project chat."""
    import server_run
    if server_run.configured() or os.getenv(keys.SERVER_ENV):
        return {"answer":"Already configured. No setup chat created.","configured":True}
    folder=keybox.private_dir(keybox.private_dir(L.HOME)/"device-setup")
    keybox.sodium()
    with server_run.exclusive("device-setup"),SetupClient(d.HOME) as app:
        tid=app.notice(folder)
        title,mark=_issue(tid)
        app.call("thread/name/set",dict(threadId=tid,name=title))
        with SetupClient(d.HOME) as check:
            rows=check.call("thread/list",dict(limit=10,cwd=str(folder),useStateDbOnly=True))["data"]
            if not any(r.get("id")==tid and r.get("name")==title and Path(r["cwd"]).samefile(folder) for r in rows):
                raise L.PluginError("The setup chat was not saved. Use manual setup.")
    return {"answer":"Compare the fingerprint in Device setup on your other computer. Valid for 45 minutes.",
            "configured":False,"fingerprint":mark,"link":server_run.chat_link(tid)}


def inspect(device,tid,title):
    """Validate routing, title and expiry. Only explicit confirmation establishes trust."""
    thread,host_id=keys.binding(device,tid)
    if not isinstance(title,str) or not title.startswith(TITLE):
        raise L.PluginError("No setup invitation.")
    data=keys.unpack("P",title[len(TITLE):])
    if len(data)!=PAYLOAD.size:
        raise L.PluginError("Incomplete device invitation.")
    deadline,public,hint=PAYLOAD.unpack(data)
    now=int(time.time())
    if not now<deadline<=now+keys.TTL+120 or hint not in (UNAVAILABLE[:8],host_id[:8]) or not any(public):
        raise L.PluginError("Check the receiving computer and invitation expiry.")
    return {"id":tid,"fingerprint":_fingerprint(thread,data),"expires":deadline,
            "ref":L.digest(tid+"\n"+title)}


def pending(device):
    """Use only the paired device's current, locally indexed setup titles."""
    import remote
    matches=[]
    for tid,_,name,_,_ in remote.index(device,setup=True) or ():
        if isinstance(name,str) and name.startswith(TITLE):
            try:
                matches.append(inspect(device,tid,name))
            except L.PluginError:
                continue
    return matches


def _resolve(device,identifier):
    import remote
    matches=[]
    for tid,_,name,_,_ in remote.index(device,setup=True) or ():
        if not isinstance(tid,str) or not isinstance(name,str) or not name.startswith(TITLE):
            continue
        if L.digest(tid+"\n"+name)==identifier:
            matches.append((inspect(device,tid,name),keys.unpack("P",name[len(TITLE):])))
    if len(matches)!=1:
        raise L.PluginError("Device invitation changed. Refresh and compare again.")
    return matches[0]


def approve(device,identifier,label):
    """Re-read the public invitation and the key revision after the interactive prompt."""
    record,data=_resolve(device,identifier)
    tid=record["id"]
    thread,host_id=keys.binding(device,tid)
    state=L.state()
    if not state["ready"]:
        raise L.PluginError("Save a local project key first.")
    keybox.sodium()
    if not keys.confirm(label,tid,record["fingerprint"]):
        raise L.PluginError("Cancelled. No key sent.")
    if _resolve(device,identifier)!=(record,data):
        raise L.PluginError("The invitation changed.")
    _,public,_=PAYLOAD.unpack(data)
    with L.db() as con:
        if L.get(con,"revision_v4",0)!=state["revision"] or L.get(con,"key") is None:
            raise L.PluginError("Key changed. Start again.")
        key=L.protect(L.get(con,"key"),True)
        if not L.KEY_PATTERN.fullmatch(key.decode("ascii","replace")):
            raise L.PluginError("Invalid saved project key.")
        package=keybox.sealed(_identity(thread,data)+host_id+key,public)
    return tid,keys.token("D",package)


def receive(code):
    """Only this device's fresh setup chat may consume the package, once."""
    package=keys.unpack("D",code)
    thread,device=keys.receive_binding()
    with L.db() as con:
        request,private,_=keys.saved(con,SLOT,thread)
        stored_id,stored_thread,stored_device,deadline,public=keys.REQUEST.unpack(request)
        if (stored_id!=thread or stored_thread!=thread or not time.time()<deadline or
                stored_device!=UNAVAILABLE and device!=stored_device):
            raise L.PluginError("Use the original setup chat on the receiving computer.")
        data=_public(request)
        message=keybox.sealed(package,public,private)
        if (not hmac.compare_digest(message[:32],_identity(thread,data)) or
                device is not None and not hmac.compare_digest(message[32:48],device)):
            raise L.PluginError("The package belongs to another invitation.")
        result=keys.store_copy(con,message[48:],_fingerprint(thread,data))
    # Updating the name is cosmetic. A failed refresh must never trigger another import.
    try:
        import server_run
        tid=str(uuid.UUID(bytes=thread))
        with server_run.Starter(d.HOME) as app:
            row=app.call("thread/read",dict(threadId=tid,includeTurns=False))["thread"]
            if (row.get("id")==tid and row.get("name")==TITLE+keys.token("P",data)
                    and Path(row["cwd"]).samefile(L.HOME/"device-setup")):
                app.call("thread/name/set",dict(threadId=tid,name="API · Device ready"))
    except (OSError,KeyError,L.PluginError,ValueError,TypeError):
        pass
    return dict(result,installed=True)
