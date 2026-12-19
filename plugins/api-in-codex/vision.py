"""Opt-in image input. Only structured local references from this thread are eligible."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import re

from artifacts import image_extension
import ledger as L

MAX_BYTES = 20 * 1024 * 1024
MAX_IMAGES = 4
TYPES = {".png": "png", ".jpg": "jpeg", ".webp": "webp"}
MISSING = "Image unavailable · reattach a PNG, JPEG or WebP"


def _sources(content):
    result = []
    for p in content:
        if not isinstance(p, dict):
            continue
        if p.get("type") in ("localImage", "local_image", "LocalImage"):
            result.append(("file", p.get("path")))
        elif p.get("type") in ("image", "Image", "input_image"):
            result.append(("url", p.get("url") or p.get("image_url")))
    return result


def _file(value):
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise L.PluginError(MISSING)
    if os.name == "nt" and (not re.match(r"^[A-Za-z]:[\\/]", value) or ":" in value[2:]):
        raise L.PluginError(MISSING)
    if os.name != "nt" and value.startswith("//"):
        raise L.PluginError(MISSING)
    path = Path(value)
    if path.suffix.lower() not in (".png", ".webp", ".jpg", ".jpeg"):
        raise L.PluginError(MISSING)
    try:
        if path.is_symlink() or not path.is_file() or (os.name=="nt" and path.resolve(strict=True) != path):
            raise L.PluginError(MISSING)
        with path.open("rb") as src:
            return src.read(MAX_BYTES + 1)
    except (OSError, ValueError, RuntimeError):
        raise L.PluginError(MISSING) from None


def _bytes(source):
    mode, value = source
    if mode == "file":
        return _file(value)
    if mode == "generated":
        data = _file(value["path"])
        if hashlib.sha256(data).hexdigest() != value["sha256"]:
            raise L.PluginError("Image changed · reattach it")
        return data
    if not isinstance(value, str) or len(value) > MAX_BYTES * 4 // 3 + 100:
        raise L.PluginError(MISSING)
    if value.startswith("data:"):
        header, _, value = value.partition(",")
        if header not in ("data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"):
            raise L.PluginError(MISSING)
    elif mode != "inline":
        # Never download URLs or reuse IDs from a separate account.
        raise L.PluginError(MISSING)
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise L.PluginError(MISSING) from None


def encode_images(sources):
    if len(sources) > MAX_IMAGES:
        raise L.PluginError("Attach up to four images.")
    images, size = [], 0
    for src in sources:
        data = _bytes(src)
        size += len(data)
        if size > MAX_BYTES:
            raise L.PluginError("Image limit · 20 MiB")
        ext = image_extension(data)
        if ext not in TYPES:
            raise L.PluginError(MISSING)
        images.append({"type":"input_image", "image_url":"data:image/" + TYPES[ext] +
                       ";base64," + base64.b64encode(data).decode("ascii")})
    return images


def remember_output(thread, turn, files, revision):
    image = next((f for f in reversed(files) if f.get("kind") == "image"), None)
    if not image:
        return
    try:
        data = _file(image["path"])
        if len(data) > MAX_BYTES:
            raise L.PluginError(MISSING)
        result = {"turn":turn, "path":image["path"], "sha256":hashlib.sha256(data).hexdigest()}
    except (L.PluginError, OSError):
        # An inaccessible new output must not make us silently send an older image.
        result = {"turn":turn, "path":None, "sha256":""}
    with L.db() as con:
        if L.get(con, "revision_v4", 0) == revision:
            L.put(con, "image:" + L.digest(thread), L.protect(L.encode(result)))


def select(path, thread, turn, item_id, setting, explicit):
    if setting == "off":
        if explicit:
            raise L.PluginError("Images off · enable in setup")
        return []
    if setting == "request" and not explicit:
        return []
    last_output = {}
    if explicit:
        with L.db() as con:
            saved = L.get(con, "image:" + L.digest(thread))
            if saved:
                last_output = json.loads(L.protect(saved, True))
    current, previous = [], []
    active = owner = None
    ended = False
    found = False
    with path.open("rb") as stream:
        for raw in stream:
            if b'"event_msg"' not in raw and b'"session_meta"' not in raw:
                continue
            event = json.loads(raw)
            p = event.get("payload") or {}
            if event.get("type") == "session_meta":
                owner = p.get("id")
                if owner != thread:
                    raise L.PluginError("Thread mismatch.")
            if event.get("type") != "event_msg":
                continue
            typ = p.get("type")
            if typ == "task_started":
                active, ended = p.get("turn_id"), False
                if last_output and last_output.get("turn") == active:
                    previous = [("generated",last_output)]
            elif typ in ("task_complete", "turn_aborted"):
                ended = True
            elif typ in ("thread_rolled_back","turn_reverted","thread_reverted"):
                raise L.PluginError("Conversation changed · reattach the image")
            elif typ == "item_completed":
                if p.get("thread_id") not in (None, thread):
                    raise L.PluginError("Thread mismatch.")
                item = p.get("item") or {}
                kind = item.get("type")
                tid = p.get("turn_id") or active
                if kind in ("userMessage", "UserMessage"):
                    attached = _sources(item.get("content") or [])
                    if tid == turn and (item_id is None or item.get("id") == item_id):
                        found, current = True, attached
                    elif attached and last_output.get("turn") != tid:
                        previous = attached
                elif kind in ("imageGeneration", "ImageGeneration") and tid != turn:
                    saved_path = item.get("savedPath") or item.get("saved_path")
                    if item.get("status") in ("completed", "Completed", "done"):
                        previous = [("file", saved_path)] if saved_path else [("inline", item.get("result"))]
            elif typ == "user_message" and item_id is None:
                attached = [("file", s) for s in (p.get("local_images") or [])]
                attached.extend(("url", s) for s in (p.get("images") or []))
                if active == turn and not found:
                    current = attached
                elif active != turn and attached and last_output.get("turn") != active:
                    previous = attached
    if owner != thread or active != turn or ended:
        raise L.PluginError("Conversation changed · nothing sent")
    if current:
        return current
    if explicit:
        if not previous:
            raise L.PluginError(MISSING)
        return previous[-1:]
    return []
