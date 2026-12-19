$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$compiler = Join-Path $framework 'csc.exe'
$base = @('/nologo','/optimize+','/codepage:65001','/win32icon:src\app.ico')
$ui = @("/lib:$framework\WPF",'/r:WindowsBase.dll','/r:PresentationCore.dll',
        '/r:PresentationFramework.dll','/r:System.Xaml.dll','/r:System.Web.Extensions.dll',
        '/r:System.Windows.Forms.dll','/resource:src\Settings.xaml,Settings.xaml')
Push-Location -LiteralPath $PSScriptRoot
$oldLib = $env:LIB
try {
    $env:LIB = $null
    & $compiler @base @ui '/target:winexe' '/out:plugins\api-in-codex\API in Codex.exe' 'src\Launcher.cs' 'src\Settings.cs' 'src\ProjectPicker.cs' 'src\RemotePicker.cs' 'src\FolderPicker.cs'
    if ($LASTEXITCODE) { throw 'Settings build failed' }
    & $compiler @base "/lib:$framework\WPF" '/r:System.Management.dll' '/r:System.Web.Extensions.dll' '/r:UIAutomationClient.dll' '/r:UIAutomationTypes.dll' '/r:WindowsBase.dll' '/r:System.IO.Compression.FileSystem.dll' '/r:System.IO.Compression.dll' '/target:exe' '/out:plugins\api-in-codex\ApiInCodexHost.exe' 'src\Launcher.cs' 'src\Host.cs' 'src\RemoteReader.cs' 'src\ToolWindow.cs'
    if ($LASTEXITCODE) { throw 'Host build failed' }
} finally { $env:LIB = $oldLib; Pop-Location }
