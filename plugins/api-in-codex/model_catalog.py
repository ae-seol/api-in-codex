"""Filter model IDs from the project's OpenAI model list. No inference probes."""
from __future__ import annotations

from datetime import datetime, timezone
import re

FALLBACK = ("gpt-6.2-sol", "gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.1-terra", "gpt-6-luna")
ULTRAFAST = {"gpt-6.2-sol", "gpt-6.2-astra", "gpt-6-astra", "gpt-6.1-sol"}
FAST = ULTRAFAST | {"gpt-6.3-astra", "gpt-6.1-terra", "gpt-6-luna", "gpt-6-sol",
                    "gpt-5.6", "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna",
                    "gpt-5.5", "gpt-5.4", "gpt-5.4-mini"}
MAX_EFFORT = {m for m in FAST if m.startswith(("gpt-6", "gpt-5.6"))}
# API windows (not the Codex subscription limits). /models returns IDs only.
# Unknown future IDs use the growth signal without displaying an invented percentage.
WINDOWS = {
    **dict.fromkeys((*MAX_EFFORT, "gpt-5.6", "gpt-5.6-sol", "gpt-5.5", "gpt-5.4"), 1_050_000),
    **dict.fromkeys(("gpt-5.4-mini", "gpt-5.4-nano", "gpt-5.2", "gpt-5.1",
                     "gpt-5", "gpt-5-mini", "gpt-5-nano"), 400_000),
    **dict.fromkeys(("gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano"), 1_047_576),
    "gpt-4o": 128_000, "gpt-4o-mini": 128_000,
}
BASE = re.compile(r"gpt-(\d{1,3})(?:\.(\d{1,3}))?(o?)(?:-[a-z0-9]+)*")
DATED = re.compile(r"-\d{4}-\d{2}-\d{2}$")
SPECIALIZED = frozenset("audio realtime image transcribe tts embed embedding search moderation "
                        "instruct turbo preview codex oss chat research deep safety cyber law "
                        "healthcare rosalind translator translate diarize computer video live "
                        "pro transcription vision eval edit guard".split())


def supported(model):
    if not isinstance(model, str) or len(model) > 96:
        return False
    m = BASE.fullmatch(model)
    if not m or SPECIALIZED.intersection(model.split("-")[1:]):
        return False
    major = int(m[1])
    return major >= 5 or (major == 4 and (m[3] == "o" or m[2] == "1"))


def discover(data):
    """Prefer aliases over duplicate snapshots and remove retired IDs."""
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        return []
    today = datetime.now(timezone.utc).date().isoformat()
    visible = {}
    for row in data["data"]:
        if not isinstance(row, dict) or row.get("object", "model") != "model":
            continue
        model = row.get("id")
        if not supported(model):
            continue
        shutdown = row.get("shutdown_date")
        if isinstance(shutdown, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", shutdown) and shutdown <= today:
            continue
        visible[model] = row.get("created") if type(row.get("created")) is int else 0
    aliases = {}
    for model in sorted(visible, reverse=True):
        base = DATED.sub("", model)
        aliases.setdefault(base, base if base in visible else model)

    def order(model):
        m = BASE.fullmatch(model)
        return -int(m[1]), -int(m[2] or "0"), -visible[model], model

    return sorted(aliases.values(), key=order)[:128]


def options(model):
    base = DATED.sub("", model)
    speeds = ["default"]
    if base in FAST:
        speeds.append("fast")
    if base in ULTRAFAST:
        speeds.append("ultrafast")
    efforts = ["default"]
    if base in MAX_EFFORT:
        efforts.extend(("low", "medium", "high", "xhigh", "max"))
    elif re.fullmatch(r"gpt-5(?:\.[1-6])?(?:-mini|-nano|-sol)?", base):
        efforts.extend(("low", "medium", "high"))
        if re.match(r"gpt-5\.[2-6]", base):
            efforts.append("xhigh")
    # /models does not describe service tiers, effort or hosted tool support.
    # Unknown models stay selectable with conservative defaults.
    return {"id": model, "speeds": speeds, "efforts": efforts}


def label(model):
    pieces = model.split("-")
    return "GPT-" + pieces[1] + "".join(" " + p.capitalize() for p in pieces[2:])


def menu(ids, current=None):
    models = [m for m in ids if supported(m)]
    if not models:
        models = list(FALLBACK)
    if supported(current) and current not in models:
        models.insert(0, current)
    return [dict(options(m), label=label(m)) for m in dict.fromkeys(models)]
