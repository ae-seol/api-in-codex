# API in Codex

Start a project API chat in a separate desktop profile. Use tools on an existing Codex Remote computer from Windows, or relay text to a server API session.

**Version 0.15.0** · [한국어 사용법](README.ko.md) · [Download](https://github.com/ae-seol/api-in-codex/archive/refs/heads/main.zip)

## Run locally

1. Install the official desktop app and Codex CLI. On Windows extract the ZIP and run `Install.cmd`. Open a **local** chat and choose `@API in Codex`.
2. Check the project or select **Change**. Enter the project key in the settings window only. Select **Save and run**.
3. Next time, select **Run**. It opens a new chat and reuses the API profile when possible. **Edit** changes or removes a saved key.
4. In the **Project API** window, open the model picker. Choose **GPT-6.3 Astra · Standard** or **GPT-6.3 Astra · Fast**. Choose reasoning effort separately. **Max** is an effort level. The two speed entries use the same API model.

![Settings](docs/settings.png)

No Start Menu step is required. Use `.\Install.cmd --shortcut` for an optional shortcut. Existing shortcuts are maintained during updates. The Windows settings window and Python launcher are small unsigned executables built by `.\build.ps1`. The Windows installer can download a checksum-verified private Python runtime when needed.

The isolated profile has its own Codex home, SQLite files and desktop UI data. New profiles start with Astra 6.3, Max and Standard. An authenticated loopback adapter forwards model and compaction requests to OpenAI. Tools, attachments, compaction, retries and automatic requests can all incur charges. The official app manages permissions. Some account features may differ. The standard desktop keeps its login, provider and model selection.

### Speed in the API window

After upgrading, fully quit the **API** instance once, then use **Run** again from a local chat in the regular app. Closing a tab or hiding the window can leave the old process running. The desktop [loads the model catalog at startup](https://learn.chatgpt.com/docs/config-file/config-reference). Keep the existing profile. A fresh profile may show the desktop welcome and project trust screens.

The plugin adds speed choices to the isolated model list because the native speed button can be absent for a custom provider. Standard uses the original model ID. A Fast entry uses a local picker ID that the adapter maps to the same model with priority processing. Only listed API models and advertised speeds are eligible. [Astra 6.3](https://developers.openai.com/api/docs/models/gpt-6.3-astra) supports Standard and Fast. Fast costs twice as much for the same context length. [Ultrafast](https://developers.openai.com/api/docs/guides/ultrafast-mode) appears only on compatible models that advertise it, such as GPT-6.2 Sol on supported installations.

**Settings** shows the last API response for the entire local profile. `@API in Codex status` distinguishes `requestedTier` from `serviceTier` on the response. The API can serve [Fast requests](https://developers.openai.com/api/docs/guides/fast-mode) at Standard speed. Missing response metadata displays as unknown. The app can keep the last model for later chats.

## Use local API chat with paired tools

On Windows, **Local API** is preselected for a paired project when a local key is available. The Project API profile handles the conversation, images, compaction, model choice and final response. Tool requests go to one existing Remote chat. The ordinary Codex model there invokes the installed helper and returns its output. These turns can count toward ordinary Codex usage. Only the controller needs a project API key.

![Local API and remote tools](docs/linked.png)

1. In a local chat choose `@API in Codex → Change`, select a paired project, then **Use project → Local API**.
2. Under **Send tools via**, select a chat in the exact working directory. Give it a unique title across your devices. If the host needs the plugin or an update to 0.15.0 or later, select **Install tools**, review and send the installation draft on the host, then reopen Settings.
3. Select **Run**. The plugin adds a local project pointing to the paired folder and opens a new API chat. Review any folder trust prompt in the desktop app. Codex loads project settings only for trusted folders. Reopen previous local API chats under that project in the sidebar.
4. Ask which operating system and working folder the paired computer uses. Keep the dedicated Remote window available while a tool runs. The local conversation resumes after the output arrives.

**Auto-send read-only checks** covers system info, directory listings, short text reads, `pwd` and Python version checks. With this off, or for any other executable and arguments, review the tool draft in the Remote window and press **Send** yourself. Respond to permission prompts there. If a reply times out, inspect the actual task before retrying. Closing the local chat may leave a submitted command running.

The linked folder in `~/.api-in-codex/linked` holds instructions and [project-scoped MCP settings](https://learn.chatgpt.com/docs/config-file/config-reference). No repository files or remote history are copied. Only the linked folder disables local shell tools. Selected tool inputs and outputs remain in the receiving chat. The local project API sees the returned output. Keep private information and credentials out of tool requests. No SSH, new pairing, listening port on the host or always-on service is needed.

This experimental controller uses official paired chat links and a small Windows UI Automation adapter. It checks the dedicated Remote window, title, exact draft and result marker. It never types, captures the screen, uses the clipboard or approves permissions. The receiving helper checks the current user message, conversation, folder, expiry and single use. A checksum detects damaged copies. It does not authenticate the sender. Only one job runs at a time. Keep results short. File reads accept regular UTF-8 files. Switching chats or a truncated reply can interrupt collection.

## Use a server API key

The older server API workflow remains under **New chat** and **Existing chat**. The following key setup applies to those two tabs.

### Set up a paired computer

Use [Codex Remote](https://learn.chatgpt.com/docs/remote-connections) and the host's existing sign-in. Install on each receiving computer. Skip enrollment on devices that already have a key.

| Starting point | On the receiver | Manual sends |
| --- | --- | --- |
| Direct installation with receive mode | Run `.\Install.cmd --receive` on Windows or `python3 -I -B install.py install-receiver` on Linux or macOS. | One after approval if the invitation is visible |
| Installed without receive mode | Send `@API in Codex remote prepare` in a chat on that computer. | Preparation and import |
| Install from the controller | In local Settings select **Change → Remote project → Use project → Device setup → Prepare device** and send the draft. | Installation and import |

Receive mode creates a dedicated setup chat using one ordinary signed-in Codex turn when a key is missing. It uses a fixed setup notice, with no project key or work conversation. The host publishes a 45-minute public invitation in the new chat title. Standard installation and updates do not create this chat. Existing keys are preserved.

1. On the sending computer open **Device setup** in a project on the receiving computer. **Refresh** checks the paired chat catalog. If the invitation appears, go straight to **Review device**.
2. If the listing is delayed or the receiver needs installation, choose **Prepare device**. On Windows this prepares a request in the selected chat. Press **Send** and keep the public reply visible. For up to four minutes while setup is open, the plugin checks only the dedicated Remote window for the matching public code. It validates the proof against the request, device, chat and expiry. Close setup to stop checking.
3. Choose **Review device**. Compare all four fingerprint groups with the output on the receiving computer. Reject unknown invitations and mismatches. Approve locally, then press **Send** on the encrypted draft in the matching chat. Check the receiving computer's confirmation.
4. If Windows cannot read the reply, try **Refresh** with the public code visible or paste only the `AIC1R_` reply under **Other options**. **Use a setup chat** requests a separate receive-mode invitation. **Install only** skips key sharing. Mac uses the catalog-based setup flow.

![Device setup](docs/share-key.png)

![Matching public reply on Windows](docs/matched.png)

On Windows, `@API in Codex receipts` reads up to two recent structured receipt summaries shown in the separate Remote window. It makes no model request. The open conversation can change, so confirm the device and chat. Displayed values are informational. Only the API dashboard establishes charges. Windows UI Automation checks for the registered desktop package and the plugin's Remote profile. The reader has no click, input, clipboard or screenshot capability. It does not store conversation text. Hidden, unloaded or differently formatted text can be unavailable.

Only approve your own computers. Each copy can incur charges and authorize further copies. Disconnecting or uninstalling leaves the stored key in place. Revoke or rotate a lost key at OpenAI. Never put a raw key in a chat, URL, project or shell command. The one-time encrypted package may remain in desktop and link history.

Transfers use [libsodium](https://www.nuget.org/packages/libsodium/1.0.22) on x64 or ARM64, with package and binary hash checks on first use. The invitation flow uses a sealed box and an explicitly checked recipient fingerprint. The receiving plugin checks the setup thread, the host identifier where exposed, expiration and one-time use. Windows uses DPAPI. Linux and macOS use a local encrypted database and a separate user-only wrapping file in `~/.config/api-in-codex`. The same OS user and administrators have access.

### Work in a server API session

In a local chat open `@API in Codex` and choose **Change**. Select a saved Remote project and check the device label and path. To select an indexed conversation directly, paste a plain **Copy chat link** into the search field. A plugin command executed on another computer runs on that computer. No global clipboard monitor or prompt hook is used.

![Pick a project](docs/remote.png)

- **New chat → Run** prepares a creation request in the conversation shown under **Send request via**. Send it, open the returned link and include your first task in the activation draft. No earlier history is copied.
- **Existing chat → Run here** prepares an activation draft in the chosen conversation. Add the first task and send it. **Open** goes straight to the conversation without a draft.
- **API speed** sets the server worker to Standard or Fast for the activation draft. **Open** keeps the previous choice. Use `@API in Codex remote fast` or `@API in Codex remote standard` to switch while keeping the API conversation. The speed selector in the outer remote chat controls the outer model.
- After activation, send ordinary text. `API off` stops the relay. Activation is per conversation and working directory across windows and machines. Closing the window keeps the state.
- Missing conversation? Refresh the local index or paste a plain link in **Existing chat**. Opening by ID is supported. A draft needs a complete paired link. If the project has no chats, create one in the official app first.

![Start a remote chat](docs/remote-chats.png)

The outer Codex model receives the message and invokes the plugin. An isolated [Codex CLI session](https://learn.chatgpt.com/docs/non-interactive-mode) handles the task with the host's API key and resumes previous API turns. Attachments, earlier outer messages and outer chat compaction are outside this text relay. Check request counts and references because the outer model can omit a relay. References are short hashes of request IDs. Use the OpenAI usage dashboard for billing.

A separate Remote window reuses the existing sign-in. No SSH, additional pairing, external relay, or permanent server is required. The desktop's local index and multi-window flags can change. Deep links to existing paired chats use both host and thread IDs. A new-chat link with a host ID alone can land on a different computer. [Desktop links](https://learn.chatgpt.com/docs/reference/commands) prefill a draft. [Codex queue](https://learn.chatgpt.com/docs/developer-commands?surface=cli#cli-codex-queue) accepts a local session or an explicit server endpoint. A paired device ID is insufficient.

## Commands

| In a local chat | Action |
| --- | --- |
| `@API in Codex` | Settings for this folder |
| `@API in Codex run` | New project API chat |
| `@API in Codex chats` | Chats from both profiles |
| `@API in Codex status` | Key availability and last launch |
| `@API in Codex receipts` | Read the open Remote window's recent receipt fields on Windows |
| `@API in Codex diagnose` | Local history counts and index checks |
| `@API in Codex update` | Verify and install an updated version |

**Chats** opens the list only on demand. **Open original** resumes the same chat in its original profile. **Fork to API** and **Fork to Codex** copy required local history through the last completed turn into a new branch. Continuing may send earlier messages and tool results to the new provider. Project files are shared. There is no live history merge.

On Windows, return on close is checked by default for a branch from Codex to API. When the API process exits or its window stays hidden for about ten seconds, the plugin attempts to return a new Codex branch only if the conversation advanced. For new API chats or on Mac, fork back manually. Check the device, account, workspace, Git worktree and archived status if a chat is missing. **Refresh** requests a local metadata scan. The active Windows list checks the fast index every 25 seconds.

![Chats](docs/chats.png)

| In the paired chat | Action |
| --- | --- |
| `@API in Codex remote status` | Check key status, activation and last API receipt |
| `@API in Codex remote diagnose` | Check the folder, simulated CLI session and TLS without project API calls |
| `@API in Codex remote check` | One paid check in an empty folder |
| `@API in Codex remote new` | Blank native chat link for this folder |
| `@API in Codex remote on` | Enable text relay |
| `@API in Codex remote run Review the tests` | Read-only task |
| `@API in Codex remote edit Fix the tests` | Workspace edit within current permissions |
| `@API in Codex remote reset` | Fresh context for the next task, keeping older history |

## Platforms and checks

Run `python -I -B -X utf8 checks/paired.py` and `python -I -B -X utf8 checks/paired_cli.py` to test the tool protocol, the active message and the linked project with temporary data. Neither contacts a real paired computer.

- Windows uses the registered `chatgpt-desktop.exe` alias and Python 3.11+. `.\Install.cmd --no-open` installs quietly, `--verify` verifies and `--remove` unregisters the plugin. `--server-key` prompts privately in a terminal.
- Linux servers need Python 3.10+ and a full CLI with `bwrap` for sandboxed tools. Use `python3 -I -B install.py install-quiet` and `python3 -I -B install.py verify`. The same entry point accepts `server-key` and `remove`. An invocation-specific `API_IN_CODEX_SERVER_KEY` takes precedence over local storage. The server needs no GUI.
- The Mac desktop launcher is experimental. Use Python 3.11+, the signed app in Applications and `python3 -I -B install.py install`. Intel Mac Python, plugin installation, the CLI, encryption and AppKit window rendering were exercised under Darling on WSL. The official desktop needs Apple frameworks missing from that environment, including `Intents.framework`. Native macOS and Apple Silicon remain unverified.
- Run `checks/keys.py`, `checks/remote.py`, `checks/speed.py`, `checks/enrollment_cli.py` and `checks/server_cli.py` with `python -I -B -X utf8`. `checks/picker_cli.py` needs Python 3.11+ and the Astra 6.3 catalog. Windows also supports `checks/launcher.py`, `checks/roundtrip.py` and `.\checks\settings.ps1`. These checks use temporary data and local responses. `checks/peer_live.py` is a separate opt-in paid check for an installed, authorized host. It needs an explicit test label, runs one Standard task and one Fast task and creates a regular setup chat with a short result in its title.
- With the matching result open in the Windows Remote window, run `python -I -B -X utf8 checks/peer_read.py <test-label>` to check the displayed receipt fields without submitting another task. This checks the visible report only.
