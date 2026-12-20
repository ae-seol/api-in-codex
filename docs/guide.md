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

Select **Continue** and choose a chat. **Fork to API** and **Fork to Codex** create a copy and keep the original.

<a href="chats.png"><img src="fork-to-api.png" width="380" alt="Select a Codex chat and choose Fork to API"></a> <a href="api.png"><img src="fork-to-codex.png" width="380" alt="Select an API chat and choose Fork to Codex"></a>

For automatic return, leave **Return as a new Codex chat** checked. After the reply, close all API windows on Windows or quit the API app with **⌘Q** on Mac.
