"""A stateless Responses API window per local thread and model."""
from __future__ import annotations

from hashlib import sha256
import json

import ledger as L
import model_catalog as catalog

SUGGEST = "@API in Codex compact"


def identity(thread, model):
    return L.digest(thread + "\n" + model)


def signature(rows):
    return sha256(L.encode(rows)).hexdigest()


def _get(con, name):
    raw = L.get(con, name)
    if raw is None:
        return None
    return json.loads(L.protect(raw, True))


def _put(con, name, data):
    L.put(con, name, L.protect(L.encode(data)))


def prepare(history, thread, settings, manual=False):
    """Only include the visible messages that follow the cached prefix."""
    slot = identity(thread, settings["model"])
    with L.db() as con:
        previous = _get(con, "window:" + slot)
    count, window = 0, []
    if previous is not None:
        count = previous["count"]
        if count > len(history) or signature(history[:count]) != previous["prefix"]:
            if not manual:
                raise L.PluginError("History changed · rebuild with " + SUGGEST)
            count = 0
        else:
            window = previous["output"]
    delta = history[count:]
    return {
        "slot": slot, "window": window, "delta": delta, "manual": manual,
        "first": previous is None, "count": len(history),
        "compress": bool(delta) and (previous is None or manual)
    }


def remember(plan, history, output, revision):
    slot = plan["slot"]
    with L.db() as con:
        if L.get(con, "revision_v4", 0) != revision:
            raise L.PluginError("Settings changed · context discarded")
        _put(con, "window:" + slot, {"count":len(history), "prefix":signature(history), "output":output})
        L.put(con, "trend:" + slot, None)


def recommend(plan, model, response, revision):
    """One reminder per band. Never start another paid request."""
    usage = response.get("usage") or {}
    inp, out = usage.get("input_tokens"), usage.get("output_tokens")
    if not all(type(n) is int and n >= 0 for n in (inp, out)):
        return None
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens")
    window = catalog.WINDOWS.get(catalog.DATED.sub("", model))
    total = inp + out
    pct = min(100, total * 100 // window) if window else None
    key = "trend:" + plan["slot"]
    with L.db() as con:
        if L.get(con, "revision_v4", 0) != revision:
            return None
        trend = _get(con, key) or {"baseline": total, "streak": 0, "band": 0}
        # A growing, repeatedly uncached history can benefit before the window fills.
        # This is a heuristic, not a prediction of charges or savings.
        sizable = (type(cached) is int and 0 <= cached <= inp and inp - cached >= 32768
                   and inp - trend["baseline"] >= 16384 and len(plan["delta"]) >= 4)
        trend["streak"] = trend["streak"] + 1 if sizable else 0
        level = 0
        if pct is not None and pct >= 75:
            level = 4 if pct >= 95 else 3 if pct >= 85 else 2
        elif trend["streak"] >= 3:
            level = 1
        notice = None
        if level > trend["band"]:
            label = f"Context ~{pct}%" if level >= 2 else "Long uncached history"
            notice = label + " · " + SUGGEST
            trend["band"] = level
        _put(con, key, trend)
        return notice
