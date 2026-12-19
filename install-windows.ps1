# Download a private runtime only for installation, never for verification or removal.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
if ($args.Count -ne 1 -or $args[0] -cnotin 'install','install-quiet','install-shortcut','verify','remove') {
    [Console]::Error.WriteLine('Run Install.cmd with a supported option.')
    exit 2
}
$action = $args[0]

function Assert-ApiInCodexRuntimePath([string]$Path, [string]$Parent) {
    if ($Path -ne [IO.Path]::GetFullPath($Path) -or [IO.Path]::GetDirectoryName($Path) -ne $Parent) {
        throw 'Unexpected location outside the private runtime folder.'
    }
    for ($name = $Path; $name; $name = [IO.Path]::GetDirectoryName($name)) {
        if ((Test-Path -LiteralPath $name) -and
            ((Get-Item -LiteralPath $name -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'A private runtime path is redirected. Install Python 3.11+ separately.'
        }
    }
}

function Install-ApiInCodexPython {
    if (![Environment]::Is64BitOperatingSystem) {
        throw 'Install Python 3.11+ before running Install.cmd on this PC.'
    }
    $target = [IO.Path]::GetFullPath((Get-ApiInCodexRuntime))
    if ($target -notmatch '^[A-Za-z]:\\') { throw 'The private runtime needs a local folder.' }
    $parent = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'API in Codex\runtime'))
    Assert-ApiInCodexRuntimePath $target $parent
    if (Test-Path -LiteralPath $target) { throw "The private Python runtime could not start. Check $target" }
    [void][IO.Directory]::CreateDirectory($parent)
    $stage = [IO.Path]::Combine($parent, [Guid]::NewGuid().ToString('N'))
    $archive = "$stage.zip"
    $url = 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip'
    $sha256 = '52B9775FE08EB7344068FB2EA161482CD78FDCCBBE921603271CD60AAAEC5964'
    try {
        Write-Host 'Downloading private Python 3.14.11 (x64) from python.org...'
        $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest -Uri $url -UseBasicParsing -OutFile $archive -TimeoutSec 120
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash -ne $sha256) {
            throw 'Python archive checksum mismatch. No runtime was installed.'
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        Assert-ApiInCodexRuntimePath $stage $parent
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $stage)
        if (!(Resolve-ApiInCodexPython $stage)) { throw 'The verified Python runtime could not start on this PC.' }
        Assert-ApiInCodexRuntimePath $stage $parent
        Assert-ApiInCodexRuntimePath $target $parent
        [IO.Directory]::Move($stage, $target)
        return [IO.Path]::Combine($target, 'python.exe')
    } finally {
        Assert-ApiInCodexRuntimePath $archive $parent
        [IO.File]::Delete($archive)
        if ([IO.Directory]::Exists($stage)) {
            Assert-ApiInCodexRuntimePath $stage $parent
            Remove-Item -LiteralPath $stage -Recurse -Force
        }
    }
}

try {
    $launcher = "$PSScriptRoot\plugins\api-in-codex\launch.ps1"
    $installer = "$PSScriptRoot\install.py"
    if (![IO.File]::Exists($launcher) -or ![IO.File]::Exists($installer)) {
        throw 'Missing installer files. Extract the entire package.'
    }
    . $launcher
    $python = Find-ApiInCodexPython
    if (!$python -and $action -like 'install*') { $python = Install-ApiInCodexPython }
    if (!$python) { throw 'Python 3.11+ unavailable. Run Install.cmd.' }
    & $python -I -B -X utf8 $installer $action
    exit $LASTEXITCODE
} catch {
    [Console]::Error.WriteLine("API in Codex setup failed. $($_.Exception.Message)")
    exit 1
}
