---
name: api-in-codex-setup
description: "Open the local settings page to save a project API key and choose a folder for the first API chat."
---

Keep the current local project directory. Use the installed plugin root two levels above this skill directory.

- Windows — `& '<plugin-root>\launch.ps1' setup`
- If script policy blocks the launcher — `python -I -B -X utf8 '<plugin-root>\api_in_codex.py' setup` with Python 3.11+.
- macOS — `python3 -I -B -X utf8 '<plugin-root>/api_in_codex.py' setup` with Python 3.11+.

The desktop launcher requires Windows or macOS. For WSL folders, use the Windows app. Report the command result briefly. Let the user enter the key in the local browser page, select a project and choose Run. Never request a key in chat, inspect credentials, auto-submit messages or approve permissions.
