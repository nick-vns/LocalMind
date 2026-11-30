# LocalMind

**Private, local AI chat for macOS.** LocalMind connects to AI models running on your Mac through [Ollama](https://ollama.com/). Your conversations, personal memories, and settings are kept in a passphrase-protected encrypted vault. Once Ollama and a model are installed, you can chat offline.

![LocalMind conversation with a local AI model](docs/screenshots/conversation.png)

## Download

**[Download LocalMind for macOS (Apple Silicon)](https://github.com/nick-vns/LocalMind/releases/tag/v0.1.0)**

Download the ZIP, extract `LocalMind.app`, and move it to Applications.

Ollama must be installed separately. See the installation instructions below.

## Features

- **Local AI chat:** Stream replies from installed Ollama models, stop generation, regenerate answers, and copy responses.
- **Conversation history:** Create, search, rename, reopen, delete, and export chats.
- **Personal memory:** Save optional memories and instructions for future conversations.
- **Encrypted storage:** Protect chats, memories, and settings with a passphrase; lock manually or after inactivity.
- **Customizable interface:** Light and dark appearance settings, adjustable interface controls, and a collapsible sidebar.
- **Model controls:** Switch between installed models, refresh the list, or unload a model. Low Memory Mode limits context and releases models after replies.

## Screenshots

| New conversation                                            | Unlock your vault                                                  |
| ----------------------------------------------------------- | ------------------------------------------------------------------ |
| ![LocalMind new chat screen](docs/screenshots/new-chat.png) | ![LocalMind passphrase unlock dialog](docs/screenshots/unlock.png) |

_Screenshots show an example conversation; AI responses depend on the model selected._

## Requirements

- Apple Silicon Mac. The **v0.1.0 ZIP requires macOS 27.0 or later** because of its bundled Python runtime. The ZIP was tested on macOS 27.0.
- [Ollama for macOS](https://ollama.com/download/mac).
- **Python 3.12 or 3.13** (native arm64) and Git if running from source.
- Enough available memory and disk space for the model you choose. **Smaller models** generally use fewer resources and respond faster; **larger models** may give more capable answers but require more memory. Actual usage also depends on model quantization, context size, and concurrent apps.

## Installation

### 1. Install Ollama and enable local-only mode

Download and launch [Ollama](https://ollama.com/download/mac). In Terminal, configure its macOS app for local-only operation:

```sh
launchctl setenv OLLAMA_HOST 127.0.0.1:11434
launchctl setenv OLLAMA_NO_CLOUD 1
```

**Quit Ollama completely, then reopen it.** Verify its status:

```sh
curl --fail http://127.0.0.1:11434/api/status
```

The response must report `"cloud": {"disabled": true}` (formatting may differ). LocalMind does not send chat prompts unless it can verify this setting. For persistent configuration, see [SECURITY.md](SECURITY.md#ollama-setup-and-verification).

### 2. Download a model

Choose a model that suits your computer. For example, start with a lightweight model:

```sh
ollama pull qwen3.5:0.8b
ollama list
```

You can also install other compatible local models, such as `qwen3.5:2b` or `qwen3.5:4b`, if your computer has sufficient resources. Model downloads require internet access; generation afterward can run offline.

### 3. Install and launch LocalMind

1. Open the [v0.1.0 GitHub release](https://github.com/nick-vns/LocalMind/releases/tag/v0.1.0). Under **Assets**, download `LocalMind-macOS-arm64.zip` and `LocalMind-macOS-arm64.zip.sha256`. The download is available once the release is published.
2. To verify the download, keep both files in Downloads and run:

   ```sh
   cd ~/Downloads
   shasum -a 256 -c LocalMind-macOS-arm64.zip.sha256
   ```

3. After the checksum reports **OK**, double-click the ZIP and move `LocalMind.app` to Applications. If you already have a copy there, keep both copies or use a different folder.
4. Open LocalMind. The app is **ad hoc signed and has no Apple notarization**. Gatekeeper may block the first launch. If you trust the verified download and macOS offers an exception, open **System Settings → Privacy & Security → Open Anyway** after the first launch attempt. Managed Macs may restrict this option. [Apple’s Gatekeeper guidance](https://support.apple.com/en-us/102445)
5. Create a passphrase of **at least 8 characters**, or unlock your existing vault with its passphrase. Select an installed Ollama model and start chatting. Both copies of LocalMind use the same vault for your macOS account. Keep your passphrase safe and quit one copy before starting the other.

The ZIP includes the Python runtime. Ollama and its models are installed separately.

### Run from source

```sh
git clone https://github.com/nick-vns/LocalMind.git
cd LocalMind
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

LocalMind cannot recover an encrypted vault without the original passphrase or a separate usable backup.

## Privacy

LocalMind communicates with Ollama at `127.0.0.1:11434` and requires Ollama cloud features to be disabled. It uses **AES-256-GCM** for the encrypted vault and **Argon2id** for passphrase-based key derivation. Local processing does not protect data against malware or other processes with access to your unlocked Mac or Ollama instance. Exported chat files and any legacy plaintext databases need separate protection.

Read [SECURITY.md](SECURITY.md) for the full privacy model, backup guidance, and security limitations.

## Development

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python scripts/security_audit.py
.venv/bin/python scripts/publication_audit.py
./scripts/build_macos.sh
```

The optional build script produces `dist/LocalMind.app` on Apple Silicon macOS. Personal builds are not notarized. See [CONTRIBUTING.md](CONTRIBUTING.md) for contributor information.



## License

LocalMind is open-source software licensed under the [MIT License](LICENSE).

You are free to use, modify, and distribute the application, including for commercial purposes, provided you retain the required copyright and license notices.

See the [LICENSE](LICENSE) file for details.



