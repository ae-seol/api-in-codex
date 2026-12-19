# Run the real WPF event handlers against non-sensitive fixture data.
$ErrorActionPreference='Stop'
$testRoot=Join-Path $env:TEMP ("api-in-codex-ui-"+[Guid]::NewGuid().ToString("N"))
$null=New-Item -ItemType Directory -Path $testRoot
$framework=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$compiler=Join-Path $framework 'csc.exe'
$output=Join-Path $testRoot 'Preview.exe'
$fixture=@'
import json,sys
data=json.load(sys.stdin)
def chat(i,name,profile):
    return dict(id="00000000-0000-4000-9000-00000000000"+str(i),name=name,date="Dec 19",profile=profile)
rows=[chat(1,"Plan the release","Codex"),chat(2,"Review the tests","API")]
remote=dict(name="design-lab",path="/home/demo/design-lab",device="3a25de",kind="Remote",ref="project")
projects=[dict(name="workspace",path=r"C:\Projects\workspace",kind="Local"),
          dict(name="notebooks",path=r"\\wsl.localhost\Ubuntu\home\demo\notebooks",kind="WSL"),remote]
out={"read":dict(ready=True,revision=3,speedNotice="Last API response · gpt-6.3-astra · Max · Fast"),"projects":dict(projects=projects),
     "chats":dict(chats=rows,notice=""),"remote-chats":dict(chats=rows),
     "device-setup":dict(invitations=[dict(ref="sample",fingerprint="1234-5678-ABCD-EF01")]),
     "resolve-link":dict(project=remote,id=rows[1]["id"],kind="remote"),
     "remote-open":dict(answer="Opened")}
if data["action"]=="linked-project":
    assert data==dict(action="linked-project",ref="project",id=rows[0]["id"],automatic=False)
    out["linked-project"]=dict(answer="Opened on this PC")
if data["action"]=="remote-open":
    if data["intent"]=="offer":
        assert data["id"]==rows[0]["id"] and data["speed"] is None
    else:
        assert data["intent"]=="run" and data["id"]==rows[1]["id"] and data["separate"] and data["speed"]=="fast"
if data["action"]=="device-setup" and data.get("waiting"):
    assert data["waiting"]==rows[0]["id"]
    out["device-setup"]=dict(invitations=[],reply="AIC1R_"+"a"*160,fingerprint="AE12-3478-BC89-43DE")
print(json.dumps(out[data["action"]]))
'@
[IO.File]::WriteAllText((Join-Path $testRoot "api_in_codex.py"),$fixture,[Text.UTF8Encoding]::new($false))
Push-Location -LiteralPath (Split-Path $PSScriptRoot -Parent)
$oldLib=$env:LIB
try {
    $env:LIB=$null
    $jobs=@'
import sys
from pathlib import Path
sys.path.insert(0,str(Path("plugins/api-in-codex").resolve()))
import tool_jobs as j
out=Path(sys.argv[1])/"requests.txt"
with out.open("w",encoding="utf8") as handle:
    for name,args in (("inspect",{"operations":[{"op":"info"},{"op":"read","path":"docs/demo.md"}]}),
                      ("exec",{"argv":["pwd"]}),("exec",{"argv":["python3","--version"]}),
                      ("exec",{"argv":["other","argument"]})):
        job,kind=j.new(name,args,"example","remote-control:demo","/folder")
        print(job["id"],j.draft(job),file=handle)
'@
    $jobs | python -I -B -X utf8 - $testRoot
    if($LASTEXITCODE){throw "Tool request check failed"}
    & $compiler /nologo /codepage:65001 /target:exe /main:PreviewEntry "/out:$output" "/lib:$framework\WPF" /r:WindowsBase.dll /r:PresentationCore.dll /r:PresentationFramework.dll /r:System.Xaml.dll /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Management.dll /r:UIAutomationClient.dll /r:UIAutomationTypes.dll /resource:src\Settings.xaml,Settings.xaml src\Launcher.cs src\Settings.cs src\ProjectPicker.cs src\RemotePicker.cs src\RemoteReader.cs src\ToolWindow.cs src\FolderPicker.cs checks\SettingsPreview.cs
    if($LASTEXITCODE){throw "Preview build failed"}
    & $output
    if($LASTEXITCODE){throw "Settings check failed"}
    Write-Output $testRoot
} finally { $env:LIB=$oldLib; Pop-Location }
