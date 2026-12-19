"""Single-use, chat-bound key copy. No raw credentials in messages or arguments."""
from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import os
import re
import secrets
import struct
import sys
import time
import uuid

import desktop as d
import keybox
import ledger as L
import platform_support as host
import projects

# A request identifies one thread and one device, with a fresh sender key.
REQUEST=struct.Struct(">16s16s16sQ32s")
TTL=45*60
PREFIX="transfer:"
SERVER_ENV="API_IN_CODEX_SERVER_KEY"


def token(kind,data):
    return "AIC1"+kind+"_"+base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def unpack(kind,value):
    if not isinstance(value,str) or len(value)>2048 or not re.fullmatch("AIC1"+kind+"_[A-Za-z0-9_-]+",value):
        raise L.PluginError("Paste the complete transfer code.")
    try:
        data=base64.urlsafe_b64decode(value[6:]+"="*(-len(value[6:])%4))
    except ValueError:
        raise L.PluginError("Invalid transfer code.") from None
    if token(kind,data)!=value:
        raise L.PluginError("Invalid transfer code.")
    return data


def sha(data):
    return hashlib.sha256(data).digest()


def mark(request,answer):
    tag=sha(b"API in Codex approval 1\0"+request+answer).hex()[:16].upper()
    return "-".join(tag[n:n+4] for n in range(0,16,4))


def binding(device,tid):
    if not (isinstance(device,str) and projects.REMOTE_HOST.fullmatch(device) and
            isinstance(tid,str) and L.THREAD.fullmatch(tid)):
        raise L.PluginError("Select an existing paired chat.")
    return uuid.UUID(tid).bytes,sha(device.encode("ascii"))[:16]


def receiving_host():
    field="electron-local-remote-control-environment-id"
    env=projects._local_metadata(d.HOME,(field,)).get(field)
    if isinstance(env,str) and projects.REMOTE_HOST.fullmatch("remote-control:"+env):
        return sha(("remote-control:"+env).encode())[:16]
    return None


def receive_binding():
    tid=os.getenv("CODEX_THREAD_ID","")
    if not L.THREAD.fullmatch(tid):
        raise L.PluginError("Use the original remote setup conversation.")
    return uuid.UUID(tid).bytes,receiving_host()


def validate(request,expected):
    if len(request)!=REQUEST.size:
        raise L.PluginError("Invalid transfer request.")
    tx,thread,host_id,deadline,public=REQUEST.unpack(request)
    now=int(time.time())
    if not now<deadline<=now+TTL+120:
        raise L.PluginError("Transfer expired or clocks differ. Start again.")
    if thread!=expected[0] or expected[1] not in (None,host_id):
        raise L.PluginError("This transfer belongs to another device or chat.")
    return tx,deadline,public


def slot(role,tx):
    return PREFIX+role+":"+tx.hex()


def clean(con):
    # Bound retention even if a transfer is abandoned.
    for name,data in con.execute("SELECT name,val FROM kv WHERE name LIKE 'transfer:%'").fetchall():
        if not isinstance(data,bytes) or len(data)<REQUEST.size or REQUEST.unpack_from(data)[3]<=time.time():
            L.put(con,name,None)


def saved(con,role,tx):
    clean(con)
    row=L.get(con,slot(role,tx))
    if not row:
        raise L.PluginError("Transfer expired, cancelled or already used.")
    request=row[:REQUEST.size]
    blob=L.protect(row[REQUEST.size:],True)
    if len(blob)<64 or not hmac.compare_digest(sha(request),blob[:32]):
        raise L.PluginError("The saved transfer does not match.")
    return request,blob[32:64],blob[64:]


def start(device,tid):
    target=binding(device,tid)
    if not L.state()["ready"]:
        raise L.PluginError("Save a project key on this device first.")
    public,private=keybox.pair()
    tx=secrets.token_bytes(16)
    request=REQUEST.pack(tx,*target,int(time.time())+TTL,public)
    with L.db() as con:
        clean(con)
        if L.get(con,"key") is None:
            raise L.PluginError("Key changed. Start again.")
        for name,data in con.execute("SELECT name,val FROM kv WHERE name LIKE 'transfer:send:%'").fetchall():
            if data[16:48]==request[16:48]:
                L.put(con,name,None)
        L.put(con,slot("send",tx),request+L.protect(sha(request)+private))
    return token("Q",request)


def offer(code):
    request=unpack("Q",code)
    tx,_,sender=validate(request,receive_binding())
    public,private=keybox.pair()
    proof=keybox.box(sha(request),private,sender)
    answer=tx+public+proof
    with L.db() as con:
        clean(con)
        if L.get(con,"key") is not None or os.getenv(SERVER_ENV):
            raise L.PluginError("This device already has a key. Nothing was replaced.")
        existing=L.get(con,slot("receive",tx))
        if existing:
            original,_,answer=saved(con,"receive",tx)
            if original!=request:
                raise L.PluginError("Conflicting offer.")
        else:
            L.put(con,slot("receive",tx),request+L.protect(sha(request)+private+answer))
    return {"reply":token("R",answer),"fingerprint":mark(request,answer),
            "answer":"Compare this fingerprint on the sending device. No project key received yet."}


