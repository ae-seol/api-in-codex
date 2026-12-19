"""Host-specific paths and optional, read-only macOS Keychain access."""
from __future__ import annotations

import getpass
import os
from pathlib import Path
import subprocess
import sys

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def data_dir():
    if WINDOWS:
        return Path(os.environ["LOCALAPPDATA"]) / "API in Codex"
    if MAC:
        return Path.home() / "Library" / "Application Support" / "API in Codex"
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")
    return (root if root.is_absolute() else Path.home()/".local/share") / "api-in-codex"


def _keychain(read):
    if not MAC:
        return None
    args = ["/usr/bin/security", "find-generic-password", "-s", "API in Codex",
            "-a", getpass.getuser()]
    if read:
        args.append("-w")
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE if read else subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return result.stdout.decode("utf-8", errors="replace").strip() if read else True


def has_project_key():
    return bool(os.environ.get("OPENAI_API_KEY") or _keychain(False))


def project_key():
    return os.environ.get("OPENAI_API_KEY") or _keychain(True) or ""


def setup_hint():
    if MAC:
        return "API · use Keychain Access (API in Codex, your macOS username) or OPENAI_API_KEY"
    return "API · set OPENAI_API_KEY before launching Codex"
