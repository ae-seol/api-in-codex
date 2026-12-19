"""Check a peer_live.py chat report on Windows. Read-only and free of API calls."""
from pathlib import Path
import json
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import visible


def main():
    if len(sys.argv)!=2 or not re.fullmatch("[a-f0-9]{10}",sys.argv[1]):
        raise SystemExit("Open the result in the dedicated Remote window and supply its test label.")
    data=visible.receipts(sys.argv[1])
    rows=data["receipts"]
    ok=(len(rows)==2 and data.get("verified") is True and data.get("indexed") is True and
        len({r["requestRef"] for r in rows})==2 and
        all(r.get("http")==200 and r.get("requests")==1 and r.get("resumed") is bool(i) and
            r.get("requestedTier")==("priority" if i else "default") and
            r.get("serviceTier") in (("fast","priority") if i else ("default",)) and
            r.get("effort")=="max" for i,r in enumerate(rows)))
    print(json.dumps(dict(data,reportMatches=ok)))
    return 0 if ok else 1


if __name__=="__main__":
    sys.exit(main())
