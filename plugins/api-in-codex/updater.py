"""Explicit, per-user updates from the published API in Codex repository."""
from __future__ import annotations

import hashlib
import http.client
import io
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import zipfile

from ledger import PluginError

OWNER = "ae-seol"
REPO = "api-in-codex"
ROOT = Path(__file__).resolve().parent
MANIFEST = ".codex-plugin/plugin.json"
PACKAGE = "plugins/api-in-codex/"
LIMIT = 12 * 1024 * 1024


def _get(host, path, limit):
    conn = http.client.HTTPSConnection(host, timeout=20)
    try:
        conn.request("GET", path, headers={"User-Agent":"API-in-Codex-updater"})
        response = conn.getresponse()
        if response.status != 200:
            raise PluginError(f"Update · GitHub HTTP {response.status}")
        data = response.read(limit + 1)
        if not data or len(data) > limit or response.length:
            raise PluginError("Update · invalid download")
        return data
    finally:
        conn.close()


def _version(raw):
    manifest = json.loads(raw)
    version = manifest.get("version")
    if manifest.get("name") != REPO or not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", str(version)):
        raise PluginError("Update · unexpected package")
    return version, tuple(map(int, version.split(".")))


def _object(kind, data):
    # Match GitHub's Git object IDs for ordinary files and subtrees.
    return hashlib.sha1(kind + b" " + str(len(data)).encode() + b"\0" + data).digest()


def _tree_id(tree):
    def order(k):
        return (k + ("/" if isinstance(tree[k], dict) else "")).encode("utf-8")
    parts = []
    for key in sorted(tree, key=order):
        value = tree[key]
        folder = isinstance(value, dict)
        parts.append((b"40000 " if folder else b"100644 ") + key.encode("utf-8") + b"\0" +
                     (_tree_id(value) if folder else value))
    return _object(b"tree", b"".join(parts))


def _verified_files(raw, commit, expected_tree):
    files, tree, seen = {}, {}, set()
    total = 0
    prefix = REPO + "-" + commit + "/"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist()) > 500:
            raise PluginError("Update · unexpected archive size")
        for info in archive.infolist():
            if not info.filename.startswith(prefix):
                raise PluginError("Update · unexpected archive root")
            if info.is_dir():
                continue
            name = info.filename[len(prefix):]
            parts = name.split("/")
            mode = info.external_attr >> 16
            if (len(parts) > 12 or len(name) > 200 or name.casefold() in seen
                    or stat.S_ISLNK(mode) or info.file_size > LIMIT
                    or any(not re.fullmatch(r"[a-zA-Z0-9_. -]{1,96}", p)
                           or p.endswith((" ", ".")) or p.startswith(" ")
                           or p.casefold() == ".git"
                           or re.match(r"(?i)^(con|prn|nul|aux|com[0-9]|lpt[0-9])(?:\.|$)", p)
                           for p in parts)):
                raise PluginError("Update · unsafe archive entry")
            seen.add(name.casefold())
            total += info.file_size
            if total > 32 * 1024 * 1024:
                raise PluginError("Update · archive too large")
            data = archive.read(info)
            # GitHub archives apply the repository's eol=crlf rule to Install.cmd.
            # Use the canonical LF blob. The updater invokes install.py directly.
            if name == "Install.cmd":
                data = data.replace(b"\r\n", b"\n")
            node = tree
            for p in parts[:-1]:
                node = node.setdefault(p, {})
                if not isinstance(node, dict):
                    raise PluginError("Update · invalid archive path")
            if parts[-1] in node:
                raise PluginError("Update · duplicate archive path")
            node[parts[-1]] = _object(b"blob", data)
            files[name] = data
    if _tree_id(tree).hex() != expected_tree:
        raise PluginError("Update · Git tree mismatch")
    return files


def release():
    ref = json.loads(_get("api.github.com", f"/repos/{OWNER}/{REPO}/commits/main", 4 * 1024 * 1024))
    commit, tree = ref["sha"], ref["commit"]["tree"]["sha"]
    if not all(isinstance(item, str) and re.fullmatch("[0-9a-f]{40}", item) for item in (commit, tree)):
        raise PluginError("Update · invalid revision")
    raw = _get("codeload.github.com", f"/{OWNER}/{REPO}/zip/{commit}", LIMIT)
    return _verified_files(raw, commit, tree)


def update():
    try:
        current, local = _version((ROOT / MANIFEST).read_bytes())
        files = release()
        version, remote = _version(files[PACKAGE + MANIFEST])
        if remote <= local:
            return {"answer": f"API · v{current} · up to date"}
        with tempfile.TemporaryDirectory(prefix="api-in-codex-update-") as directory:
            root = Path(directory).resolve()
            for name, data in files.items():
                if not (name in ("install.py", ".agents/plugins/marketplace.json") or name.startswith(PACKAGE)):
                    continue
                target = root / name
                if not target.resolve().is_relative_to(root):
                    raise PluginError("Update · invalid destination")
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as output:
                    output.write(data)
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                                     str(root/"install.py"), "install-quiet"],
                                    cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=240, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:
                raise PluginError("Update · install failed · close Settings and run Install.cmd")
        return {"answer": f"API · v{current} → v{version} · open a new chat"}
    except PluginError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, OSError, subprocess.SubprocessError,
            zipfile.BadZipFile, http.client.HTTPException) as exc:
        raise PluginError("Update · could not verify or install the release") from exc
