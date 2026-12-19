# Windows PowerShell 5.1 and PowerShell 7. The installer reuses these checks.
function Get-ApiInCodexRuntime {
    Join-Path $env:LOCALAPPDATA 'API in Codex\runtime\python-3.14.11-x64'
}

function Get-ApiInCodexPythonFolders {
    Get-ApiInCodexRuntime
    foreach ($profileDir in @([Environment]::GetFolderPath('UserProfile'), $env:USERPROFILE) | Select-Object -Unique) {
        if (!$profileDir) { continue }
        "$profileDir\.cache\codex-runtimes\codex-primary-runtime\dependencies\python"
        "$profileDir\anaconda3"
        "$profileDir\miniconda3"
    }
    foreach ($hive in 'HKCU:', 'HKLM:') {
        foreach ($tag in Get-ChildItem -LiteralPath "$hive\Software\Python\PythonCore" -ErrorAction SilentlyContinue) {
            $key = Get-Item -LiteralPath "$($tag.PSPath)\InstallPath" -ErrorAction SilentlyContinue
            if ($key) { $key.GetValue('') }
        }
    }
    $env:PATH -split ';'
}

function Resolve-ApiInCodexPython([string]$Folder) {
    try {
        $Folder = $Folder.Trim().Trim('"')
        if ($Folder -notmatch '^[A-Za-z]:\\') { return }
        $Folder = [IO.Path]::GetFullPath($Folder).TrimEnd('\')
        if ($Folder.Length -lt 3 -or $Folder -eq $PWD.ProviderPath.TrimEnd('\')) { return }
        $exe = [IO.Path]::Combine($Folder, 'python.exe')
        if (![IO.File]::Exists($exe)) { return }
        # Ignore Store aliases and incompatible executables before starting a probe.
        $version = [Diagnostics.FileVersionInfo]::GetVersionInfo($exe)
        if (!(($version.FileMajorPart -eq 3 -and $version.FileMinorPart -ge 11) -or
              ($version.ProductMajorPart -eq 3 -and $version.ProductMinorPart -ge 11))) { return }
        $probe = [Diagnostics.ProcessStartInfo]::new()
        $probe.FileName = $exe
        $probe.WorkingDirectory = $Folder
        $probe.Arguments = '-I -B -X utf8 -c "import sys,sqlite3,ctypes,http.client,ssl;sys.exit(int(sys.version_info < (3,11)))"'
        $probe.UseShellExecute = $false
        $probe.CreateNoWindow = $true
        $probe.RedirectStandardError = $true
        $probe.RedirectStandardOutput = $true
        $child = [Diagnostics.Process]::Start($probe)
        try {
            if (!$child.WaitForExit(5000)) { $child.Kill(); return }
            if ($child.ExitCode -eq 0) { return $exe }
        } finally { $child.Dispose() }
    } catch { return }
}

function Find-ApiInCodexPython {
    foreach ($folder in Get-ApiInCodexPythonFolders) {
        $exe = Resolve-ApiInCodexPython $folder
        if ($exe) { return $exe }
    }
}

if ($MyInvocation.InvocationName -eq '.') { return }
if ($args.Count -ne 1 -or $args[0] -cnotin 'setup','run','chats','projects','status','diagnose','update') {
    [Console]::Error.WriteLine('Use launch.ps1 with setup, run, chats, projects, status, diagnose or update.')
    exit 2
}
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$python = Find-ApiInCodexPython
if (!$python) {
    [Console]::Error.WriteLine('Python 3.11+ unavailable. Run Install.cmd from the full package.')
    exit 1
}
# Leave the project working directory and CODEX_THREAD_ID untouched.
& $python -I -B -X utf8 "$PSScriptRoot\api_in_codex.py" $args[0]
exit $LASTEXITCODE
