"""Per-turn request bookkeeping and Windows key storage."""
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
import model_catalog as catalog
import platform_support as host

HOME = host.data_dir()
MODELS = catalog.FALLBACK
SPEEDS = {"default": "Standard", "fast": "Fast", "ultrafast": "Ultrafast"}
KEY_PATTERN = re.compile(r"sk-proj-[A-Za-z0-9_-]{16,480}")
SECRET = re.compile(r"(?i)\b(?:sk-[\w-]{15,}|gh[pousr]_[\w-]{20,}|Bearer\s+[\w.-]{16,}|AKIA[A-Z0-9]{16}|-----BEGIN [^-\r\n]*PRIVATE KEY-----)")


class PluginError(Exception):
    pass


def validate_processing(model, service_tier, effort):
    if not catalog.supported(model):
        raise PluginError("Invalid GPT model.")
    choices = catalog.options(model)
    if service_tier not in choices["speeds"]:
        raise PluginError("Speed unavailable for this model.")
    if effort not in choices["efforts"]:
        raise PluginError("Effort unavailable for this model.")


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


def _state(con):
    cfg = json.loads(get(con, "settings_v1", "{}"))
    old = json.loads(get(con, "settings", "{}"))
    key = get(con, "key") is not None
    summary = json.loads(get(con, "last_tokens", "{}")).get("summary", "")
    if not summary.startswith(("Input ", "Token usage")):
        summary = "No token usage recorded yet."
    if not host.WINDOWS:
        # The portable preview never stores a secret, an image reference or a context window.
        available = host.has_project_key()
        model = os.getenv("API_IN_CODEX_MODEL", MODELS[0])
        images = os.getenv("API_IN_CODEX_IMAGES", "off")
        if images not in ("off", "request", "attached"):
            raise PluginError("Invalid API_IN_CODEX_IMAGES.")
        validate_processing(model, "default", "default")
        return dict(key=available, ready=available, revision=0, model=model, history="single",
                    images=images, service_tier="default", effort="default", summary=summary)
    return {
        "key": key,
        "ready": key and bool(cfg),
        "revision": get(con, "revision_v4", 0),
        "model": cfg.get("model", old.get("model", MODELS[0])),
        # Match v0.5.0: explicit Standard tier and no reasoning override.
        "service_tier": cfg.get("service_tier", "default"),
        "effort": cfg.get("effort", "default"),
        "history": cfg.get("history", old.get("history", "single")),
        "images": cfg.get("images", "off"),
        "summary": summary,
    }


def state():
    with db() as con:
        return _state(con)


def settings_view():
    with db() as con:
        s = _state(con)
        ids = json.loads(get(con, "model_ids", "[]"))
        return dict(s, models=catalog.menu(ids, s["model"]), cached=bool(ids))


def refresh_models(data, fetch):
    """A new key stays ephemeral until Save. Never hold SQLite open during I/O."""
    provided = str(data.get("key", "")).strip()
    with db() as con:
        s = _state(con)
        if data.get("revision") != s["revision"]:
            raise PluginError("Reopen settings.")
        if provided:
            if not KEY_PATTERN.fullmatch(provided):
                raise PluginError("Check project key.")
            key = provided
        elif s["key"] and host.WINDOWS:
            key = protect(get(con, "key"), True).decode("ascii")
        elif s["key"]:
            key = host.project_key()
        else:
            raise PluginError("Enter a project key.")
    try:
        ids = catalog.discover(fetch(key))
    finally:
        del key
    if not ids:
        raise PluginError("No GPT models found.")
    with db() as con:
        if _state(con)["revision"] != s["revision"]:
            raise PluginError("Reopen settings.")
        if not provided:
            put(con, "model_ids", encode(ids))
    return {"models": catalog.menu(ids, s["model"]), "listed": ids}


def preferences(data):
    """Private stdin channel from the settings window. Never return key material."""
    if not host.WINDOWS:
        raise PluginError(host.setup_hint())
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
            model = data.get("model")
            tier = data.get("service_tier", s["service_tier"])
            effort = data.get("effort", s["effort"])
            validate_processing(model, tier, effort)
            if data.get("history") not in ("all", "single", "full"):
                raise PluginError("Invalid context.")
            images = data.get("images", s["images"])
            if images not in ("off", "request", "attached"):
                raise PluginError("Invalid image setting.")
            key = str(data.get("key", "")).strip()
            if key:
                if not KEY_PATTERN.fullmatch(key):
                    raise PluginError("Enter a project key starting with sk-proj-. Admin keys are not supported.")
                put(con, "key", protect(key.encode("ascii")))
                put(con, "last_tokens", None)
                put(con, "model_ids", None)
                con.execute("DELETE FROM kv WHERE name LIKE 'window:%' OR name LIKE 'trend:%'")
            elif not s["key"]:
                raise PluginError("Enter a project API key.")
            if key or images == "off":
                con.execute("DELETE FROM kv WHERE name LIKE 'image:%'")
            put(con, "settings_v1", encode(dict(model=model, history=data["history"],
                                               service_tier=tier, effort=effort, images=images)))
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
        key = (protect(get(con, "key"), True).decode("ascii") if host.WINDOWS
               else host.project_key())
        if not KEY_PATTERN.fullmatch(key):
            raise PluginError("API · project key required")
        con.execute("INSERT INTO calls VALUES (?,?,0,'pending')", (uid, int(time.time())))
    return key


def finish(rid, status, summary=None):
    with db() as con:
        updated = con.execute("UPDATE calls SET state=? WHERE id=? AND state='pending'",
                              (status, digest(rid)))
        if updated.rowcount and summary:
            put(con, "last_tokens", encode({"summary": summary}))
