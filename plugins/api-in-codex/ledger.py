"""Windows-only key storage and one-dispatch-per-Codex-turn bookkeeping."""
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

HOME = Path(os.environ["LOCALAPPDATA"]) / "API in Codex"
MODELS = ("gpt-6.2-sol", "gpt-6.3-astra", "gpt-6.2-astra")
SECRET = re.compile(r"(?i)\b(?:sk-[\w-]{15,}|gh[pousr]_[\w-]{20,}|Bearer\s+[\w.-]{16,}|AKIA[A-Z0-9]{16}|-----BEGIN [^-\r\n]*PRIVATE KEY-----)")


class PluginError(Exception):
    pass


class Blob(ct.Structure):
    _fields_ = [("length", wintypes.DWORD), ("data", ct.c_void_p)]


def protect(value: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        raise PluginError("Key storage requires Windows.")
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
    HOME.mkdir(parents=True, exist_ok=True)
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


def _state(con):
    # The first save explicitly opts in to the new tool-capable version.
    # Existing v0.3 keys remain encrypted until then.
    cfg = json.loads(get(con, "settings_v1", "{}"))
    old = json.loads(get(con, "settings", "{}"))
    key = get(con, "key") is not None
    summary = json.loads(get(con, "last_tokens", "{}")).get("summary", "")
    if not summary.startswith(("Input ", "Token usage")):
        summary = "No token usage recorded yet."
    return {
        "key": key,
        "ready": key and bool(cfg),
        "revision": get(con, "revision_v4", 0),
        "model": cfg.get("model", old.get("model", MODELS[0])),
        "history": cfg.get("history", old.get("history", "single")),
        "summary": summary,
    }


def state():
    with db() as con:
        return _state(con)


def preferences(data):
    """Private stdin channel from the settings window. Never return key material."""
    with db() as con:
        s = _state(con)
        if data.get("revision") != s["revision"]:
            raise PluginError("Settings changed in another window. Reopen settings and try again.")
        if con.execute("SELECT 1 FROM calls WHERE state='pending' AND created>?",
                       (int(time.time()) - 900,)).fetchone():
            raise PluginError("An API request is in progress. Wait for it to finish before saving.")
        if data.get("action") == "forget":
            con.execute("DELETE FROM kv")
            con.execute("DELETE FROM calls")
        elif data.get("action") == "save":
            key = str(data.get("key", "")).strip()
            if key:
                if not re.fullmatch(r"sk-proj-[A-Za-z0-9_-]{16,480}", key):
                    raise PluginError("Enter a project key starting with sk-proj-. Admin keys are not supported.")
                put(con, "key", protect(key.encode("ascii")))
                put(con, "last_tokens", None)
            elif not s["key"]:
                raise PluginError("Enter a project API key.")
            if data.get("model") not in MODELS or data.get("history") not in ("all", "single"):
                raise PluginError("Check the selected model and context.")
            put(con, "settings_v1", encode(dict(model=data["model"], history=data["history"])))
            con.execute("DELETE FROM kv WHERE name LIKE 'mode:%' OR name IN ('settings','reply')")
        else:
            raise PluginError("Unknown settings action.")
        put(con, "revision_v4", s["revision"] + 1)
        return _state(con)


def begin(rid, revision):
    """Reserve before network I/O. A network failure must not replay the turn."""
    with db() as con:
        s = _state(con)
        if not s["ready"] or revision != s["revision"]:
            raise PluginError("Settings changed. Nothing was sent.")
        uid = digest(rid)
        if con.execute("SELECT 1 FROM calls WHERE id=?", (uid,)).fetchone():
            raise PluginError("This request was already processed. No duplicate was sent.")
        key = protect(get(con, "key"), True).decode("ascii")
        con.execute("INSERT INTO calls VALUES (?,?,0,'pending')", (uid, int(time.time())))
    return key


def finish(rid, status, summary=None):
    with db() as con:
        updated = con.execute("UPDATE calls SET state=? WHERE id=? AND state='pending'",
                              (status, digest(rid)))
        if updated.rowcount and summary:
            put(con, "last_tokens", encode({"summary": summary}))
