"""Temporary read-only diagnostics. Only named events in an isolated temporary folder."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

URI="ui://aic-check/panel.html"
MIME="text/html;profile=mcp-app"
TITLE="API · Panel check"
VERSIONS=("2024-11-05","2025-03-26","2025-06-18","2025-11-25")
PAGE=r"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Panel check</title>
<style>:root{color-scheme:light dark;font:14px/1.7 system-ui}body{padding:14px}
h2{font-size:17px}small{opacity:.7}pre{white-space:pre-wrap}</style>
<h2>Panel check</h2>
<small>Read-only · TEST_TAG</small>
<pre id="state">Opening…</pre>
<button id="test" disabled>Check this PC</button>
<p><small>Tests a one-time connection to this computer. No files, commands or API key.</small></p>
<script>
const state=document.getElementById("state"),test=document.getElementById("test");
let num=0,origin="",blocked=false;
const waiting=new Map();
addEventListener("securitypolicyviolation",()=>{blocked=true});
addEventListener("message",e=>{
 if(e.source!==parent || (origin&&e.origin!==origin))return;
 const p=e.data;
 if(!p||p.jsonrpc!=="2.0"||!waiting.has(p.id))return;
 origin=e.origin;
 waiting.get(p.id)(p);waiting.delete(p.id);
});
function send(method,params,id){
 parent.postMessage({jsonrpc:"2.0",method,params,...(id?{id}:{})},origin&&origin!=="null"?origin:"*");
}
function rpc(method,params){
 return new Promise((ok,err)=>{
  const id=++num,timer=setTimeout(()=>{waiting.delete(id);err(Error("No reply"))},12000);
  waiting.set(id,r=>{clearTimeout(timer);r.error?err(Error("Host rejected the request")):ok(r.result)});
  send(method,params,id);
 });
}
(async()=>{
 try{
  await rpc("ui/initialize",{protocolVersion:"2026-01-26",appInfo:{name:"aic-check",version:"1.0.0"},appCapabilities:{}});
  send("ui/notifications/initialized",{});
  state.textContent="App connected";
  const bytes=crypto.getRandomValues(new Uint8Array(16));
  const nonce=Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
  const res=await rpc("tools/call",{name:"panel_echo",arguments:{nonce}});
  const obj=res.structuredContent||JSON.parse(res.content[0].text);
  if(res.isError||obj.tag!=="TEST_TAG"||obj.nonce!==nonce)throw Error("Echo mismatch");
  state.textContent+="\nRemote echo OK\nFolder "+obj.folder+"\nThread "+obj.thread;
  test.disabled=false;
  test.onclick=async()=>{
   test.disabled=true;
   try{
    const r=await fetch("LOOPBACK/probe",{method:"POST",redirect:"error",credentials:"omit",
      headers:{"Content-Type":"application/json","X-Panel-Probe":"1"},
      body:JSON.stringify({tag:obj.tag,folder:obj.folder,thread:obj.thread}),
      signal:AbortSignal.timeout(5000)});
    state.textContent+=r.ok?"\nLoopback OK":"\nListener rejected";
   }catch{state.textContent+=blocked?"\nBlocked by panel policy":"\nLoopback unavailable"}
  };
 }catch{state.textContent+="\nPanel API unavailable"}
})();
</script></html>"""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


EVENTS=("catalog","opened","html","echo")


def seen(name):
    # One bit per stage. Never persist user input, tool output, folder names or chat text.
    try:
        with Path(__file__).with_name("observed-"+name).open("xb"):
            pass
    except OSError:
        pass


def result(method,params,config):
    if method in ("initialize","server/discover"):
        version=params.get("protocolVersion")
        return dict(protocolVersion=version if version in VERSIONS else VERSIONS[-1],
                    capabilities=dict(tools={},resources={}),
                    serverInfo=dict(name="panel_check",title=TITLE,version="1.0.0"))
    if method=="ping":
        return {}
    if time.time()>config["expires"]:
        raise ValueError
    if method=="tools/list":
        seen("catalog")
        annotations=dict(readOnlyHint=True,destructiveHint=False,openWorldHint=False)
        return {"tools":[
            dict(name="panel_check",title=TITLE,description="Open a temporary read-only compatibility check.",
                 annotations=annotations,inputSchema=dict(type="object",properties={},additionalProperties=False),
                 _meta={"ui":{"resourceUri":URI,"visibility":["app"]},
                        "openai/outputTemplate":URI,"openai/widgetAccessible":True,
                        "openai/ui":{"entrypoints":[{"type":"thread"}]}}),
            dict(name="panel_echo",title="Check panel",description="Return an opaque challenge and two scope checks.",
                 annotations=annotations,_meta={"ui":{"visibility":["app"]},"openai/widgetAccessible":True},
                 inputSchema=dict(type="object",properties={"nonce":dict(type="string",pattern="^[0-9a-f]{32}$")},
                                  required=["nonce"],additionalProperties=False))]}
    if method=="resources/list":
        return dict(resources=[dict(uri=URI,name=TITLE,mimeType=MIME)])
    if method=="resources/templates/list":
        return dict(resourceTemplates=[])
    if method=="resources/read" and params.get("uri")==URI:
        seen("html")
        url="http://127.0.0.1:"+str(config["port"])
        return dict(contents=[dict(uri=URI,mimeType=MIME,
            text=PAGE.replace("LOOPBACK",url).replace("TEST_TAG",config["tag"]),
            _meta={"ui":{"csp":{"connectDomains":[url]}},"openai/ui":{"permissions":{"loopbackNetwork":{}}}})])
    if method!="tools/call":
        raise ValueError
    args=params.get("arguments",{})
    if params.get("name")=="panel_check" and args=={}:
        seen("opened")
        return {"content":[dict(type="text",text="Temporary read-only panel.")],
                "_meta":{"ui":{"resourceUri":URI},"openai/outputTemplate":URI}}
    if params.get("name")!="panel_echo" or set(args)!={"nonce"} or not re.fullmatch("[0-9a-f]{32}",args["nonce"]):
        raise ValueError
    current=os.environ.get("CODEX_THREAD_ID","")
    seen("echo")
    data=dict(nonce=args["nonce"],tag=config["tag"],
              folder="matched" if config["folder"]==digest(os.path.normcase(str(Path.cwd().resolve()))) else "other",
              thread=("unknown" if not current else "matched" if config["thread"]==digest(current) else "other"))
    return dict(content=[dict(type="text",text=json.dumps(data))],structuredContent=data)


