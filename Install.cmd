@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "HOST=%~dp0plugins\api-in-codex\ApiInCodexHost.exe"
if not exist "%HOST%" (
  echo Missing ApiInCodexHost.exe. Please extract the entire package. 1>&2
  exit /b 1
)
set "ACTION=install"
if "%~1"=="" goto run
if /i "%~1"=="--no-open" set "ACTION=install-quiet"
if /i "%~1"=="--shortcut" set "ACTION=install-shortcut"
if /i "%~1"=="--receive" set "ACTION=install-receiver"
if /i "%~1"=="--verify" set "ACTION=verify"
if /i "%~1"=="--server-key" set "ACTION=server-key"
if /i "%~1"=="--remove" set "ACTION=remove"
if "%ACTION%"=="install" (
  echo Usage: Install.cmd [--no-open ^| --receive ^| --shortcut ^| --verify ^| --server-key ^| --remove] 1>&2
  exit /b 2
)
:run
"%HOST%" %ACTION%
exit /b %ERRORLEVEL%
