"""Install or verify this checkout for the current user via Codex CLI."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "plugins" / "api-in-codex"
sys.path.insert(0, str(SOURCE))
import platform_support as host

DATA = host.data_dir()
CATALOG = DATA / "catalog"
MARKER = CATALOG / ".api-in-codex"
OWNER = "API in Codex local marketplace 1"
MARKET = "api-in-codex-local"
SELECTOR = "api-in-codex@" + MARKET
META = Path(".agents/plugins/marketplace.json")
PLUGIN = ".codex-plugin/plugin.json"
FILES = (PLUGIN, "api_in_codex.py", "ledger.py", "openai_api.py", "platform_support.py",
         "updater.py", "assets/app.svg", "desktop.py", "native.py", "projects.py", "handoff.py",
         "remote.py", "server_run.py", "device_keys.py", "keybox.py",
         "skills/api-in-codex/SKILL.md", "skills/api-in-codex/agents/openai.yaml",
         "skills/api-in-codex-setup/SKILL.md", "skills/api-in-codex-setup/agents/openai.yaml")
if host.WINDOWS:
    FILES += ("API in Codex.exe", "ApiInCodexHost.exe")


def find_codex():
    folders = [Path(p.strip('"')) for p in os.get_exec_path() if p]
    if host.WINDOWS:
        desktop = Path(os.environ["LOCALAPPDATA"]) / "OpenAI/Codex/bin"
        choices = [Path(os.environ["LOCALAPPDATA"]) / "Programs/OpenAI/Codex/bin/codex.exe",desktop / "codex.exe"]
        choices += [p/"codex.exe" for p in folders if p.is_absolute()]
        if desktop.is_dir():
            choices += sorted(desktop.glob("*/codex.exe"), key=lambda f:f.stat().st_mtime_ns,
                              reverse=True)
        choices += [p/"codex.cmd" for p in folders if p.is_absolute()]
    else:
        choices = [p/"codex" for p in folders if p.is_absolute()]
        if host.MAC:
            choices += [base/app/"Contents/Resources/codex"
                        for base in (Path("/Applications"), Path.home()/"Applications")
                        for app in ("Codex.app", "ChatGPT.app")]
    for candidate in choices:
        if (candidate.is_file() and os.access(candidate, os.X_OK)
                and not candidate.resolve().is_relative_to(ROOT)
                and not candidate.resolve().is_relative_to(CATALOG.resolve())):
            return candidate
    raise RuntimeError("Codex not found. Install a plugin-capable Codex CLI and check PATH.")


def run(*args, read=False):
    # Use a stable directory outside the checkout so a repo-scoped marketplace is not
    # mistaken for one registered for the current Windows user.
    result = subprocess.run([str(find_codex()), "plugin", *args], cwd=DATA,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=100,
                            creationflags=host.NO_WINDOW)
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()[-900:]
        raise RuntimeError(f"codex plugin {' '.join(args[:2])} failed. {detail}")
    if read:
        return json.loads(result.stdout)


def registered():
    info = run("marketplace", "list", "--json", read=True)
    for row in info.get("marketplaces", []) if isinstance(info, dict) else info:
        if row["name"] == MARKET:
            if Path(row["root"]).resolve() != CATALOG.resolve():
                raise RuntimeError("Another catalog already owns api-in-codex-local. No registration changed.")
            return True
    return False


def shortcut(cached=None):
    """Local Start Menu launcher, with no service or keyboard monitoring."""
    if not host.WINDOWS:
        return
    home=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").resolve()
    if home!=(Path.home()/".codex").resolve():
        return
    target=str(cached/"API in Codex.exe") if cached else ""
    env=dict(os.environ,API_IN_CODEX_SHORTCUT_TARGET=target,
             API_IN_CODEX_SHORTCUT_ROOT=str(home/"plugins/cache"/MARKET/"api-in-codex"))
    shell=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    # No command string is built from project paths or URL parameters.
    script=r"""
