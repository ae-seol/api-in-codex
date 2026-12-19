# API in Codex

Use the OpenAI API in your Codex chat on Windows.

**1. Tell Codex**

```text
Install https://github.com/ae-seol/api-in-codex
```

**2. Save your key**

Enter your [OpenAI project key](https://platform.openai.com/api-keys) in the settings window. Click **Save**. Keep your key out of chat.

**3. Start a new chat**

Select **API in Codex** from the `@` menu and ask a question.

```text
@API in Codex Create an Excel file with sample sales data.
```

Use `@API in Codex setup` to set the model, speed, reasoning effort and context. Check settings and token usage with `@API in Codex status`.

<details>
<summary>Install details</summary>

Run `.\Install.cmd` from the repository root on Windows x64. It registers and verifies the plugin, then opens settings if needed. Restart Codex if the plugin is missing.

The installer uses an existing Python 3.10+ runtime or downloads a [checksum-verified private copy](https://www.python.org/downloads/release/python-31411/). The Windows executables are unsigned. Build them from `src/` with `.\build.ps1` if preferred.

Only the current prompt is sent by default. Full conversation also sends earlier prompts and final replies in the same thread. API charges may apply. Generated files are saved in `api-output/`.

Speed starts at **Standard**. [Fast](https://developers.openai.com/api/docs/guides/fast-mode) and [Ultrafast](https://developers.openai.com/api/docs/guides/ultrafast-mode) cost more. Ultrafast is available on the two GPT-6.2 models only. **Default** leaves [reasoning effort](https://developers.openai.com/api/docs/guides/reasoning) to the model.

Run `.\Install.cmd --remove` to unregister. To clear the saved key, use **Remove key** in settings first.

</details>
