---
name: api-in-codex
description: "Open API in Codex settings, start or continue a local Project API chat, or check the last response’s speed and tokens."
---

# API in Codex

Use the installed plugin for explicit requests. A bare mention, Settings or 설정 opens `setup`. Keep the current local project as the working directory. Resolve the plugin root two levels above this skill directory.

| User request | Action |
| --- | --- |
| Settings, key, setup | `setup` |
| Run, new chat, 실행 | `run` |
| Copy & Fork, Continue, chats, 이어쓰기 | `chats` |
| Change project | `projects` |
| Status, speed, tokens, last receipt | `status` |
| Local chat counts | `diagnose` |
| Explicit plugin update | `update` |

On Windows run `& '<plugin-root>\launch.ps1' ACTION`. If script policy blocks the launcher, use Python 3.11+ directly with `python -I -B -X utf8 '<plugin-root>\api_in_codex.py' ACTION`. On macOS use `python3 -I -B -X utf8 '<plugin-root>/api_in_codex.py' ACTION`. Replace ACTION with one action above. The desktop launcher requires Windows or macOS. In WSL, use the Windows app to select a local WSL folder.

Report the launch result or error briefly. The user types the key only in the settings page and chooses which history to fork. Never request a key in chat, read saved credentials or pass a prompt to the launcher. Opening a window leaves this chat on its current provider. User messages go to the project API inside the separate API window. There are no forwarding hooks or Remote commands.

Report speed and token usage for the API profile’s last response only. Use the returned `serviceTier` for speed. Cached and reasoning tokens are included in input and output respectively. Missing values are unknown. For auto-return status, report the returned chat count and elapsed time from `returned` and `closeMs` when available. Mention any incomplete return or tray notice.

For a single question, choose **Memoryless** in the API model picker. It sends only the current message and supported attachments, without tools. Codex keeps local history. Start a new chat before returning to regular mode to avoid sharing that history.
