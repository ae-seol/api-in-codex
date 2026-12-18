---
name: api-in-codex-setup
description: "Open native Windows API in Codex settings only when the user selects its setup action or requests API in Codex settings."
---

# API in Codex settings

For explicit setup only, resolve <plugin-root> to the absolute path two levels above this skill's directory. Run once in the background.

    & '<plugin-root>\ApiInCodexHost.exe' setup

Show the returned confirmation or error. The user enters a project key privately in the Windows window. Never ask for it in chat, inspect the window, read credentials or send a request. Tell the user they can select @API in Codex in their Codex thread after saving.
