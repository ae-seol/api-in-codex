"""Opt-in, billed check from the receiving chat after installation.

Run with --paid and a ten-character hexadecimal test label. Standard and Fast tasks
use a temporary folder. A regular Codex setup turn creates a separate chat
whose title is a short, non-secret result visible in the paired catalog.
"""
from pathlib import Path
import json
import os
import re
import secrets
import sys
import tempfile


def main():
    if (len(sys.argv)!=3 or sys.argv[1]!="--paid" or not re.fullmatch("[a-f0-9]{10}",sys.argv[2])
            or not re.fullmatch(r"[a-f0-9-]{36}",os.getenv("CODEX_THREAD_ID",""))):
        raise SystemExit("Run in a paired chat with --paid and a ten-digit hex label.")
    label=sys.argv[2]
    home=Path(os.getenv("CODEX_HOME") or Path.home()/".codex").resolve()
    base=home/"plugins/cache/api-in-codex-local/api-in-codex/0.15.0"
    source=Path(__file__).resolve().parents[1]/"plugins/api-in-codex"
    if (not base.is_dir() or base.resolve()!=base or
            not all((base/f.name).read_bytes()==f.read_bytes() for f in source.glob("*.py")
                    if f.name!="model_catalog.py")):
        raise SystemExit("Verify the installed 0.15.0 plugin first.")
    sys.path.insert(0,str(base))
    import desktop as d
    import enrollment as e
    import ledger as L
    import server_run as s
    status=s.command("remote-status")
    if not status["chat"] or not s.configured() or not status["cli"] or d.HOME!=home:
        raise SystemExit("A configured, connected host is required.")
    before=Path.cwd()
    result={"version":status["version"],"test":label,"receipts":[]}
    stage="temporary folder"
    try:
        with tempfile.TemporaryDirectory(prefix="api-peer-check-",ignore_cleanup_errors=True) as tmp:
            os.chdir(Path(tmp).resolve())
            try:
                stage="activation"
                s.command("remote-on-standard")
                word=secrets.token_hex(4).upper()
                for step,task in enumerate((
                        "Do not use tools. Remember the label "+word+" and the number 37. Reply only with the label.",
                        "Do not use tools. Reply only with the label from my previous request and the remembered number plus five.")):
                    stage="request "+str(step+1)
                    if step:
                        s.command("remote-on-fast")
                    data=s.run(task,follow=True)
                    result["receipts"].append({key:data.get(key) for key in
                                              ("model","http","requests","resumed","requestRef","requestedTier","serviceTier","effort")})
                    if (word not in data["answer"].upper() or step and "42" not in data["answer"] or
                            data.get("resumed")!=bool(step) or data.get("http")!=200
                            or data.get("requestedTier")!=("priority" if step else "default")
                            or data.get("serviceTier") not in (("priority","fast") if step else ("default",))
                            or data.get("effort")!="max" or data.get("requests")!=1
                            or not re.fullmatch("[a-f0-9]{12}",data.get("requestRef") or "")):
                        raise L.PluginError("Check this turn and its receipt. Do not retry automatically.")
            finally:
                try:
                    s.command("remote-off")
                    s.command("remote-reset")
                finally:
                    os.chdir(before)
        result["verified"]=True
        print(json.dumps(result),flush=True)
        stage="setup chat"
        folder=L.HOME/"device-setup"
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        if not s.host.safe_folder(folder):
            raise L.PluginError("Check the private folder.")
        refs=[r["requestRef"] for r in result["receipts"]]
        title="API check · "+label+" · 200 · "+refs[0]+" · 200 · "+refs[1]+" · resumed"
        with e.SetupClient(d.HOME) as app:
            tid=app.notice(folder)
            app.call("thread/name/set",dict(threadId=tid,name=title))
        with e.SetupClient(d.HOME) as check:
            rows=check.call("thread/list",dict(cwd=str(folder),limit=10,useStateDbOnly=True))["data"]
            if not any(row["id"]==tid and row["name"]==title for row in rows):
                raise L.PluginError("The receipt is missing from the host catalog.")
        print(json.dumps(dict(indexed=True,setupLink=s.chat_link(tid),title=title),ensure_ascii=False),flush=True)
    except Exception as exc:
        result.update(stage=stage,error=str(exc) if isinstance(exc,L.PluginError) else "Check host permissions or CLI.")
        print(json.dumps(result),flush=True)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
