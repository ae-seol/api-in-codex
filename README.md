# API in Codex

Open a local API desktop or a paired computer's chat in an official Windows desktop window.

[한국어 사용법](README.ko.md)

**0.13.3** supports a Windows controller and server commands on Windows and Linux. The server must already be reachable in Codex Remote for the window workflow.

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

No prompt hook is installed. The standard desktop keeps its provider and sign-in. The local API profile follows the selected model, speed and effort. The initial preset is Astra 6.3, Max, Fast. Project permissions determine actual availability.

## Change project

Search saved projects from both profiles. **Browse** opens the Windows folder picker. You can also enter a local or WSL path. **Remote** lists saved projects on paired computers. **Device settings** manages pairing.

To open Settings on the controlling computer while viewing a remote chat, use **Copy chat link**, then open **API in Codex** from Windows Start. Paste the link in the search box and press Enter. The plugin looks up the project, device and chat on this PC. It does not monitor the clipboard. Installation in the primary Windows profile creates the shortcut. A host-side plugin command by itself cannot open a window on the controller.

![Project picker](docs/projects.png)

## Open a remote chat

1. In Settings, choose **Change → Remote project → View chats**. Pick a conversation and press **Open chat**. The separate Remote window is reused. Clear the checkbox to use the main desktop instead.
2. For a computer you own, **Share key → Set up and request** combines first installation and the public key request. **Set up server** installs without copying a key.
3. Choose **Run in this chat**. Append your first question to the activation draft before pressing Send. Afterwards, use ordinary text. **New chat** prepares a request for a blank conversation. Click the returned start link and add your first question to the draft. A first remote message still needs your Send action. An existing active chat can be reopened with **Open chat**.
4. Type **API off** to stop forwarding. Refreshing a window, closing it, or switching computers does not turn off the chat.

![Remote project](docs/remote.png)

![Remote chats](docs/remote-chats.png)

The controller reads the desktop's project metadata and local chat index in read-only mode. It only offers Remote Control devices. The short device label distinguishes computers with similar paths. Opening a chat requires no plugin on the host. If a chat hasn't been indexed, paste its plain Codex link under the matching remote project. A full link with the device ID permits a Run draft. A bare thread ID permits opening only. Check the folder in the official app. If there are no chats yet, start one on that host in Codex first.

