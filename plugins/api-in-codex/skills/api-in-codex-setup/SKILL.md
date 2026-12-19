---
name: api-in-codex-setup
description: "Open API in Codex settings on Windows or check local setup on macOS and Linux."
---

# API in Codex Setup

For explicit setup only, resolve <plugin-root> to the absolute path two levels above this skill’s directory. Run the command for the current platform once.

On macOS and Linux, check the local configuration.

    python3 -I -B -X utf8 '<plugin-root>/api_in_codex.py' connect

On Windows, open settings in the background.

    & '<plugin-root>\ApiInCodexHost.exe' setup

Skip the preamble where possible. If progress is required, use “API · setup”. Return only the command’s short confirmation or error. The user enters their key privately in the Windows window. Never ask for it in chat, inspect the window, read credentials or send a request.
