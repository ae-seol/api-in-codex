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

`@API in Codex setup` · `@API in Codex status` · `@API in Codex update`

<details>
<summary>Context and images</summary>

**Prompt only** sends the current prompt. **Full** sends earlier visible questions and final answers to the [OpenAI compaction API](https://developers.openai.com/api/docs/guides/compaction) on first use in a thread with prior text, including ordinary Codex turns. It stores the returned window encrypted on this PC and reuses it with new messages. The window can retain some original text. Switching models or replacing a key can require a new window. After upgrading from 0.5.x, save **Full** once to opt in.

Compaction and image input can cost extra. Reused context still counts as input. Near the model limit or after repeated large uncached inputs, the plugin suggests `@API in Codex compact`. Run it to compact again. Codex's own `/compact` is separate. Use `@API in Codex /one <prompt>` to omit earlier text for one turn.

**Images** starts **Off**. **Attached** sends current image attachments. **On request** sends images only with `@API in Codex /image <prompt>`. Without a new attachment, `/image` uses the last image in this thread if accessible. Reattach a specific older image when needed. Up to four PNG, JPEG or WebP files (20 MiB combined). Text compaction excludes the images.

</details>

<details>
<summary>Install details</summary>

Run `.\Install.cmd` from the repository root on Windows x64. It registers and verifies the plugin, then opens settings if needed. Restart Codex if the plugin is missing.

The installer uses an existing Python 3.10+ runtime or downloads a [checksum-verified private copy](https://www.python.org/downloads/release/python-31411/). The Windows executables are unsigned. Build them from `src/` with `.\build.ps1` if preferred.

The update command checks this repository's main branch, verifies the downloaded Git tree, and installs a newer version. Start a new chat to load changes. Generated files go to `api-output/`.

Settings refreshes the [GPT model list](https://developers.openai.com/api/reference/resources/models/methods/list) using your project key. It keeps the cached or bundled list when offline. Model visibility does not guarantee support for every tool, speed, or effort. [Fast](https://developers.openai.com/api/docs/guides/fast-mode) and [Ultrafast](https://developers.openai.com/api/docs/guides/ultrafast-mode) cost more.

Run `.\Install.cmd --remove` to unregister. To clear the saved key and context, use **Remove** in settings first.

</details>
