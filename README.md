# API in Codex

Open the official Windows desktop app in a separate profile billed to your OpenAI API project.

[한국어 사용법](README.ko.md)

**0.11.1 · Windows only.** This release replaces the old in-chat relay. Keep the [0.7.0 checkout](https://github.com/ae-seol/api-in-codex/tree/b9ee3b89190a35c6a8245e7a2f4be106cdec22e3) if you need its macOS or Linux preview.

## Run

Install the Windows Codex desktop app, its registered `chatgpt-desktop.exe` execution alias and the Codex CLI. Extract the release, run `Install.cmd`, then open your project in Codex. Select **API in Codex** from the @ menu. Enter your project key in Settings if needed. **Run with new chat** opens a new composer in the existing API profile, starting it only if necessary. **Continue with chat** expands the project chat list. To rebuild the unsigned executables, run `.\build.ps1`.

![Settings](docs/settings.png)

| Command | Action |
| --- | --- |
| `@API in Codex` | Open Settings for this project. |
| `@API in Codex run` | Open a new API chat in the selected project. |
| `@API in Codex chats` | Browse chats in this folder across both profiles. |
| `@API in Codex status` | Check local readiness and the last launch. |
| `@API in Codex diagnose` | Ask Codex to check the current project's local chat index. Returns counts only. |
| `@API in Codex update` | Verify and install a newer version from this repository. |

No prompt hook or in-chat relay is installed. The standard desktop keeps its provider and sign-in. The separate profile follows the selected model, speed and effort. The initial preset is Astra 6.3, Max, Fast. Project permissions determine actual availability.

## Change project

Search saved projects from both profiles. **Browse** opens the Windows folder picker. You can also enter a local or WSL path. **Remote** lists paired-device projects from the signed-in profile. SSH is excluded. Select **Copy name** and use `Ctrl+Alt+Shift+O` in the signed-in app to select the project. **Device settings** manages pairing. [Desktop links](https://learn.chatgpt.com/docs/app/commands) support direct local paths. [Remote work](https://learn.chatgpt.com/docs/remote-connections) uses the host’s credentials.

![Project picker](docs/projects.png)

## Connected Windows PC

Select the remote project and click **Copy install**. Paste the request in a Codex chat running on that PC. No key, path, or device identifier is included. You can also run the following in a clean directory on the host.

```powershell
git clone https://github.com/ae-seol/api-in-codex.git
Set-Location -LiteralPath .\api-in-codex
.\Install.cmd --no-open
.\Install.cmd --verify
```

Open a new chat on that PC and run `@API in Codex setup`. Enter a separate project key privately in its Windows settings window. Launching the API desktop opens a window on **that PC**. It doesn't stream the window to the controlling computer or switch the existing Remote Control chat's provider. The launcher does not forward project keys, copy account logins or run an external remote server.

![Remote setup](docs/remote.png)

## Project chats

![Project chats](docs/chats.png)

The list refreshes on activation and every 25 seconds while visible and active. **Open original** resumes a chat in its original profile. **Continue in API** or **Continue in Codex** creates an independent [Codex fork](https://learn.chatgpt.com/docs/app-server) through the selected conversation's last finished turn. The plugin stages the required local history files in the other profile without rewriting the originals. The destination can receive previous messages and tool results when you continue. Missing, incompatible, or conflicting history can prevent a fork.

Return on close is checked by default for Codex-to-API branches. Clear it before copying to opt out. It watches for process exit or a hidden API window for about 10 seconds, then attempts to create a new Codex branch if the conversation advanced. A tab change is not a close. Use **Continue in Codex** for manual return, including for new API chats. Find a new branch in **Project chats** if it hasn't appeared in the native sidebar yet. There is no live merge. The project files themselves are shared.

### Missing chats

Select the same computer, account, workspace and folder used for the original chat. Check the archive and other Git worktrees. **Include unassigned chats** includes matching chats without a project. For a drive root, the same switch also includes its unmatched subfolders. A more specific saved project keeps its own history. **Refresh** requests Codex's full metadata scan. The 25-second timer uses the fast index only. The [Codex thread list](https://learn.chatgpt.com/docs/app-server) can differ by provider, source, archive state and index freshness. Run `@API in Codex diagnose` on the host where the chat was created. Counts from other providers can include staged copies. A scan cannot restore deleted files or import remote chats.

## Operation

- Windows only. Requires Python 3.11+ and the Windows desktop app. The installer can download a checksum-verified private Python runtime if needed.
- The API profile lives under `%USERPROFILE%\.api-in-codex\official`. The Windows launcher starts the registered app alias with a separate Codex home, SQLite home and Electron user-data directory. This multi-instance technique is version-sensitive. It does not patch the app.
- A per-process authenticated loopback provider forwards only Responses and compaction requests for visible API-compatible catalog models to the OpenAI API. The project key is protected locally with Windows DPAPI. The child app receives a temporary local token. No ChatGPT cookies or login credentials are copied.
- API billing can include large tool contexts, automatic requests, media and compaction. The official app handles context and permissions. Account-specific integrations may differ.
- Close the API instance completely to stop its local connector. Run `Install.cmd --verify` to check the release, or `Install.cmd --remove` to unregister the plugin. Removing the plugin does not erase either chat profile.
- Test locally with `python -I -B -X utf8 checks/launcher.py` and `python -I -B -X utf8 checks/roundtrip.py`. The latter uses two temporary Codex profiles and a local fixture server.
