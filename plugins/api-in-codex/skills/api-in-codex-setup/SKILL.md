---
name: api-in-codex-setup
description: "Open desktop settings to select a project and start a new chat."
---

For a remote command, follow the neighboring api-in-codex skill instead. On Linux, setup runs on the server. Check remote status and explain the server key setup in the README. Never request a key in chat.

For an explicit desktop setup request, resolve the plugin root two directories above this skill. Keep the user's project directory and invoke the local launcher once.

Windows

    & '<plugin-root>\ApiInCodexHost.exe' setup

macOS

    python3 -I -B -X utf8 '<plugin-root>/api_in_codex.py' setup

Return its confirmation or error. Never inspect the key, settings window, or conversations. Never auto-submit a prompt or grant permissions.
