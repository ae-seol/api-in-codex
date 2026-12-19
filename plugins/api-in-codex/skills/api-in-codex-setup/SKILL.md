---
name: api-in-codex-setup
description: "Open the Windows settings to choose a project, start a new chat or continue an existing chat."
---

For a remote command, follow the neighboring api-in-codex skill instead. On Linux, setup runs on the server. Check remote status and explain the server key setup in the README. Never request a key in chat.

For an explicit Windows setup request, resolve the plugin root two directories above this skill. Keep the user's project directory and invoke the local launcher once.

    & '<plugin-root>\ApiInCodexHost.exe' setup

Return its confirmation or error. Never inspect the key, settings window, or conversations. Never auto-submit a prompt or grant permissions.
