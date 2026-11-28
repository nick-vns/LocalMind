# LocalMind security

## Initial audit

This checkout is a Python and PySide6 desktop application running on Apple Silicon. PySide workers use HTTPX for Ollama and the repository uses SQLite. The inspected Python runtime was native arm64 CPython 3.13.15.

| Area | Audit finding |
| --- | --- |
| Conversations and settings | The legacy SQLite database contained one conversation, ten messages, one memory and seven setting records. Ordinary SQLite read its schema and passed its integrity check. Titles, prompts, replies, memories and the personal system instruction were stored in plaintext. |
| Files and logs | The data and log directories were mode `0755`. The database and log were mode `0644`. The historical LocalMind log had 16 lines matching operational patterns. Existing exception logging could record exception text, and rotated logs could retain it. Historical filesystem snapshots and backups were outside the source audit. |
| Network and cloud | The client already ignored proxy environment variables and refused redirects and non-loopback hosts. It permitted alternate loopback ports and relied on model metadata without checking the running daemon's cloud policy. No live Ollama listener or cloud policy could be verified in the sandbox. One historical Ollama log entry reported a loopback listener. |
| Code and features | Source inspection found no LocalMind HTTP or WebSocket server, remote AI integration, telemetry, update checker, synchronization, account integration, or evaluation of chat text as code. The desktop renders messages as plain text and has no saved prompt library or document importer. |
| Temporary data | No application-owned prompt exports or explicit plaintext temporary copies were found in the legacy source. Ordinary SQLite could write rollback journals or, when enabled, WAL and temporary files. The local audit did not enumerate OS snapshots, caches or backups. |
| Credentials and source control | LocalMind did not read credential variables and the inspected environment showed no credential-like variable names. The Ollama data directory contained a mode `0600` private key managed by Ollama. Its contents were not inspected. No obvious credential signatures or production databases were found in the checkout's project files. Git metadata was absent, so the tracked index and history could not be audited. |

## Data and encryption

| Data | macOS location |
| --- | --- |
| Encrypted chats, titles, memory, instructions and settings | `~/Library/Application Support/LocalMind/localmind.vault` |
| Legacy plaintext database, with any SQLite sidecars | `~/Library/Application Support/LocalMind/localmind.sqlite3` and files with `-wal`, `-shm` or `-journal` suffixes |
| Verified migration backup | `~/Library/Application Support/LocalMind/legacy-backups/localmind-*.sqlite3` |
| Historical LocalMind logs | `~/Library/Application Support/LocalMind/logs/localmind.log*` |
| Ollama models, configuration, history and logs | Under `~/.ollama` by default, managed by Ollama |

SQLCipher had an arm64 CPython 3.13 wheel, but installation could not be verified with the sandbox network restriction. The supported implementation uses the tested arm64 `cryptography` wheel and ordinary SQLite in memory. The entire serialized SQLite image is encrypted with AES-256-GCM, including schema, index data, row metadata and free pages. A field-level design would leave SQLite metadata on disk and require separate measures for every sensitive value and journal. LocalMind uses an encrypted container and requires LocalMind to open it.

Argon2id derives a 256-bit key using a random 16-byte salt, 64 MiB of memory, three iterations and four lanes. Each save uses a fresh random 96-bit nonce. The format marker, salt and nonce are authenticated as associated data. The filename, file size and modification times remain observable. Ordinary operation keeps journals and SQLite temporary data in memory. Writes synchronize an encrypted staging file before publishing it atomically. A failed pre-publication write restores the previous in-memory image. Each save rewrites the whole vault and needs memory and free disk space proportional to its size.

New sensitive files use mode `0600` in mode `0700` directories. On startup the app restricts its data directory and existing LocalMind logs. The original legacy file retains its permissions and metadata inside the restricted directory. The app emits minimal diagnostic warnings to standard error and no longer writes its own log files. Ollama logging, custom ACLs and backup permissions are separate.

## Unlock, lock and change the passphrase

First launch prompts you to enter and confirm a passphrase of at least 16 characters. Several randomly chosen words make a stronger passphrase than a predictable phrase of the same length. LocalMind never persists the passphrase or derived key and has no automatic unlock. Keep the passphrase in a location you control. Losing it can permanently prevent recovery.

Each launch starts locked. A wrong passphrase or failed authentication leaves the vault in place. **Lock** clears the conversation view and draft immediately, dismisses open dialogs, cancels the active request, discards its partial reply and closes the in-memory database once workers stop. Previously committed messages remain. **Settings → Lock after inactivity** takes 1–120 minutes and defaults to 10. Locking discards cached key references where practical. Python, Qt, SQLite and Ollama cannot guarantee full erasure from memory.

Use **Settings → Change passphrase** while unlocked. Enter the current passphrase and confirm the replacement. LocalMind verifies the current credential and atomically writes a vault using a fresh salt and key. Older encrypted backups continue to require the passphrase in use when they were made.

## Migration and recovery

