---
name: api-in-codex-setup
description: "Open Windows settings for API in Codex to manage a key, GPT model, speed, effort, context and image input."
---

# API in Codex Setup

For explicit setup only, resolve <plugin-root> to the absolute path two levels above this skill’s directory. Run once in the background.

    & '<plugin-root>\ApiInCodexHost.exe' setup

Skip the preamble where possible. If progress is required, use “API · setup”. Return only the command’s short confirmation or error. The user enters their key privately in the Windows window. Never ask for it in chat, inspect the window, read credentials or send a request.
