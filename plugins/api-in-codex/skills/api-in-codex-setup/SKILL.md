---
name: api-in-codex-setup
description: "Open the Windows settings to choose a project, start a new chat or continue an existing chat."
---

For an explicit setup request, resolve the plugin root two directories above this skill. Keep the user's project directory and invoke the local launcher once.

    & '<plugin-root>\ApiInCodexHost.exe' setup

Return its confirmation or error. Never inspect the key, settings window, or conversations. Never auto-submit a prompt or grant permissions.
