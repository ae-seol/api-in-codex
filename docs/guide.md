# [API in Codex](../README.md) guide

Open a local project in a separate window of the official Codex desktop app. The **Project API** profile uses your OpenAI project key for model requests. Your regular Codex login, provider and model list stay in place.

**0.17.0** · [한국어](guide.ko.md) · [Download ZIP](https://github.com/ae-seol/api-in-codex/archive/refs/heads/main.zip) · [Remote test findings in Korean](remote-findings.ko.md)

## Start a chat

1. Install the [official desktop app](https://openai.com/codex/). The plugin can use its bundled Codex CLI. If your app lacks a plugin-capable CLI, install the [current CLI](https://github.com/openai/codex). Extract the ZIP and use the installer below.
2. In a **local** Codex project, choose **@API in Codex**. The plugin opens Settings in your default browser. If Codex still shows an older plugin, start a fresh local conversation.
3. Check **Project**. **Change** lists saved projects and accepts an absolute folder path or a plain local `codex://threads/<id>` link. On Windows it also lists installed WSL distributions.
4. Enter your project key only in **Project key**. Choose **New chat → Save and run** the first time, then **Run**. Type normally in the API window. Later runs reuse the API profile and request a new chat.
5. To resume a conversation, choose **Continue**, then select a chat. The badge shows which profile owns it.

<img src="settings.png" width="440" alt="Local project, saved key and New chat settings">

The initial command uses your current chat. The plugin has no prompt hooks, background forwarding, automatic Send or device key copying. An API window uses the same project files. Two agents editing the same files can conflict.

## Memoryless

Choose a model marked **Memoryless** for one question at a time. It uses Standard speed and your chosen reasoning effort. Each request contains the latest message and its supported attachments. Codex instructions, tools, prior messages and tool results stay out of the request. The plugin never opens a local file just because its path appears in the message.

Codex keeps the conversation locally. Switching back to regular mode or continuing a fork can send that history. Open a new chat first to keep it separate. If Codex asks to compact a long Memoryless chat, start a new chat instead.

## Install and update

| Platform | From the extracted folder |
| --- | --- |
| Windows | Run `Install.cmd`. Use `.\Install.cmd --no-open` to defer setup, `--verify` to check the installation or `--shortcut` for an optional Start Menu entry. |
| macOS | Install Python 3.11+ and the signed app in Applications. Run `python3 -I -B -X utf8 install.py install`. Use `verify` to check it. |
| Linux | `python3 -I -B -X utf8 install.py install-quiet` supports CLI installation, verification, status and diagnostics. The desktop launcher requires Windows or macOS. For a WSL project, launch the plugin on Windows. |

There are no custom executables in the plugin. Windows looks for an existing Python 3.11+ interpreter, including the Codex runtime. If needed the installer downloads a private x64 Python runtime from python.org and checks its SHA-256. If PowerShell policy blocks the script, use `python -I -B -X utf8 .\install.py install` with Python 3.11+. No policy change is needed.

To update, choose **@API in Codex update** or rerun the installer from the latest ZIP. After an upgrade, finish your work and quit the **API** instance once, then run it again. The app loads the catalog at startup.

When the API desktop has no saved projects, the plugin registers the selected folder before opening the requested chat. It preserves existing projects, sign-in, folder trust and your regular Codex settings. Review any folder trust prompt in the official app. If the app changes its storage format, it may show its own first-run screen.

## History and return

| Action | Result |
| --- | --- |
| **Open original** | Resume the selected conversation in its current profile. |
| **Fork to API** | Copy the selected local history into a new API branch. Earlier messages and tool outputs may be sent to the project API when you continue. |
| **Fork to Codex** | Create a new regular Codex branch from an API conversation. The earlier conversation stays intact. |
| **Return as a new Codex chat** | Selected by default for New chat and Fork to API. After a new turn, closing the API instance triggers a separate Codex branch. Empty and unchanged chats are skipped. |

<img src="chats.png" width="400" alt="Select a Codex conversation and fork to API"> <img src="api.png" width="400" alt="Select an API conversation and fork to Codex">

Closing a tab alone does not trigger return. On **Windows**, close all API windows. The watcher waits for the API process to exit or for its visible windows to disappear for about ten seconds. On **macOS**, quit the API app with **⌘Q**. Clicking the red close button can leave the app running. Only chats launched with return enabled are tracked. To return manually, use **Continue → API chat → Fork to Codex**. Forks have separate IDs and never merge back into the original thread.

Wait for an active turn to finish before forking. Open the returned chat in the regular Codex project list. Returning keeps your current window in place. The plugin prefers the app's bundled CLI so the copy can appear before you send a new message. If your version takes longer to list it, use **Continue → Codex chat → Open original** in settings. **Refresh**, **Rescan** and **Include unassigned chats** check both profiles. [Project picker preview](projects.png)

## Models, billing and privacy

- New profiles start with **GPT-6.3 Astra · Standard** and the model’s default reasoning effort. Updates preserve existing selections. Choose speed and effort in the API window. **Fast** can cost more.
- Settings shows input and output tokens for the latest response when the API reports them. **@API in Codex status** covers one response across the profile. Cached input and reasoning tokens are included in the input and output counts respectively. `requestedTier` shows the requested speed and `serviceTier` shows the speed the API returned.
- The plugin forwards Codex requests without adding prompts. Codex can include instructions, tool definitions and conversation history. Tool use and compaction can require several requests for one message. Check [API usage](https://platform.openai.com/usage) for totals.
- The official app manages files, tools, sandbox permissions and approvals. The adapter sends model inputs, including supported image attachments, tool results and compaction requests, to the OpenAI project API. These can incur charges. Some account-only features may be unavailable. Use your API dashboard to confirm billing.
- Settings uses a random loopback port, a single-use link and a session that expires after 15 minutes of inactivity. The API profile keeps its own history and user data under `~/.api-in-codex/official`. The adapter accepts authenticated loopback requests. The project key stays out of app arguments, chat and plugin logs.
- One saved key is shared by this OS user's local plugin profiles. Windows uses DPAPI. New macOS saves use a Keychain wrapping key and a hash-verified [libsodium](https://www.nuget.org/packages/libsodium/1.0.22) runtime downloaded on first use. Older macOS records remain readable. **Edit → Forget** removes the local credential. It cannot revoke the key or remove old copies on other devices.
- To unregister, run `.\Install.cmd --remove` or `python3 -I -B -X utf8 install.py remove`. Saved data and conversations are retained. Forget the key first if desired.

This release supports local projects only. Tests with existing Codex Remote connections required a remote model turn for each forwarded message. No tool-only route meeting the zero-remote-turn requirement was verified.