def confirm(label,tid,fingerprint):
    # Interactive only, never a boolean or a command line bypass.
    message=("Copy this PC's saved project key to the selected device?\n\n"
             +label+"\nChat ending in "+tid[-8:]+"\n\n"+fingerprint+
             "\n\nCompare all four groups with the receiving computer. Approve only your own device."
             " This is a permanent copy. It can run API requests and approve new copies after disconnecting."
             " Only an encrypted package will be placed in the remote draft.")
    if host.WINDOWS:
        fn=ctypes.WinDLL("user32").MessageBoxW
        fn.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_uint]
        fn.restype=ctypes.c_int
        return fn(None,message,"Approve device · API in Codex",0x40000|0x10000|0x100|0x30|4)==6
    if host.MAC and not sys.stdin.isatty():
        import mac_settings
        return mac_settings.approve(message)
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise L.PluginError("Approve on the sending computer in a private terminal.")
    print(message,file=sys.stderr)
    return hmac.compare_digest(input("Type the receiving fingerprint to approve  ").strip(),fingerprint)


def reply_prefix(device,tid):
    """Limit a Windows lookup to the active request in this device and thread."""
    target=b"".join(binding(device,tid))
    with L.db() as con:
        clean(con)
        matches=[row[0][:16] for row in con.execute("SELECT val FROM kv WHERE name LIKE 'transfer:send:%'")
                 if row[0][16:48]==target]
    # 21 base64url characters belong entirely to the 16-byte transaction ID.
    return token("R",matches[0])[:27] if len(matches)==1 else None


def validate_reply(device,tid,reply):
    expected=binding(device,tid)
    answer=unpack("R",reply)
    if len(answer)!=120:
        raise L.PluginError("Invalid device reply.")
    tx,recipient=answer[:16],answer[16:48]
    with L.db() as con:
        request,private,_=saved(con,"send",tx)
        revision=L.get(con,"revision_v4",0)
    validate(request,expected)
    if keybox.box(answer[48:],private,recipient,opening=True)!=sha(request):
        raise L.PluginError("Invalid device proof.")
    return request,answer,revision


def seal(device,tid,reply,label):
    request,answer,revision=validate_reply(device,tid,reply)
    tx,recipient=answer[:16],answer[16:48]
    if not confirm(label,tid,mark(request,answer)):
        raise L.PluginError("Cancelled. No key sent.")
    with L.db() as con:
        current,private,_=saved(con,"send",tx)
        validate(current,binding(device,tid))
        if current!=request or L.get(con,"revision_v4",0)!=revision or L.get(con,"key") is None:
            raise L.PluginError("Key or device changed. Start again.")
        key=L.protect(L.get(con,"key"),True)
        if not L.KEY_PATTERN.fullmatch(key.decode("ascii")):
            raise L.PluginError("Invalid saved project key.")
        package=keybox.box(sha(request+answer)+key,private,recipient)
        L.put(con,slot("send",tx),None)
    return token("C",tx+package)


def store_copy(con,key,fingerprint):
    if L.get(con,"key") is not None or os.getenv(SERVER_ENV):
        raise L.PluginError("An existing key is protected. Nothing was replaced.")
    if not L.KEY_PATTERN.fullmatch(key.decode("ascii","replace")):
        raise L.PluginError("Invalid project key.")
    L.put(con,"key",L.protect(key))
    L.put(con,"key_imported",1)
    L.put(con,"revision_v4",L.get(con,"revision_v4",0)+1)
    con.execute("DELETE FROM kv WHERE name LIKE 'transfer:%' OR name LIKE 'relay:%' OR name LIKE 'remote:%' "
                "OR name LIKE 'last:%' OR name LIKE 'speed:%'")
    return {"answer":"Approved copy saved on this device.","fingerprint":fingerprint}


def accept(code):
    package=unpack("C",code)
    tx=package[:16]
    expected=receive_binding()
    with L.db() as con:
        request,private,answer=saved(con,"receive",tx)
        _,_,sender=validate(request,expected)
        plaintext=keybox.box(package[16:],private,sender,opening=True)
        key=plaintext[32:]
        if not hmac.compare_digest(plaintext[:32],sha(request+answer)):
            raise L.PluginError("The encrypted package does not match this approval.")
        return store_copy(con,key,mark(request,answer))


def terminal_share():
    """A headless peer can initiate a transfer from its own private terminal."""
    if not (sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty()):
        raise L.PluginError("Use a private terminal on the sending computer.")
    from urllib.parse import urlsplit,parse_qsl
    import remote
    print("Use a chat link copied from your paired receiving computer.")
    url=input("Codex chat link  ").strip()
    fields=parse_qsl(urlsplit(url).query,keep_blank_values=True)
    if len(fields)!=1 or fields[0][0]!="hostId":
        raise L.PluginError("Use an unmodified link with a device ID.")
    device=fields[0][1]
    tid=remote.parse_link(url,device)
    devices=projects.remote_entries(d.HOME)
    if devices and not any(row[1]==device for row in devices):
        raise L.PluginError("The target is not a saved Remote Control device here.")
    print("Send this public request in that paired chat only.")
    print("@API in Codex remote offer "+start(device,tid))
    reply=input("Public AIC1R_ reply  ").strip()
    package=seal(device,tid,reply,"Device "+L.digest(device)[:6])
    print("Send this one-time encrypted package in the same chat.")
    print("@API in Codex remote-accept "+package)
    return {"answer":"The recipient must accept the encrypted package before it expires."}
