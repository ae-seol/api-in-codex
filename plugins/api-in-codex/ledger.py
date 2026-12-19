"""Per-user project key storage and per-request bookkeeping."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import platform_support as host

HOME = host.data_dir()
KEY_PATTERN = re.compile(r"sk-proj-[A-Za-z0-9_-]{16,480}")
SECRET = re.compile(r"(?i)\b(?:sk-[\w-]{15,}|gh[pousr]_[\w-]{20,}|Bearer\s+[\w.-]{16,}|AKIA[A-Z0-9]{16}|-----BEGIN [^-\r\n]*PRIVATE KEY-----)")


class PluginError(Exception):
    pass


class Blob(ct.Structure):
    _fields_ = [("length", wintypes.DWORD), ("data", ct.c_void_p)]


def protect(value: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        import keybox
        return keybox.local_protect(value,decrypt)
    raw = ct.create_string_buffer(value)
    source = Blob(len(value), ct.addressof(raw))
    out = Blob()
    api = ct.WinDLL("crypt32", use_last_error=True)
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    fn.argtypes = [ct.POINTER(Blob), ct.c_void_p, ct.c_void_p, ct.c_void_p, ct.c_void_p,
                   wintypes.DWORD, ct.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    free = ct.WinDLL("kernel32").LocalFree
    free.argtypes = [ct.c_void_p]
    free.restype = ct.c_void_p
    try:
        if not fn(ct.byref(source), None, None, None, None, 1, ct.byref(out)):
            raise PluginError("Windows could not open the key. Use the account that saved it.")
        return ct.string_at(out.data, out.length)
    finally:
        ct.memset(ct.addressof(raw), 0, len(raw))
        if out.data:
            ct.memset(out.data, 0, out.length)
            free(out.data)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


@contextmanager
def db():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    con = sqlite3.connect(HOME / "settings.sqlite3", timeout=5)
    try:
        con.execute("PRAGMA secure_delete=ON")
        con.execute("BEGIN IMMEDIATE")
        con.execute("CREATE TABLE IF NOT EXISTS kv (name TEXT PRIMARY KEY, val BLOB)")
        con.execute("CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, created INTEGER, amount INTEGER, state TEXT)")
        yield con
        con.commit()
    finally:
        con.close()


def get(con, name, default=None):
    row = con.execute("SELECT val FROM kv WHERE name=?", (name,)).fetchone()
    return row[0] if row else default


def put(con, name, value):
    if value is None:
        con.execute("DELETE FROM kv WHERE name=?", (name,))
    else:
        con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (name, value))


THREAD = re.compile(r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}")


def _state(con):
    saved=get(con,"key") is not None
    return {"revision":get(con,"revision_v4",0),"ready":saved,"key":saved}


def state():
    with db() as con:
        return _state(con)


def preferences(data):
    with db() as con:
        s=_state(con)
        if data.get("revision")!=s["revision"]:
            raise PluginError("Settings changed. Reopen this window.")
        if con.execute("SELECT 1 FROM calls WHERE state='pending' AND created>?",
                       (int(time.time())-900,)).fetchone():
            raise PluginError("Wait for the active API request to finish.")
        if data.get("action")=="forget":
            put(con,"key",None)
        elif data.get("action")=="save":
            key=str(data.get("key","")).strip()
            if not KEY_PATTERN.fullmatch(key):
                raise PluginError("Enter a project key starting with sk-proj-.")
            put(con,"key",protect(key.encode("ascii")))
        else:
            raise PluginError("Unknown settings action.")
        con.execute("DELETE FROM kv WHERE name LIKE 'linked:%' OR name LIKE 'transfer:%' OR name LIKE 'relay:%' OR name LIKE 'remote:%' "
                    "OR name LIKE 'last:%' OR name LIKE 'speed:%'")
        put(con,"key_imported",None)
        # Invalidate legacy replay and routing data when the credential changes.
        con.execute("DELETE FROM kv WHERE name LIKE 'route:v1:%' OR name LIKE 'window:%' "
                    "OR name LIKE 'trend:%' OR name LIKE 'image:%' OR name IN ('model_ids','last_tokens')")
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lead_runs'").fetchone():
            con.execute("DELETE FROM lead_runs")
        put(con,"revision_v4",s["revision"]+1)


def begin(rid,revision):
    with db() as con:
        s=_state(con)
        if not s["ready"] or revision!=s["revision"]:
            raise PluginError("Check your API key in Settings.")
        key=protect(get(con,"key"),True).decode("ascii")
        if not KEY_PATTERN.fullmatch(key):
            raise PluginError("Project key required.")
        con.execute("INSERT INTO calls VALUES (?,?,0,'pending')",(digest(rid),int(time.time())))
    return key


def finish(rid,status):
    with db() as con:
        con.execute("UPDATE calls SET state=? WHERE id=? AND state='pending'",(status,digest(rid)))