def serve():
    config=json.loads(Path(__file__).with_name("probe.json").read_bytes())
    while True:
        line=sys.stdin.buffer.readline(65536)
        if not line or not line.endswith(b"\n"):
            return
        try:
            req=json.loads(line)
            if "id" not in req:
                continue
            out={"jsonrpc":"2.0","id":req["id"]}
            try:
                out["result"]=result(req["method"],req.get("params",{}),config)
            except (KeyError,TypeError,ValueError):
                out["error"]=dict(code=-32602,message="Invalid or expired probe")
            print(json.dumps(out),flush=True)
        except (ValueError,TypeError,KeyError):
            return


@contextmanager
def installed(port,tag):
    if not 1024<=port<=65535 or not re.fullmatch("[a-f0-9]{12}",tag):
        raise ValueError("Choose the listener's port and public test number.")
    cli=shutil.which("codex.exe" if os.name=="nt" else "codex")
    if not cli or Path(cli).resolve().parent==Path.cwd().resolve():
        raise ValueError("Use the installed Codex CLI.")
    parent=Path.home()/".api-in-codex"
    parent.mkdir(mode=0o700,exist_ok=True)
    if parent.resolve()!=parent:
        raise ValueError("Use a local home folder.")
    name="panel-check-"+secrets.token_hex(5)
    plugin="aic-check@"+name
    config=dict(port=port,tag=tag,folder=digest(os.path.normcase(str(Path.cwd().resolve()))),
                thread=digest(os.environ.get("CODEX_THREAD_ID","")),expires=int(time.time())+720)
    with tempfile.TemporaryDirectory(dir=parent,prefix=name+"-") as tmp:
        root=Path(tmp).resolve()
        package=root/"plugins/aic-check"
        (package/".codex-plugin").mkdir(parents=True)
        (root/".agents/plugins").mkdir(parents=True)
        def write(path,value):
            path.write_text(json.dumps(value),"utf8")
        write(root/".agents/plugins/marketplace.json",
              dict(name=name,plugins=[dict(name="aic-check",source=dict(source="local",path="./plugins/aic-check"),
                          policy=dict(installation="AVAILABLE",authentication="ON_INSTALL"),category="Developer Tools")]))
        write(package/".codex-plugin/plugin.json",dict(name="aic-check",version="1.0.0",
              description="Temporary read-only panel check.",mcpServers="./.mcp.json",interface=dict(displayName=TITLE)))
        # Copy only the small diagnostic server to the package. No install or removal code is callable by MCP.
        source=Path(__file__).read_text("utf8").split("\n@contextmanager\n",1)[0]
        (package/"check.py").write_text(source+'\nif __name__=="__main__": serve()\n',"utf8")
        write(package/"probe.json",config)
        write(package/".mcp.json",{"mcpServers":{"panel_check":{"command":sys.executable,
              "args":["-I","-B","-X","utf8",str(package/"check.py")]}}})
        def run(*args):
            completed=subprocess.run([cli,"plugin",*args],cwd=parent,stdin=subprocess.DEVNULL,
                                     capture_output=True,timeout=45)
            if completed.returncode:
                raise RuntimeError("Codex declined the temporary plugin operation "+args[0])
        run("marketplace","add",str(root))
        try:
            run("add",plugin)
            try:
                yield package
            finally:
                run("remove",plugin)
        finally:
            run("marketplace","remove",name)


if __name__=="__main__":
    if len(sys.argv)!=4 or sys.argv[1]!="trial":
        raise SystemExit("Use trial PORT TEST_NUMBER for a temporary compatibility test.")
    with installed(int(sys.argv[2]),sys.argv[3]) as folder:
        print("PANEL_READY",sys.argv[3],flush=True)
        deadline=time.monotonic()+540
        stages=()
        while time.monotonic()<deadline:
            latest=tuple(name for name in EVENTS if (folder/("observed-"+name)).is_file())
            if latest!=stages:
                stages=latest
                print("PANEL_PROGRESS",sys.argv[3]," ".join(stages),flush=True)
                if "echo" in stages:
                    deadline=min(deadline,time.monotonic()+100)
            time.sleep(2)
    print("PANEL_REMOVED",sys.argv[3]," ".join(stages) or "no-events")
