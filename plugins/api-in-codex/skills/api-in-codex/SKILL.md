---
name: api-in-codex
description: "Open local API in Codex settings, launch a Project API window, choose a local chat to continue, or check the last API speed."
---

# API in Codex

Use the installed plugin for explicit requests. A bare mention, Settings or 설정 opens `setup`. Keep the current local project as the working directory. Resolve the plugin root two levels above this skill directory.

| User request | Action |
| --- | --- |
| Settings, key, setup | `setup` |
| Run, new chat, 실행 | `run` |
| Continue, chats, 이어쓰기 | `chats` |
| Change project | `projects` |
| Status, speed, last receipt | `status` |
| Local chat counts | `diagnose` |
| Explicit plugin update | `update` |

On Windows run `& '<plugin-root>\launch.ps1' ACTION`. If script policy blocks the launcher, use Python 3.11+ directly with `python -I -B -X utf8 '<plugin-root>\api_in_codex.py' ACTION`. On macOS use `python3 -I -B -X utf8 '<plugin-root>/api_in_codex.py' ACTION`. Replace ACTION with one action above. The desktop launcher requires Windows or macOS. In WSL, use the Windows app to select a local WSL folder.

Report the launch result or error briefly. The user types the key only in the settings page and chooses which history to fork. Never request a key in chat, read saved credentials or pass a prompt to the launcher. Opening a window leaves this chat on its current provider. User messages go to the project API inside the separate API window. There are no forwarding hooks or Remote commands.

For speed, report the latest response for the whole API profile. Distinguish requested speed from the returned `serviceTier`. Missing speed is unknown. Effort is a separate setting.
