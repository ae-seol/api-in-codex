"""The small host-specific part of the launcher and server."""
from __future__ import annotations

import os
import stat
from pathlib import Path
import subprocess
import sys

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def safe_folder(path):
    """Check the owned folder, allowing equivalent Windows names for its ancestors."""
    try:
        if not path.is_absolute() or path.is_symlink():
            return False
        before=path.stat(follow_symlinks=False)
        if not stat.S_ISDIR(before.st_mode):
            return False
        if WINDOWS:
            # Refuse junctions and symlinks at this component even if they
            # resolve to the same file. An 8.3 ancestor is not a redirect.
            if getattr(before,"st_file_attributes",0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:
                tag=getattr(before,"st_reparse_tag",0)
                if not tag or tag&0x20000000:
                    return False
            if not os.path.samestat(before,path.stat()):
                return False
            # Keep using the caller's namespace. Resolving a Windows container
            # path may produce a device path that is not addressable from it.
            return True
        return path.resolve(strict=True)==path.absolute() and before.st_uid==os.getuid()
    except (OSError,RuntimeError):
        return False


def data_dir():
    if WINDOWS:
        return Path(os.environ["LOCALAPPDATA"]) / "API in Codex"
    if MAC:
        return Path.home() / "Library" / "Application Support" / "API in Codex"
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")
    return (root if root.is_absolute() else Path.home()/".local/share") / "api-in-codex"


def mac_bundles():
    for folder in (Path("/Applications"),Path.home()/"Applications"):
        for app in ("ChatGPT.app","Codex.app"):
            yield folder/app


def bundled_cli(bundle):
    resources=bundle/"Contents/Resources"
    return (resources/"codex-cli/CodexCLI.app/Contents/MacOS/codex",resources/"codex")


def codex_path(*exclude):
    """Use the same CLI lookup for installation and later headless runs."""
    excluded=[Path(p).resolve() for p in exclude]
    cwd=Path.cwd().resolve()
    folders=[Path(p.strip('"')) for p in os.get_exec_path() if p]
    if WINDOWS:
        local=Path(os.environ["LOCALAPPDATA"])
        desktop=local/"OpenAI/Codex/bin"
        candidates=[local/"Programs/OpenAI/Codex/bin/codex.exe",desktop/"codex.exe"]
        candidates.extend(p/"codex.exe" for p in folders if p.drive.endswith(":"))
        if desktop.is_dir():
            candidates.extend(sorted(desktop.glob("*/codex.exe"),key=lambda p:p.stat().st_mtime_ns,reverse=True))
    else:
        candidates=[p/"codex" for p in folders]
        if MAC:
            candidates.extend(cli for bundle in mac_bundles() for cli in bundled_cli(bundle))
    for p in candidates:
        if (p.is_absolute() and p.is_file() and os.access(p,os.X_OK)
                and p.parent.resolve()!=cwd and not any(p.resolve().is_relative_to(root) for root in excluded)):
            return p
    return None


def lock_file(handle):
    handle.seek(0)
    if WINDOWS:
        import msvcrt
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
