"""Explicit mentions only. Read the current Codex turn without ever editing it."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import ledger as L
import platform_support as host
import compact
import updater
import vision
from ledger import PluginError
from openai_api import Client, explain, payload, usage_summary, visible_items
from artifacts import collect

ID=re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}")
TAG=re.compile(r"^\s*(?:\[[\@\$]?api[ _-]*in[ _-]*codex\]\((?:plugin|skill)://(?:api-in-codex|[^)\s]*/api-in-codex)(?:[@/#?:][^)\s]*)?\)|[@$]api[ _-]*in[ _-]*codex)(?=$|\s|[:,，])[\s:,，]*",re.I)
COMMANDS = {"setup":"setup", "settings":"setup", "connect":"setup", "status":"status",
            "connection status":"status", "check status":"status",
            "update":"update", "compact":"compact", "usage":"status", "help":"help", "on":"help", "off":"help"}
# Keep older localized control words out of the paid prompt path after an upgrade.
COMMANDS.update({"\uc124\uc815": "setup", "\uc5f0\uacb0": "setup",
                 "\uc0c1\ud0dc": "status", "\uc794\uc561": "status",
                 "\uc0ac\uc6a9\ub7c9": "status", "\ub3c4\uc6c0\ub9d0": "help"})
HELP = "@API in Codex · setup | status | compact | update | /one | /image | <prompt>"


def classify(text):
    if text.startswith("# Files mentioned by the user:") and "\n## My request:\n" in text:
        text = text.partition("\n## My request:\n")[2].strip()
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
    if re.match(r"^/image(?:\s|$)", q):
        return ("image", q[6:].strip()) if q[6:].strip() else ("help", "")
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
            skip_answer=kind not in ("ask","one","image","skip") or text.lower() in ("/off","/status")
            if skip_answer:
                continue
            text=q
        elif skip_answer:
            continue
        if text:
            history.append({"role":role,"content":text})
    return history


def setup():
    if not host.WINDOWS:
        s = L.state()
        return status(s)["answer"] if s["ready"] else host.setup_hint()
    exe = ROOT / "API in Codex.exe"
    if not exe.is_file():
        raise PluginError("Settings are missing. Reinstall API in Codex.")
    child = subprocess.Popen([str(exe)], cwd=ROOT, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True, creationflags=host.NO_WINDOW)
    try:
        code = child.wait(timeout=0.55)
    except subprocess.TimeoutExpired:
        return "API · settings opened"
    if code:
        raise PluginError("Could not open settings. Check the installation.")
    return "API · settings closed"


def ask(messages, rid, settings, workdir, plan=None, images=None):
    tier, model, revision = settings["service_tier"], settings["model"], settings["revision"]
    kwargs = {"service_tier":tier, "effort":settings["effort"], "images":images}
    manual = plan and plan["manual"]
    # Validate all newly submitted text, including this prompt, before a paid call.
    if plan:
        if plan["delta"]:
            visible_items(plan["delta"])
        if not manual:
            payload(messages[-1:], model, service_tier=tier, effort=settings["effort"])
    else:
        body = payload(messages, model, **kwargs)
    client = Client(L.begin(rid, revision))
    compaction_usage = None
    try:
        if plan:
            window, delta = plan["window"], plan["delta"]
            history = messages if manual else messages[:-1]
            if plan["compress"]:
                result = client.compact(model, window, delta)
                compaction_usage = usage_summary(result)
                # Never trim or reinterpret the canonical window from /responses/compact.
                window, delta = result["output"], []
                compact.remember(plan, history, window, revision)
            elif plan["first"]:
                # A new thread has no prefix. Its second prompt must not trigger a compaction.
                compact.remember(plan, [], [], revision)
            if manual:
                L.finish(rid, "done", compaction_usage)
                return {"answer":"API · compacted", "summary":"Compact · " + compaction_usage}
            body = payload(delta + messages[-1:], model, window=window, **kwargs)
        response = client.response(body)
    except Exception as exc:
        L.finish(rid, "error", compaction_usage)
        error = str(exc) if isinstance(exc, PluginError) else "Request failed · no retry"
        if plan and "context_length_exceeded" in error and not plan["compress"]:
            raise PluginError("Context full · " + compact.SUGGEST) from None
        if compaction_usage:
            return {"error": error, "summary": "Compact · " + compaction_usage}
        if plan and plan["compress"]:
            raise PluginError("Compact failed · " + error) from None
        raise
    summary = usage_summary(response)
    if compaction_usage:
        summary += "\nCompact · " + compaction_usage
    status = response.get("status") or "unknown"
    L.finish(rid, "done" if status == "completed" else "partial", summary)
    report = {"status":status, "summary":summary}
    if response.get("error") or status == "failed":
        report["error"] = explain(None, response.get("error"))
    try:
        report.update(collect(response, client, workdir))
    except Exception:
        report["warnings"] = ["Could not save all results · no retry"]
    if plan and status == "completed":
        try:
            notice = compact.recommend(plan, model, response, revision)
            if notice:
                report["warnings"].append(notice)
        except Exception:
            report["warnings"].append("Context estimate unavailable")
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
        return {"answer": "API · key required · @API in Codex setup"
                if host.WINDOWS else host.setup_hint()}
    scope = {"single":"prompt", "all":"thread", "full":"full"}[s["history"]]
    speed = L.SPEEDS[s["service_tier"]].lower()
    out = {"answer": f"{s['model']} · speed={speed} · effort={s['effort']} · ctx={scope} · img={s['images']}"}
    if s["history"] == "all":
        out["notice"] = "Legacy context · save Full to enable compaction"
    if s["summary"].startswith(("Input ", "Token usage")):
        out["summary"] = "Last · " + s["summary"]
    return out


def current(preview=False):
    thread = os.environ.get("CODEX_THREAD_ID", "")
    path = find_session(thread)
    rows = load_visible(path, thread)
    _, text, turn, item = rows[-1]
    kind, q = classify(text)
    if kind == "skip":
        raise PluginError("Nothing was sent. " + HELP)
    if kind == "update":
        return {"answer":"API · updating"} if preview else updater.update()
    if kind == "help":
        return {"answer":HELP}
    s = L.state()
    if kind == "status" or (kind == "open" and s["ready"]):
        return status(s)
    if kind == "setup" or not s["ready"]:
        if preview:
            return {"answer":"API · setup"}
        reply = {"answer":setup()}
        if kind in ("ask", "one", "image", "compact"):
            reply["notice"] = "No prompt sent · save key first"
        return reply
    manual = kind == "compact"
    if manual and not host.WINDOWS:
        return {"answer":"API · prompt-only mode · compaction unavailable"}
    if manual and s["history"] != "full":
        return {"answer":"API · save Full in settings first"}
    include = kind != "one" and s["history"] in ("all", "full")
    messages = dialogue(rows) if include else []
    plan = None
    if include and s["history"] == "full":
        plan = compact.prepare(messages, thread, s, manual)
        if manual and not plan["compress"]:
            return {"answer":"API · nothing new to compact"}
    sources = [] if manual else vision.select(path, thread, turn, item, s["images"], kind == "image")
    if preview:
        phase = ("compacting" if manual else "compacting + sending") if plan and plan["compress"] else (
            "sending · thread" if include else "sending · prompt")
        return {"answer":"API · " + phase + (f" · images={len(sources)}" if sources else "")}
    if not manual:
        messages.append({"role":"user","content":q})
    images = vision.encode_images(sources)
    result = ask(messages, thread + "/" + turn + "/" + (item or L.digest(text)),
                 s, Path.cwd(), plan, images)
    if host.WINDOWS and s["images"] != "off" and result.get("files"):
        try:
            vision.remember_output(thread, turn, result["files"], s["revision"])
        except (OSError, PluginError, sqlite3.Error):
            result["warnings"].append("Image reference unavailable · reattach for follow-up")
    return result


def main():
    op = sys.argv[1] if len(sys.argv) == 2 else "help"
    try:
        if op in ("current", "preview"):
            out = current(preview=op == "preview")
        elif op == "update":
            out = updater.update()
        elif op == "connect":
            out = {"answer":setup()}
        elif op == "status":
            out = status(L.state())
        elif op == "preferences":
            data = json.loads(sys.stdin.buffer.read(16384).decode("utf-8-sig"))
            action = data.get("action")
            if action == "models":
                out = L.refresh_models(data, lambda key: Client(key).models())
            else:
                if action != "read":
                    L.preferences(data)
                out = L.settings_view()
        else:
            out = {"answer":HELP}
    except PluginError as exc:
        out = {"error": str(exc)}
    except Exception:
        out = {"error": "API in Codex could not complete the operation. No automatic retry."}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