The Remote window uses the [existing paired connection](https://learn.chatgpt.com/docs/remote-connections), the signed-in Codex home and a separate UI data directory. It uses the device and thread IDs from **Copy chat link**. The desktop's internal index format, window flags and device-specific link parameters can change between versions. No SSH, account export, public listener or continuously running plugin service is required.

### Share a project key with another computer you control

![Device approval](docs/share-key.png)

1. On the sending desktop open **View chats**, select a conversation with the receiving device and choose **Share key → Set up and request**. Send the public request in that exact chat.
2. Paste the public `AIC1R_` reply in Settings. You can start API mode for this chat at import, request one paid verification, or leave both off. Choose **Review and approve** and compare all four fingerprint groups with the receiver. Verify directly on the receiving device or via an independent trusted channel if there is any doubt. Reject mismatches.
3. Press **Send** on the encrypted import draft in the same conversation. Codes expire after 45 minutes and an accepted transfer cannot be replayed. A new request supersedes the previous one for that device and thread. Existing keys are never overwritten by this flow.
4. Each computer keeps an independent copy. On a headless computer the owner can initiate another copy from a private terminal with `python3 -I -B api_in_codex.py share` from the installed plugin folder. Each copy requires approval. No extra Codex pairing is created.

The first copy downloads [libsodium 1.0.22](https://www.nuget.org/packages/libsodium/1.0.22) from NuGet and checks the package and native library hashes. Supported platforms are Windows and Linux x64 or ARM64. The sender and receiver use short-lived [authenticated encryption keys](https://doc.libsodium.org/public-key_cryptography/authenticated_encryption). The paired chat carries a public challenge, a public reply and an encrypted package. Encrypted text can remain in the chat and desktop link history. Never paste the original API key into chat. Device names and routing IDs alone are insufficient proof of identity.

Windows uses DPAPI. On Linux a private directory holds the encrypted settings, with a separate mode 0600 wrapping key under `~/.config/api-in-codex`. The same OS user and administrators can still use the stored credentials. Removing a device from Remote does not revoke its copy. Rotate or revoke the key at OpenAI if a device is lost. Only use this with computers you own and trust.

### Server setup

The server needs the Codex CLI. Install in a clean folder on Windows with the following commands.

```powershell
git clone https://github.com/ae-seol/api-in-codex.git
Set-Location -LiteralPath .\api-in-codex
.\Install.cmd --no-open
.\Install.cmd --verify
```

On a Linux host with Python 3.10+, run `python3 -I -B install.py install-quiet` and `python3 -I -B install.py verify` in the checkout. This installs the commands. It does not establish a new device pairing or add Remote Control availability to an unsupported host.

On Windows, save the host's key in its **API in Codex** settings. You can also run `.\Install.cmd --server-key` yourself in a private, interactive Windows terminal on that computer. The hidden prompt saves the same user-scoped Windows DPAPI key as Settings. It refuses piped input. A new key replaces the desktop key for that Windows user.

For a headless host, a secret manager can supply `API_IN_CODEX_SERVER_KEY` to the server command. That variable takes precedence over the saved Windows key. Keep it out of chat, shell history, projects and general-purpose job environments. If the shell filters secrets, `remote status` reports a missing key. Never send a raw key to the controller.

| In the connected chat | Result |
| --- | --- |
| `@API in Codex remote status` | Check key presence without a project API call. |
| `@API in Codex remote diagnose` | Test the folder, a simulated local CLI session and TLS connectivity. This sends no model requests. |
| `@API in Codex remote on` | Activate text relay for this chat and working directory. |
| `API off` | Stop forwarding future requests. |
| `@API in Codex remote check` | Run one paid test with a random confirmation in an empty folder. |
| `@API in Codex remote new` | Return a blank native chat link and ID for the current host folder. |
| `@API in Codex remote run Review the tests` | Start or resume a read-only server API task. |
| `@API in Codex remote edit Fix the failing test` | Request edits within the server workspace. |
| `@API in Codex remote reset` | Start fresh on the next request. Stored history remains on the server. |

The visible chat keeps its original provider. The activation draft directs Codex to relay subsequent plain text tasks to an isolated [Codex CLI session](https://learn.chatgpt.com/docs/non-interactive-mode) and show its answer. The host checks the active conversation ID and working directory. An imported key requires activation for remote work. The server resumes previous API turns only. Older general messages, images and other attachments are not sent automatically.

Activation applies to the chat across its windows. It does not change the native provider. The outer model handles the relay and may skip it after a context change. Check the request count and short request reference, or use `remote status` to inspect the last successful call. Re-enable from **Run in this chat** if needed. The outer chat's own tools and compact action keep using its provider.

The server starts a short-lived authenticated loopback listener for each Run or Edit. Only the server-side adapter uses the project key. It sends requests to the OpenAI API and gives the worker a temporary local token. The CLI worker uses built-in tools with plugin loading disabled to avoid downloading another marketplace. The connected app keeps its plugins. A task can make multiple paid requests. Installation, navigation and creating a blank thread do not invoke the project API. The outer chat may consume its normal usage. If the app does not prefill a draft, type the command above.

## Project chats

![Project chats](docs/chats.png)

The list refreshes on activation and every 25 seconds while visible and active. **Open original** resumes a chat in its original profile. **Continue in API** or **Continue in Codex** creates an independent [Codex fork](https://learn.chatgpt.com/docs/app-server) through the selected conversation's last finished turn. The plugin stages the required local history files in the other profile without rewriting the originals. The destination can receive previous messages and tool results when you continue. Missing, incompatible, or conflicting history can prevent a fork.

Return on close is checked by default for Codex-to-API branches. Clear it before copying to opt out. It watches for process exit or a hidden API window for about 10 seconds, then attempts to create a new Codex branch if the conversation advanced. A tab change is not a close. Use **Continue in Codex** for manual return, including for new API chats. Find a new branch in **Project chats** if it hasn't appeared in the native sidebar yet. There is no live merge. The project files themselves are shared.

### Missing chats

Select the same computer, account, workspace and folder used for the original chat. Check the archive and other Git worktrees. **Include unassigned chats** includes matching chats without a project. For a drive root, the same switch also includes its unmatched subfolders. A more specific saved project keeps its own history. **Refresh** requests Codex's full metadata scan. The 25-second timer uses the fast index only. The [Codex thread list](https://learn.chatgpt.com/docs/app-server) can differ by provider, source, archive state and index freshness. Run `@API in Codex diagnose` on the host where the chat was created. Counts from other providers can include staged copies. A scan cannot restore deleted files or import remote chats.

## Operation

- The controller requires Python 3.11+ and the Windows desktop app. The Windows installer can download a checksum-verified private Python runtime if needed.
- The API profile lives under `%USERPROFILE%\.api-in-codex\official`. The Windows launcher starts the registered app alias with a separate Codex home, SQLite home and Electron user-data directory. This multi-instance technique is version-sensitive. It does not patch the app.
- A per-process authenticated loopback provider forwards only Responses and compaction requests for visible API-compatible catalog models to the OpenAI API. The project key is protected locally with Windows DPAPI. The child app receives a temporary local token. No ChatGPT cookies or login credentials are copied.
- API billing can include large tool contexts, automatic requests, media and compaction. The official app handles context and permissions. Account-specific integrations may differ.
- Close the API instance completely to stop its local connector. Run `Install.cmd --verify` to check the release, or `Install.cmd --remove` to unregister the plugin. Removing the plugin does not erase either chat profile.
- Run `checks/launcher.py`, `checks/remote.py`, `checks/roundtrip.py`, `checks/keys.py` and `checks/server_cli.py` with Python's `-I -B -X utf8` options. The integration checks use disposable profiles and simulated API responses.
