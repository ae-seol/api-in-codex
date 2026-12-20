# [API in Codex](../README.md) · Guide

[한국어](guide.ko.md)

## 1. Open the API window

Select `@API in Codex` in a local chat. Check the [project](projects.png) and enter your [API key](https://platform.openai.com/api-keys) only in **Project key**.

Choose **Save and run**. Next time, just click [**Run**](settings.png).

<img src="first-run.png" width="412" alt="API in Codex settings with Atlas selected, the project key masked and Save and run ready">

## 2. Choose a model

Click the **model name** at the bottom right, then click it again in the pop-up. The slider sets reasoning effort, shown here as **Medium**.

<img src="model-controls.png" width="380" alt="1. Click the current model in the composer. 2. Click the model name below the effort level."> <img src="model-picker.png" width="380" alt="3. Select 6.3 Astra · Memoryless in the model list.">

- **Standard** and **Fast** use chat history and tools. Fast can cost more.
- **Memoryless** sends only the current message and supported attachments. No tools or prior context.

<img src="memoryless.png" width="764" alt="The Codex window shows Project API at the bottom left and 6.3 Astra · Memoryless in the composer">

> **Switching back?** Codex saves the chat locally. Start a new chat before switching to regular mode to keep Memoryless messages out of future requests.

## 3. Continue a chat

Open **Copy & Fork**, select a chat and choose **Continue with API** or **Continue with Codex**. The other window opens a copy and keeps the original intact. Continuing with API can send earlier messages and tool results to your project API.

<a href="chats.png"><img src="fork-to-api.png" width="380" alt="Select a Codex chat and choose Continue with API"></a> <a href="api.png"><img src="fork-to-codex.png" width="380" alt="Select an API chat and choose Continue with Codex"></a>

- To open the original, double-click a chat or focus it and press Enter.
- Choose **Refresh** to reload the list. For missing chats, use **Refresh ▾ → Rescan for missing chats**. Chats without a project appear only when you select their exact working folder.

## 4. Return to Codex automatically

Leave **Return as a new Codex chat** checked when using **New chat** or **Continue with API**. After the reply finishes, close the last API window on Windows. The plugin asks the API app to quit. On Mac, quit the API app with **⌘Q**. Closing a tab or minimizing a window keeps the session open.

Look for a **new chat** in the same Codex project. Existing chats stay separate. Empty and unchanged chats are skipped. Use `@API in Codex status` to check the last close time and number of chats returned.
