
# LocalMind

**A private AI chat app for macOS.** LocalMind runs installed [Ollama](https://ollama.com/) models on your Mac and keeps conversations, settings, and opt-in personal memories in a passphrase-protected encrypted vault. Once the software and model are downloaded, chat can work without an internet connection.

![Illustrated LocalMind interface](docs/interface-preview.svg)

*Illustrated interface example, not an actual screenshot. Replace with a screenshot made using fictional conversations when available.*

## Features

- Chat with locally installed Ollama models, with streaming replies and a Stop button.
- Save, search, rename, and reopen conversations; copy, retry, or export replies.
- Store personal memories and instructions in an encrypted local vault.
- Lock automatically after inactivity or manually; switch between light and dark themes.
- Low Memory Mode for Macs with limited RAM; model unloading after replies.

## Requirements

- **Apple Silicon Mac**, macOS 14 or newer.
- **Python 3.12 or 3.13**, running natively on Apple Silicon, if installing from source.
- [Ollama for macOS](https://ollama.com/download/mac) and enough RAM/disk space for your model. On an 8 GB Mac, start with `qwen3.5:0.8b`.

## Install and run

**1. Install and start Ollama.** Download it from [ollama.com/download/mac](https://ollama.com/download/mac), move it to Applications, and launch it. In Terminal, configure local-only operation for the current login session:

```sh
launchctl setenv OLLAMA_HOST 127.0.0.1:11434
launchctl setenv OLLAMA_NO_CLOUD 1
```

Fully quit and reopen Ollama so it reads the settings. Confirm its cloud mode is disabled:

```sh
curl --fail http://127.0.0.1:11434/api/status
```

The response must include `"cloud":{"disabled":true,...}`. LocalMind refuses inference if this cannot be verified. For persistent setup and troubleshooting, see [SECURITY.md](SECURITY.md#ollama-setup-and-verification).

**2. Download a local model.** For a Mac with 8 GB RAM:

```sh
ollama pull qwen3.5:0.8b
ollama list
```

**3. Install and launch LocalMind.** In Terminal:

```sh
git clone https://github.com/nick-vns/LocalMind.git
cd LocalMind
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

On the first launch, create and confirm a passphrase **at least 16 characters long**. Choose an installed model and start chatting. Keep your passphrase safely: there is no recovery key for an encrypted vault.

> Already have LocalMind installed? Run `.venv/bin/python main.py` in your existing project folder. A previously built `.app` does not automatically reflect source-code updates.

## Privacy

LocalMind sends prompts to Ollama at `127.0.0.1:11434`, requires Ollama cloud functions to be disabled, and does not use a remote AI provider. Conversations, memories, and settings are stored locally in an AES-256-GCM encrypted vault, with a key derived from your passphrase using Argon2id. Other programs on your Mac may still access Ollama or data while unlocked; local encryption does not protect against malware or a compromised operating system.

Read [SECURITY.md](SECURITY.md) for data locations, backups, passphrase recovery limitations, and security checks. **Plaintext chat exports and legacy databases are not automatically encrypted.**

## For developers

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python scripts/security_audit.py
./scripts/build_macos.sh
```

The build script creates `dist/LocalMind.app` on an Apple Silicon Mac. It is intended for personal testing and is not notarized.

See [CONTRIBUTING.md](CONTRIBUTING.md) for contributions and [SECURITY.md](SECURITY.md) for the threat model.