1. Quit all instances of LocalMind, including copies in Applications or `dist`. Start the hardened version and create your passphrase. It takes the application lock and acquires a SQLite write reservation to block writes during the copy.
2. SQLite's backup API makes a consistent plaintext backup, including committed WAL records. LocalMind checks its integrity, foreign keys and schema, preserves the source file and committed WAL and carries the source timestamps to the backup. SQLite can use or update the WAL shared-memory index. It encrypts the complete SQLite image and verifies the reopened database against that image, including its records. It also checks that a wrong passphrase fails and ordinary SQLite cannot read the staged vault. Only then does it publish the encrypted file.
3. After unlock, verify your conversations, messages, memories and instructions. Keep the original and verified backup until you have a working encrypted backup and have decided how to handle the plaintext copies. An older LocalMind binary still uses plaintext storage. Retire that copy of the app before normal use.
4. If migration fails, close competing processes, check folder permissions and free space, and retry. A verified backup from a failed attempt can remain under `legacy-backups`. A file with a `.pending-` prefix can remain after an abrupt stop and should be treated as plaintext of uncertain completeness. If a legacy rollback journal is present, preserve the database and journal together and let SQLite recover a separate working copy before retrying. A corrupt or inaccessible encrypted vault always requires explicit recovery. The app does not switch to plaintext.

To back up the encrypted database, quit LocalMind or lock it, then copy `localmind.vault` to a private backup location. To restore, quit LocalMind, keep a copy of the current vault, put the known-good encrypted copy at the path shown above, and set its mode to `0600`. Launch and use the backup's passphrase. For recovery from a legacy backup, work on a copy, keep the current vault separately, and place the verified SQLite backup at the legacy path before manually rerunning first-time setup. Preserve any source WAL together with its original database if making a raw filesystem backup rather than using SQLite's backup API.

## Ollama setup and verification

LocalMind sends HTTP requests only to literal `127.0.0.1:11434`. It ignores HTTP proxies and redirects. Before model discovery or inference it requires Ollama's running `/api/status` response to report a boolean `cloud.disabled: true`. If that experimental endpoint is unavailable or changes shape, update to a compatible Ollama release before using chat. LocalMind filters cloud identifiers and models with remote metadata before sending the conversation. The app does not run search, tools, updates, model pulls, remote synchronization, request listeners, or account sign-in. [Ollama cloud configuration](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features), [Ollama status API implementation and tests](https://github.com/ollama/ollama/blob/main/cmd/launch/launch_test.go).

**If you run Ollama in Terminal**, quit Ollama.app and other servers first. Start the server with:

```sh
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 ollama serve
```

**If you run Ollama.app**, quit it from the menu bar. In your logged-in macOS session, run the following and reopen Ollama.app. Recheck the launch settings after logging out or restarting. Ollama's desktop app manages its own updates. Use its update control if available, or use the Terminal server with the desktop app closed for offline operation. [Ollama official macOS environment instructions](https://docs.ollama.com/faq#how-do-i-configure-ollama-server), [Ollama update behavior](https://docs.ollama.com/faq#how-can-i-upgrade-ollama).

```sh
launchctl setenv OLLAMA_HOST 127.0.0.1:11434
launchctl setenv OLLAMA_NO_CLOUD 1
```

For persistent cloud configuration, add `"disable_ollama_cloud": true` to the JSON object in `~/.ollama/server.json`, preserving all other keys, then restart Ollama. Use `{"disable_ollama_cloud": true}` for a new file. Leave model paths and existing model files in place. LocalMind makes no changes to Ollama or other system services. [Ollama official local-only configuration](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features).

```sh
curl -q --noproxy '*' --fail http://127.0.0.1:11434/api/status
lsof -nP -iTCP:11434 -sTCP:LISTEN
.venv/bin/python scripts/security_audit.py
```

Verify `cloud.disabled` is `true`, and the listener belongs to Ollama and is exactly `127.0.0.1:11434`. If LocalMind is run from source, pass `--pid PID` to the diagnostic to check that process. The diagnostic sends only a loopback status request. It prints paths and permission modes, checks the vault format marker, scans the Git index heuristically and runs tests with temporary data. It returns a failing status for detected issues or required checks that cannot be confirmed. The marker identifies the format. Successful unlock authenticates the data.

For a runtime privacy check, monitor LocalMind and Ollama connections with `lsof -nP -i` or a macOS per-process network monitor during startup and generation, using a synthetic prompt. Observe connected sockets as well as listeners, including Ollama helpers. Repeat with Wi-Fi, Ethernet and any VPN disconnected after installing the model. For enforceable outbound blocking, use an operating-system outbound firewall or run offline. Static inspection alone cannot establish absence of egress. Disable any reverse proxy, port forward or tunnel that makes Ollama reachable from elsewhere.

## Threat model and remaining exposure

The vault is intended to protect copied files and encrypted backups against offline inspection and tampering, subject to a strong passphrase. Filesystem permissions limit access by other ordinary macOS accounts. Loopback binding prevents direct connections from other machines, while other local programs can still call the Ollama API. A compromised Ollama binary or a process impersonating it can read prompts while handling them. Local malware, privileged processes, screen capture, clipboard use, crash reports, swap and memory inspection can expose data during or after a session. LocalMind cannot control Ollama logs or internal model caches. Avoid debug request tracing with private data.

Enable FileVault in **System Settings → Privacy & Security → FileVault**, and store the recovery material securely. Use encrypted external backups for sensitive data. FileVault helps protect the Mac when powered down. Legacy files, backups, SSD remanence and existing snapshots can retain plaintext. Removing a file cannot guarantee erasure from those locations. [Apple FileVault instructions](https://support.apple.com/guide/mac-help/mh11785/mac).
