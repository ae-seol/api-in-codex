"""Explicit mentions only. Read the current Codex turn without ever editing it."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import ledger as L
from ledger import PluginError
from openai_api import Client, explain, payload, usage_summary
from artifacts import collect

ID=re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}")
TAG=re.compile(r"^\s*(?:\[[\@\$]?api[ _-]*in[ _-]*codex\]\((?:plugin|skill)://(?:api-in-codex|[^)\s]*/api-in-codex)(?:[@/#?:][^)\s]*)?\)|[@$]api[ _-]*in[ _-]*codex)(?=$|\s|[:,，])[\s:,，]*",re.I)
COMMANDS = {"setup":"setup", "settings":"setup", "connect":"setup", "status":"status",
            "connection status":"status", "check status":"status",
            "usage":"status", "help":"help", "on":"help", "off":"help"}
# Keep older localized control words out of the paid prompt path after an upgrade.
COMMANDS.update({"\uc124\uc815": "setup", "\uc5f0\uacb0": "setup",
                 "\uc0c1\ud0dc": "status", "\uc794\uc561": "status",
                 "\uc0ac\uc6a9\ub7c9": "status", "\ub3c4\uc6c0\ub9d0": "help"})
HELP = "@API in Codex · setup | status | <prompt> | /one <prompt>"


def classify(text):
    match = TAG.match(text)
    if not match:
        return "skip", text
    q = text[match.end():].strip()
    if not q:
        return "open", ""
    command = COMMANDS.get(q.lower().removeprefix("/"))
    if command:
        return command, ""
    if re.match(r"^/one(?:\s|$)", q):
        return ("one", q[4:].strip()) if q[4:].strip() else ("help", "")
    return "ask", q


def find_session(thread):
    if not ID.fullmatch(thread):
        raise PluginError("No local Codex thread ID. Nothing was sent.")
    home=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    root=(home/"sessions").resolve()
    try:
        d=datetime.fromtimestamp(int(thread.replace("-","")[:12],16)/1000,timezone.utc)
    except (OSError,ValueError,OverflowError):
        raise PluginError("Unsupported thread ID.") from None
    paths=[]
    for delta in (0,-1,1):
        folder=root/(d+timedelta(days=delta)).strftime("%Y/%m/%d")
        if folder.is_dir() and folder.resolve().is_relative_to(root):
            for p in folder.glob(f"rollout-*-{thread}.jsonl"):
                if p.is_file() and p.resolve().is_relative_to(root) and p.resolve().name.endswith("-"+thread+".jsonl"):
                    paths.append(p)
    if len(paths)!=1:
        raise PluginError("Could not identify a unique local session. Nothing was sent.")
    return paths[0]

def load_visible(path, thread):
    with path.open("rb") as stream:
        return read_events(stream,thread)

def read_events(stream,thread):
    modern,legacy=[],[]
    active=owner=None
    end=False
    for raw in stream:
        if b'"event_msg"' not in raw and b'"session_meta"' not in raw:
            continue
        try:
            obj=json.loads(raw)
        except ValueError:
            raise PluginError("The session log is still being written. Try again when the message is saved.") from None
        p=obj.get("payload") or {}
        if obj.get("type")=="session_meta":
            owner=p.get("id")
            if owner!=thread:
                raise PluginError("Thread ID mismatch. Nothing was sent.")
        if obj.get("type")!="event_msg":
            continue
        t=p.get("type")
        if t=="task_started":
            active=p.get("turn_id")
            end=False
        elif t in ("task_complete","turn_aborted"):
            end=True
        elif t in ("thread_rolled_back","turn_reverted","thread_reverted"):
            raise PluginError("Conversation history was rolled back. Start a new local chat.")
        elif t=="item_completed":
            it=p.get("item") or {}
            typ=it.get("type")
            if typ not in ("UserMessage","AgentMessage","userMessage","agentMessage"):
                continue
            if p.get("thread_id") not in (thread,None):
                raise PluginError("The session contains another thread. Nothing was sent.")
            is_user=typ in ("UserMessage","userMessage")
            if not is_user and it.get("phase") not in ("final_answer","finalAnswer"):
                continue
            parts=[a.get("text","") for a in it.get("content",[]) if a.get("type") in ("text","Text")]
            text="\n".join(parts).strip()
            if not text or text.startswith(("<send_user_message_question_reply>","<environment_context>","<turn_aborted>","<subagent_notification>","# AGENTS.md instructions")):
                continue
            modern.append(("user" if is_user else "assistant",text,p.get("turn_id",active),it.get("id")))
        elif t in ("user_message","agent_message"):
            if t=="agent_message" and p.get("phase") not in ("final_answer","finalAnswer"):
                continue
            text=(p.get("message") or "").strip()
            if text and not text.startswith(("<send_user_message_question_reply>","<environment_context>","<turn_aborted>","<subagent_notification>","# AGENTS.md instructions")):
                legacy.append(("user" if t=="user_message" else "assistant",text,active,None))
    rows=modern or legacy
    if owner!=thread or not active or end or not rows or rows[-1][2]!=active or rows[-1][0]!="user":
        raise PluginError("Could not verify your current prompt. Nothing was sent.")
    return rows

def dialogue(rows):
    history=[]
    skip_answer=False
    for role,text,_,_ in rows[:-1]:
        if role=="user":
            kind,q=classify(text)
            skip_answer=kind not in ("ask","one","skip") or text.lower() in ("/off","/status")
            if skip_answer:
                continue
            text=q
        elif skip_answer:
            continue
        if text:
            history.append({"role":role,"content":text})
    return history


def setup():
    exe = ROOT / "API in Codex.exe"
    if not exe.is_file():
        raise PluginError("Settings are missing. Reinstall API in Codex.")
    child = subprocess.Popen([str(exe)], cwd=ROOT, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        code = child.wait(timeout=0.55)
    except subprocess.TimeoutExpired:
        return "API · settings opened"
    if code:
        raise PluginError("Could not open settings. Check the installation.")
    return "API · settings closed"


def ask(messages, rid, settings, workdir):
    tier = settings["service_tier"]
    body = payload(messages, settings["model"], service_tier=tier, effort=settings["effort"])
    client = Client(L.begin(rid, settings["revision"]))
    try:
        response = client.response(body)
    except Exception:
        L.finish(rid, "error")
        raise
    summary = usage_summary(response)
    status = response.get("status") or "unknown"
    # Record the API result independently of local download success.
    L.finish(rid, "done" if status == "completed" else "partial", summary)
    report = {"status": status, "summary": summary}
    if response.get("error") or status == "failed":
        report["error"] = explain(None, response.get("error"))
    try:
        report.update(collect(response, client, workdir))
    except Exception:
        report["warnings"] = ["The API responded but the output could not be processed. No automatic retry."]
    actual = response.get("service_tier")
    if actual == "priority":
        actual = "fast"
    if isinstance(actual, str) and actual in L.SPEEDS and actual != tier:
        report["warnings"].append(f"Speed · {L.SPEEDS[tier]} requested · {L.SPEEDS[actual]} used")
    if status not in ("completed", "failed"):
        detail = response.get("incomplete_details") or {}
        reason = {"max_output_tokens": "Output token limit", "content_filter": "Content filter"}.get(
            detail.get("reason"), "Request interrupted")
        report["warnings"].append("Incomplete response. " + reason)
    return report


def status(s):
    if not s["ready"]:
        return {"answer": "API · key required · @API in Codex setup"}
    scope = "prompt" if s["history"] == "single" else "thread"
    speed = L.SPEEDS[s["service_tier"]].lower()
    out = {"answer": f"{s['model']} · speed={speed} · effort={s['effort']} · ctx={scope}"}
    if s["summary"].startswith(("Input ", "Token usage")):
        out["summary"] = "Last · " + s["summary"]
    return out


def current():
    thread = os.environ.get("CODEX_THREAD_ID", "")
    rows = load_visible(find_session(thread), thread)
    _, text, turn, item = rows[-1]
    kind, q = classify(text)
    if kind == "skip":
        raise PluginError("Nothing was sent. " + HELP)
    if kind == "help":
        return {"answer": HELP}
    s = L.state()
    if kind == "status" or (kind == "open" and s["ready"]):
        return status(s)
    if kind == "setup" or not s["ready"]:
        reply = {"answer": setup()}
        if kind in ("ask", "one"):
            reply["notice"] = "No prompt sent · save key first"
        return reply
    messages = dialogue(rows) if kind == "ask" and s["history"] == "all" else []
    messages.append({"role":"user", "content":q})
    return ask(messages, thread + "/" + turn + "/" + (item or L.digest(text)), s, Path.cwd())


def main():
    op = sys.argv[1] if len(sys.argv) == 2 else "help"
    try:
        if op == "current":
            out = current()
        elif op == "connect":
            out = {"answer": setup()}
        elif op == "status":
            out = status(L.state())
        elif op == "preferences":
            data = json.loads(sys.stdin.buffer.read(16384).decode("utf-8-sig"))
            out = L.state() if data.get("action") == "read" else L.preferences(data)
        else:
            out = {"answer": HELP}
    except PluginError as exc:
        out = {"error": str(exc)}
    except Exception:
        out = {"error": "API in Codex could not complete the operation. No automatic retry."}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
