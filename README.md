# LocalMind

LocalMind is a private desktop AI chat app for one user. It streams replies from an installed Ollama model and keeps chats, settings, and explicit personal memory in a passphrase-protected SQLite vault on your Mac. Once the dependencies and model are installed, normal chat works offline.

## Features

- Search, rename, reopen, or delete conversations from the sidebar.
- Stream a reply, stop generation, retry or regenerate, and copy an assistant message.
- Switch between light and dark themes. Lock the workspace manually or after inactivity.
- Add and edit personal memory. Turn individual entries or all memory off in Settings.
- Export a conversation as plaintext only after confirming the warning and choosing a destination.

**Screenshot placeholder** — a screenshot using synthetic chats will be added before publication.

## Requirements

- Apple Silicon Mac with macOS Sonoma 14 or newer, as required by [Ollama](https://docs.ollama.com/macos).
- Current Ollama and sufficient free disk space and memory for your chosen model.
- Native arm64 Python 3.12–3.13 to run from source or build the app. Use the [Python macOS installer](https://www.python.org/downloads/macos/) if necessary. The built app bundles its own Python.

## Set up Ollama

1. In a browser, download [Ollama for macOS](https://ollama.com/download/mac). In Finder, open the download and move Ollama to **Applications**. Launch it and follow its prompt to install the Terminal command if offered. Ollama runs the model on this Mac.
2. In Terminal, verify the local API and CLI:

   ```sh
   curl --fail http://127.0.0.1:11434/api/tags
   ollama list
   ```

   The first command should return JSON containing a `models` list. An empty list is normal on a fresh install. If the connection is refused, open Ollama and retry. If the CLI is missing, use `/Applications/Ollama.app/Contents/Resources/ollama` in place of `ollama`.

3. Follow the [Ollama setup and verification in SECURITY.md](SECURITY.md#ollama-setup-and-verification) to bind Ollama to IPv4 loopback and disable cloud features. LocalMind requires the running server to report that cloud features are disabled.

4. On an 8 GB Mac, start with [Qwen 3.5 0.8B](https://ollama.com/library/qwen3.5:0.8b). If you already have an eligible local model, skip the download and choose the installed tag in LocalMind.

   ```sh
   ollama pull qwen3.5:0.8b
   ollama list
   ```

   Wait for the download to finish and check that `ollama list` includes the tag. If the pull fails, check free disk space and your internet connection.

## Run from source

From the LocalMind project directory, create an isolated Python environment.

```sh
python3 --version
python3 -c 'import platform; print(platform.machine())'
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

The second check should print `arm64`. If it prints `x86_64`, switch to a Terminal session outside Rosetta and use a native Python. If package installation fails with a download or DNS error, retry from a Terminal session with internet access. Verify installation with `.venv/bin/python -c 'import PySide6, httpx, platformdirs'`.

Create and confirm a passphrase on the first launch. To bring in existing plaintext data, select its source under **Starting data**. LocalMind verifies the data before importing it and leaves the source in place. On later launches, unlock with your passphrase. Check for **Ollama: Connected**, select an installed model, and send a message. **Refresh** rechecks models after you install one. **New Chat** starts a separate conversation. Press **Return** to send, **Shift–Return** for a newline, or **Command–Return** to send on macOS.

The version appears at the top of **Settings**. Running `.venv/bin/python main.py` loads the current source. A previously built `dist/LocalMind.app` or installed copy reflects the source from its own build. Rebuild it with `./scripts/build_macos.sh` to package source changes.

Use **Hide Sidebar** for more reading space. **⌘N** starts a conversation, **⌘K** reveals the sidebar and focuses search, **⌘,** opens Settings, and **⌘L** focuses the message box. **Esc** closes a dialog or stops an active reply in the chat window. Example prompts in an empty chat fill the message box so you can edit them before sending.

## Personal memory and settings

**Settings** groups appearance, startup behavior, and personal instructions under **General**. Choose the default model and inference settings under **AI Models**. A model chosen in an existing chat applies to that chat. **Privacy & Security** shows the inference and vault policies and contains the passphrase, lock, and inactivity controls.

Use **Memory** from the sidebar or Settings to add, edit, enable, and delete entries in the same encrypted vault. The **Personal memory** checkbox in Settings pauses memory for all new replies. LocalMind places enabled memories in a delimited section of the system message. The model can interpret these instructions differently, and its compliance can vary.

## Low Memory Mode

Low Memory Mode is on by default on machines with up to 8 GB of physical memory. Automatic selection prefers the installed `qwen3.5:0.8b`, then the smallest eligible installed model with a known size of 1.5 GiB or less. The app displays its choice and preserves explicit selections. If a saved tag becomes unavailable, choose another installed model before sending. Downloads are manual. Large models display a warning based on installed size relative to RAM. Actual memory use depends on the context, model, and other apps sharing unified memory.

Low Memory Mode requests 2,048 context tokens and sets `keep_alive` to zero, which tells Ollama to unload after the reply. This means the next request may need to load the model again. Outside Low Memory Mode, Settings lets you change the context size (default 8,192 tokens) and keep-alive time (default zero seconds). **Unload Model** asks Ollama to unload the selected model immediately. [Ollama memory and keep-alive documentation](https://docs.ollama.com/faq#how-do-i-keep-a-model-loaded-in-memory-or-make-it-unload-immediately)

The default prompt budget is 24 messages and 6,000 characters, including personal instructions and enabled memory. Low Memory Mode caps that character budget at 2,048. Character limits approximate token use, which varies by model and language. Shorten the latest message, instructions, or enabled memory if they exceed the budget. Older turns can drop out of the prompt while remaining in the encrypted vault. The chat shows up to 30 messages at a time. Use **Older messages** to view earlier pages and **Latest messages** to return to the newest page. Conversation export still includes the full saved chat.

LocalMind handles one generation at a time. **Stop** closes the active stream and keeps partial text from a new reply. If regeneration is interrupted, the original reply is restored. Locking closes the active stream and discards unsaved reply text. The live stream is plain text. Finished responses support Markdown formatting such as headings, lists, and code. Raw HTML is suppressed, links are inert, and images appear as text. **Copy** copies the original response.

## Architecture and local data

PySide6 widgets coordinate chat actions. Qt workers run asynchronous HTTP requests, so model loading and streaming stay off the GUI thread. The HTTP client uses Ollama's [model list](https://docs.ollama.com/api/tags), [model details](https://docs.ollama.com/api-reference/show-model-details), and [streaming chat](https://docs.ollama.com/api/chat) endpoints. It connects over loopback, ignores environment proxies, declines redirects, and checks that a model is local before sending a prompt. SQLite schema migrations run after unlock, and foreign keys delete dependent messages when a conversation is deleted.

| Data                                | macOS location                                               |
| ----------------------------------- | ------------------------------------------------------------ |
| Encrypted chats, memories, settings | `~/Library/Application Support/LocalMind/localmind.vault`    |
| Historical logs                     | `~/Library/Application Support/LocalMind/logs/localmind.log` |
| Ollama models and settings          | `~/.ollama`, managed by Ollama                               |

Use **Lock** to clear the screen, stop active generation, and require the passphrase again. See [SECURITY.md](SECURITY.md) for backup, migration and recovery instructions.

## Test and build

From the project directory in Terminal:

```sh
.venv/bin/python -m pip install -r requirements-dev.txt -c requirements-macos-arm64.txt
.venv/bin/python -m pytest -q
.venv/bin/python scripts/security_audit.py
.venv/bin/python scripts/publication_audit.py
.venv/bin/python -m scripts.check_ollama --model qwen3.5:0.8b
./scripts/build_macos.sh
open dist/LocalMind.app
```

- The pytest suite uses temporary databases and Ollama doubles. With PySide6 installed it also drives the desktop widgets offscreen.
- Run only the desktop suite from a normal macOS Terminal with `.venv/bin/python -m pytest -q tests/test_desktop.py`.
- The live check needs an already-running Ollama and an installed model. It prints the detected models, streams a short reply, and ends with `Stream completed.` Add `--model TAG` to use a particular model. If it fails, verify Ollama with the commands above.
- For a live desktop check on an 8 GB Mac, send a short prompt to `qwen3.5:0.8b` in Low Memory Mode. Watch Memory Pressure in Activity Monitor and check `ollama ps` during and after the reply. Repeat with **Stop** and **Lock** while a reply is streaming. The model should disappear from `ollama ps` once Ollama finishes releasing it. Very large vaults can still use significant memory because the existing encrypted snapshot format keeps a decrypted SQLite database in RAM while unlocked.
- A successful build reports `Built dist/LocalMind.app`. Drag that bundle into **Applications** in Finder to install it, and launch it while Ollama is running. If the build fails at dependency import, install `requirements-dev.txt` in the same environment. If the app does not launch, try running `dist/LocalMind.app/Contents/MacOS/LocalMind` in Terminal to see startup errors.
- The personal build is not Developer ID–signed or notarized. PyInstaller may apply the ad hoc signature required for arm64 code. If macOS blocks a copy you built and trust, try opening it once, then use **System Settings → Privacy & Security → Open Anyway** if offered. See [Apple's guidance](https://support.apple.com/102445).

### Desktop acceptance check

1. Launch the app with Ollama stopped and confirm the setup message. Start Ollama, click **Refresh**, and confirm that installed local chat models appear.
2. Create a chat. Send a prompt that requests a long reply. Confirm text appears progressively, the composer remains responsive, and **Stop** works. Use **Regenerate** and **Copy** on the assistant reply.
3. Add enabled memory such as `When asked for my verification word, answer JUNIPER.` Ask for your verification word in a new chat. Disable the entry and repeat in a fresh chat. Check settings persistence by changing the theme and personal instructions before quitting.
4. Rename a chat, quit, and reopen. Confirm the title, saved messages, instructions, theme, and memory remain. Delete the test chat and verify it disappears.
5. With the model downloaded and Ollama running, disconnect Wi‑Fi and any Ethernet connection. Send another message and confirm a full reply.

## Troubleshooting and limitations

- If the model menu stays empty, verify that Ollama is running on `127.0.0.1:11434`, that the daemon reports cloud disabled, and that a local chat model is installed.
- If you forgot your passphrase, use **Forgot passphrase?** on the unlock screen to create a replacement vault and keep the locked vault in place. See [SECURITY.md](SECURITY.md#forgotten-passphrase) for the archive and optional import steps.
- The supported desktop target is Apple Silicon macOS. The local app uses an ad hoc signature and is intended for local testing.
- Ollama receives chat context in memory. Other programs running under the same account can access the Ollama API. Malware, clipboard history, crash reports, and memory inspection can expose active or recently used data.
- LocalMind has no account, telemetry, cloud provider, public listener, shell execution, or automatic export. Ollama itself has its own update, logging, and model management behavior.

To uninstall the app, quit LocalMind and move the application bundle to Trash. Your vault and other LocalMind data remain under Application Support.
