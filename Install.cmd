@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not "%~2"=="" goto usage
set "ACTION=install"
if "%~1"=="" goto run
if /i "%~1"=="--no-open" set "ACTION=install-quiet"
if /i "%~1"=="--shortcut" set "ACTION=install-shortcut"
if /i "%~1"=="--verify" set "ACTION=verify"
if /i "%~1"=="--remove" set "ACTION=remove"
if "%ACTION%"=="install" goto usage
:run
if not exist "%~dp0install-windows.ps1" (
  echo Missing install-windows.ps1. Please extract the entire package. 1>&2
  exit /b 1
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File "%~dp0install-windows.ps1" %ACTION%
exit /b %ERRORLEVEL%

:usage
echo Usage: Install.cmd [--no-open ^| --shortcut ^| --verify ^| --remove] 1>&2
exit /b 2