$ErrorActionPreference="Stop"
$folder=[Environment]::GetFolderPath('Programs')
if(-not $folder){exit 1}
$file=Join-Path $folder 'API in Codex.lnk'
$link=(New-Object -ComObject WScript.Shell).CreateShortcut($file)
$label="API in Codex - Project picker"
if(Test-Path -LiteralPath $file) {
    if($link.Description -ne $label -or -not $link.TargetPath.StartsWith(
            ($env:API_IN_CODEX_SHORTCUT_ROOT+'\'),[StringComparison]::OrdinalIgnoreCase)){exit 2}
}
if(-not $env:API_IN_CODEX_SHORTCUT_TARGET) {
    if(Test-Path -LiteralPath $file){Remove-Item -LiteralPath $file}
    exit
}
$link.TargetPath=$env:API_IN_CODEX_SHORTCUT_TARGET
$link.WorkingDirectory=[Environment]::GetFolderPath('MyDocuments')
$link.Description=$label
$link.Arguments='--projects'
$link.Save()
"""
    try:
        result=subprocess.run([str(shell),"-NoProfile","-NonInteractive","-Command",script],
                              env=env,stdin=subprocess.DEVNULL,capture_output=True,
                              creationflags=host.NO_WINDOW,timeout=15)
        if result.returncode:
            print("Start Menu shortcut unchanged. Use the installed settings window.")
    except (OSError,subprocess.TimeoutExpired):
        print("Start Menu shortcut unavailable. Use the installed settings window.")


def check_directory(path):
    if not path.resolve().is_relative_to(CATALOG.resolve()):
        raise RuntimeError("Unexpected destination outside the managed catalog.")


def replace_manifest(contents):
    meta = CATALOG / META
    check_directory(meta)
    meta.parent.mkdir(exist_ok=True, parents=True)
    temporary = meta.with_name("manifest-" + uuid.uuid4().hex + ".tmp")
    with temporary.open("xb") as handle:
        handle.write(contents)
    temporary.replace(meta)


def read_package():
    meta = json.loads((ROOT / META).read_bytes())
    if (meta.get("name") != MARKET or len(meta["plugins"]) != 1
            or meta["plugins"][0].get("name") != "api-in-codex"
            or meta["plugins"][0]["source"] != {"source":"local", "path":"./plugins/api-in-codex"}):
        raise RuntimeError("Unexpected marketplace definition.")
    content = {}
    for name in FILES:
        src = SOURCE / name
        if not src.is_file() or not src.resolve().is_relative_to(SOURCE.resolve()):
            raise RuntimeError(f"Missing or unsafe {name}. Extract the full ZIP or clone the full repository.")
        content[name] = src.read_bytes()
    plugin = json.loads(content[PLUGIN])
    if plugin["name"] != "api-in-codex" or plugin["version"] != "0.13.2":
        raise RuntimeError("Installer and plugin versions do not match.")
    fingerprint = sha256(b"".join(sha256(content[f]).digest() for f in FILES)).hexdigest()[:16]
    rel = "./plugins/api-in-codex-" + plugin["version"] + "-" + fingerprint
    meta["plugins"][0]["source"]["path"] = rel
    return content, CATALOG / rel, json.dumps(meta).encode(), plugin["version"]


def verify(content, target, version):
    if not registered():
        raise RuntimeError("API in Codex marketplace registration was not found.")
    rows = run("list", "--marketplace", MARKET, "--json", read=True)["installed"]
    row = next((r for r in rows if r["pluginId"] == SELECTOR), None)
    if not row or not row["installed"] or not row["enabled"] or row["version"] != version:
        raise RuntimeError("API in Codex is not installed and enabled at the expected version.")
    if Path(row["source"]["path"]).resolve() != target.resolve():
        raise RuntimeError("Codex is still using a different copy of the plugin.")
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    cached = home / "plugins/cache" / MARKET / "api-in-codex" / version
    for path in (target, cached):
        for name, data in content.items():
            file = path / name
            if not file.is_file() or file.read_bytes() != data:
                raise RuntimeError("The installed file does not match this release: " + name)
    cmd = ([str(cached/"ApiInCodexHost.exe")] if host.WINDOWS else
           [sys.executable, "-I", "-B", "-X", "utf8", str(cached/"api_in_codex.py")])
    result = subprocess.run(cmd + ["status"], cwd=DATA,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=35,
                            creationflags=host.NO_WINDOW)
    if result.returncode or not json.loads(result.stdout).get("answer"):
        raise RuntimeError("The installed plugin failed its local status check.")
    print(f"Verified {SELECTOR} {version}: registered, installed, enabled, and ready for local commands.")
    return cached


def install(content, target, manifest, version):
    previous = (CATALOG / META).read_bytes() if (CATALOG / META).exists() else None
    exists = registered()
    if not MARKER.exists():
        CATALOG.mkdir(parents=True, exist_ok=False)
        MARKER.write_text(OWNER, "utf-8")
    check_directory(target)
    for name, data in content.items():
        dest = target / name
        check_directory(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            if dest.read_bytes() != data:
                raise RuntimeError("An existing file was modified. Refusing to overwrite " + name)
            continue
        with dest.open("xb") as stream:
            stream.write(data)
    extras = [f for f in target.rglob("*") if f.is_file()
              and f.relative_to(target).as_posix() not in content]
    if extras:
        raise RuntimeError("The managed plugin directory has unexpected contents.")
    if exists and previous == manifest:
        try:
            return verify(content, target, version)
        except RuntimeError:
            pass
    added = False
    try:
        replace_manifest(manifest)
        if not exists:
            run("marketplace", "add", str(CATALOG))
            added = True
        run("add", SELECTOR)
        return verify(content, target, version)
    except Exception:
        if previous:
            replace_manifest(previous)
        if added:
            try:
                run("marketplace", "remove", MARKET)
            except Exception:
                print("Registration cleanup was incomplete. Run Install.cmd --verify.", file=sys.stderr)
        raise


def set_server_key():
    """Private, interactive Windows setup. Never take a secret from argv or a pipe."""
    if not host.WINDOWS or not sys.stdin.isatty() or not sys.stderr.isatty():
        raise RuntimeError("Use an interactive Windows terminal on the host. Never send a key in chat.")
    import getpass
    import warnings
    import ledger
    state=ledger.state()
    if state["ready"] and input("Replace the saved project key on this PC? [y/N] ").strip().lower()!="y":
        print("Existing key kept.")
        return
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            key=getpass.getpass("Project key (input hidden)  ")
        ledger.preferences({"action":"save","revision":state["revision"],"key":key})
    except (EOFError,getpass.GetPassWarning,ledger.PluginError):
        raise RuntimeError("Key was not saved. Check your terminal, key and active requests.") from None
    print("Project key saved for this Windows user.")


def main(action):
    if sys.version_info < ((3, 11) if host.WINDOWS else (3, 10)):
        raise RuntimeError("Python 3.11+ on Windows or Python 3.10+ on Linux is required.")
    if CATALOG.exists() and (not MARKER.is_file() or MARKER.read_text("utf-8") != OWNER):
        raise RuntimeError("Unrecognized marketplace directory. Nothing was changed.")
    if CATALOG.resolve().parent != DATA.resolve():
        raise RuntimeError("Unexpected catalog location.")
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    if action == "remove":
        if not MARKER.is_file() or not registered():
            raise RuntimeError("No managed registration found.")
        run("remove", SELECTOR)
        run("marketplace", "remove", MARKET)
        shortcut()
        print("Unregistered. Your saved key and output files were kept.")
        return
    if action == "server-key":
        return set_server_key()
    content, target, manifest, version = read_package()
    if action == "verify":
        verify(content, target, version)
        return
    if not host.WINDOWS and sys.platform!="linux":
        raise RuntimeError("Use Windows for the desktop or Linux for server commands.")
    if action not in ("install", "install-quiet"):
        raise RuntimeError("Use install, install-quiet, verify or remove.")
    cached = install(content, target, manifest, version)
    if not host.WINDOWS:
        print("Server commands installed. Use @API in Codex remote status in a connected chat.")
        return
    shortcut(cached)
    sys.path.insert(0, str(cached))
    import ledger
    ready = ledger.state()["ready"]
    if not ready and action == "install" and host.WINDOWS:
        with open(os.devnull, "wb") as null:
            window = subprocess.Popen([str(cached / "API in Codex.exe")], cwd=cached,
                                      stdin=subprocess.DEVNULL, stdout=null, stderr=null,
                                      creationflags=host.NO_WINDOW)
        try:
            if window.wait(timeout=0.6):
                raise RuntimeError("Installed, but setup failed to open. Use @API in Codex setup.")
        except subprocess.TimeoutExpired:
            pass
    if not ready:
        print("Enter your project key only in Windows settings. Open it with @API in Codex setup."
              if host.WINDOWS else host.setup_hint())
    print("Use @API in Codex status in a new local chat. Restart Codex if the plugin is missing.")
    print("Choose @API in Codex and select Run with new chat or Continue with chat.")


if __name__ == "__main__":
    try:
        main("install" if len(sys.argv) == 1 else sys.argv[1] if len(sys.argv) == 2 else "")
    except (OSError, RuntimeError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        print("API in Codex setup failed.", str(exc), file=sys.stderr)
        sys.exit(1)
