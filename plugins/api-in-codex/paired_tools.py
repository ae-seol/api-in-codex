"""On-demand, project-scoped MCP server over Codex's own stdio channel."""
from __future__ import annotations

import json
import sys

import bridge
import ledger as L

VERSIONS=("2024-11-05","2025-03-26","2025-06-18","2025-11-25")
OP={"type":"object","properties":{
    "op":{"type":"string","enum":["info","list","read"]},
    "path":{"type":"string","description":"Project-relative path, . for the root. Omit for info."},
    "start":{"type":"integer","minimum":1,"maximum":1000000},
    "count":{"type":"integer","minimum":1,"maximum":60}},
    "required":["op"],"additionalProperties":False}
TOOLS=[
    {"name":"inspect","description":"Batch 1-6 checks on the selected remote computer. info gives system and folder, "
     "list gives names, read gives UTF-8 lines. For list and read supply path and optionally 1-based start and count. "
     "No hidden paths, secrets or private data. Tool inputs and results appear in that Remote chat.",
     "inputSchema":{"type":"object","properties":{"operations":{"type":"array","items":OP,"minItems":1,"maxItems":6}},
                    "required":["operations"],"additionalProperties":False}},
    {"name":"exec","description":"Run one literal argument vector in the paired remote folder. "
     "Use ['pwd'] or ['python','--version'] for a read-only check. For any other command, show it first "
     "and tell the user to review and press Send in the Remote window. No implicit shell. "
     "Do not send secrets, private data or original prompts. No automatic retries.",
     "inputSchema":{"type":"object","properties":{"argv":{"type":"array","items":{"type":"string"},
                    "minItems":1,"maxItems":32}},"required":["argv"],"additionalProperties":False}}
]


def handle(request):
    if not isinstance(request,dict) or "id" not in request:
        return None
    msg={"jsonrpc":"2.0","id":request["id"]}
    method=request.get("method")
    args=request.get("params") or {}
    if method=="initialize":
        version=args.get("protocolVersion")
        data=dict(protocolVersion=version if version in VERSIONS else VERSIONS[-1],
                  capabilities=dict(tools={}),serverInfo=dict(name="paired_tools",version="0.15.0"),
                  instructions="This local API project uses paired_tools for all project operations. Never fall back to local execution.")
    elif method=="ping":
        data={}
    elif method=="tools/list":
        data={"tools":TOOLS}
    elif method in ("resources/list","resources/templates/list","prompts/list"):
        data={"resources/list":{"resources":[]},"resources/templates/list":{"resourceTemplates":[]},
              "prompts/list":{"prompts":[]}}[method]
    elif method=="tools/call":
        try:
            result=bridge.call(args["name"],args.get("arguments",{}))
        except L.PluginError as exc:
            result=dict(error=str(exc))
        except Exception:
            result=dict(error="Paired tool failed. Check the selected chat. Never retry automatically.")
        data=dict(content=[dict(type="text",text=L.encode(result).decode("utf8"))],isError="error" in result)
    else:
        return dict(msg,error=dict(code=-32601,message="Method not found"))
    return dict(msg,result=data)


def serve():
    # Fail at startup outside a user-linked workspace, including a copied .codex/config.toml.
    bridge.binding()
    while True:
        line=sys.stdin.buffer.readline(128*1024)
        if not line or not line.endswith(b"\n"):
            return
        try:
            msg=handle(json.loads(line))
        except (ValueError,TypeError,KeyError,AttributeError):
            msg=dict(jsonrpc="2.0",id=None,error=dict(code=-32600,message="Invalid request"))
        if msg:
            sys.stdout.buffer.write(L.encode(msg)+b"\n")
            sys.stdout.buffer.flush()
