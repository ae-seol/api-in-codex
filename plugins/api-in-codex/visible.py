"""Short, read-only lookups in the dedicated Windows Remote window."""
from __future__ import annotations

from pathlib import Path
import re
import subprocess

import desktop as d
import ledger as L
import platform_support as host


def read(query):
    if not host.WINDOWS or not re.fullmatch(r"receipts|[0-9a-f]{10}|AIC1R_[a-zA-Z0-9_-]{21}",query):
        return ""
    path=Path(__file__).resolve().with_name("ApiInCodexHost.exe")
    try:
        check=subprocess.run([str(path),"read-window"],input=(query+"\n").encode("ascii"),cwd=path.parent,
                             env=d.window_env(d.HOME),capture_output=True,timeout=6,creationflags=host.NO_WINDOW)
        if not check.returncode and len(check.stdout)<=4096:
            return check.stdout.decode("ascii").strip()
    except (OSError,UnicodeError,subprocess.TimeoutExpired):
        pass
    return ""


def parse(raw):
    """Accept short public receipt fields only. Nothing from here can authorize a transfer."""
    names={"requestref":"requestRef","servicetier":"serviceTier","requestedtier":"requestedTier"}
    entries=[]
    fields={}
    flags={}
    for line in raw.splitlines():
        k,sep,v=line.partition("=")
        if not sep:
            continue
        if k in ("indexed","verified"):
            if v in ("true","false"):
                flags[k]=v=="true"
            continue
        if k=="requestref" and re.fullmatch("[a-f0-9]{12}",v):
            value=v
        elif k in ("servicetier","requestedtier") and v in d.TIERS:
            value=v
        elif k=="effort" and v in d.EFFORTS:
            value=v
        elif k=="resumed" and v in ("true","false"):
            value=v=="true"
        elif k in ("http","requests") and re.fullmatch(r"[1-9][0-9]{0,3}",v):
            value=int(v)
        else:
            continue
        key=names.get(k,k)
        if key in fields:
            if "requestRef" in fields:
                entries.append(fields)
            fields={}
        fields[key]=value
    if "requestRef" in fields:
        entries.append(fields)
    return [r for r in entries if "serviceTier" in r or "http" in r][-2:],flags


def receipts(label=None):
    if not host.WINDOWS:
        raise L.PluginError("Read the receipt in the paired chat on this platform.")
    if label is not None and not re.fullmatch("[0-9a-f]{10}",label):
        raise L.PluginError("Use a valid test label.")
    rows,flags=parse(read(label or "receipts"))
    if not rows:
        return {"answer":"No visible receipt. Check the last reply in the separate Remote window.","receipts":[]}
    result={"answer":"Shown in the open Remote window. Check billing on the API dashboard.",
            "receipts":rows}
    if label:
        result.update(test=label,**flags)
    return result
