# LocalMind security

## Data and encryption

| Data | macOS location |
| --- | --- |
| Encrypted chats, titles, memory, instructions and settings | `~/Library/Application Support/LocalMind/localmind.vault` initially, or `localmind-recovery-N.vault` in the same folder after reset |
| Optional archived encrypted copy | `~/Library/Application Support/LocalMind/vault-archives/` |
| Legacy plaintext database, with any SQLite sidecars | `~/Library/Application Support/LocalMind/localmind.sqlite3` and files with `-wal`, `-shm` or `-journal` suffixes |
| Verified migration backup | `~/Library/Application Support/LocalMind/legacy-backups/localmind-*.sqlite3` |
| Historical LocalMind logs | `~/Library/Application Support/LocalMind/logs/localmind.log*` |
| Ollama models, configuration, history and logs | Under `~/.ollama` by default, managed by Ollama |

SQLCipher had an arm64 CPython 3.13 wheel, but installation could not be verified with the sandbox network restriction. The supported implementation uses the tested arm64 `cryptography` wheel and ordinary SQLite in memory. The entire serialized SQLite image is encrypted with AES-256-GCM, including schema, index data, row metadata and free pages. A field-level design would leave SQLite metadata on disk and require separate measures for every sensitive value and journal. LocalMind uses an encrypted container and requires LocalMind to open it.

Argon2id derives a 256-bit key using a random 16-byte salt, 64 MiB of memory, three iterations and four lanes. Each save uses a fresh random 96-bit nonce. The format marker, salt and nonce are authenticated as associated data. The filename, file size and modification times remain observable. Ordinary operation keeps journals and SQLite temporary data in memory. Writes synchronize an encrypted staging file before publishing it atomically. A failed pre-publication write restores the previous in-memory image. Each save rewrites the whole vault and needs memory and free disk space proportional to its size.

New sensitive files use mode `0600` in mode `0700` directories. On startup the app restricts its data directory and existing LocalMind logs. The original legacy file retains its permissions and metadata inside the restricted directory. The app emits minimal diagnostic warnings to standard error and no longer writes its own log files. Ollama logging, custom ACLs and backup permissions are separate.

## Unlock, lock and change the passphrase

First launch prompts you to enter and confirm a passphrase. The minimum for new or changed passphrases is eight Unicode characters. Spaces count and are preserved exactly. A longer, unique passphrase is strongly recommended. Several randomly chosen words make a stronger passphrase than a predictable phrase of the same length. LocalMind never persists the passphrase or derived key and has no automatic unlock. Changing a passphrase requires the current one. If you lose it, a replacement vault cannot decrypt the original.

Each launch starts locked. A wrong passphrase or failed authentication leaves the vault in place. **Lock** clears the conversation view and draft immediately, dismisses open dialogs, cancels the active request, discards its partial reply and closes the in-memory database once workers stop. Previously committed messages remain. **Settings → Lock after inactivity** takes 1–120 minutes and defaults to 10. Locking discards cached key references where practical. Python, Qt, SQLite and Ollama cannot guarantee full erasure from memory.

Use **Settings → Change passphrase** while unlocked. Enter the current passphrase and confirm the replacement. LocalMind verifies the current credential and atomically writes a vault using a fresh salt and key. Older encrypted backups continue to require the passphrase in use when they were made.

## Migration and recovery

1. Quit all instances of LocalMind, including copies in Applications or `dist`. Start the current version. To migrate during first-time setup, explicitly select the original database or a migration backup under **Starting data**, enter your passphrase twice, and click **Protect LocalMind**. Importing the original database takes a SQLite write reservation to block writes during the copy. A standalone backup is read into memory and verified there.
2. SQLite's backup API makes a consistent plaintext backup, including committed WAL records. LocalMind checks its integrity, foreign keys and schema. It refuses triggers, views, and virtual tables in legacy imports. The source file and committed WAL are preserved, and the backup keeps the source timestamps. SQLite can use or update the WAL shared-memory index. LocalMind encrypts the complete SQLite image and verifies the reopened database against that image, including its records. It also checks that a wrong passphrase fails and ordinary SQLite cannot read the staged vault. Only then does it publish the encrypted file.
3. After unlock, verify your conversations, messages, memories and instructions. Keep the original and verified backup until you have a working encrypted backup and have decided how to handle the plaintext copies. An older LocalMind binary still uses plaintext storage. Retire that copy of the app before normal use.
4. If migration fails, close competing processes, check folder permissions and free space, and retry. A verified backup from a failed attempt can remain under `legacy-backups`. A file with a `.pending-` prefix can remain after an abrupt stop and should be treated as plaintext of uncertain completeness. If a legacy rollback journal is present, preserve the database and journal together and let SQLite recover a separate working copy before retrying. A corrupt or inaccessible encrypted vault always requires explicit recovery. The app does not switch to plaintext.

### Forgotten passphrase

1. Open **Forgot passphrase?** from the unlock screen. **Start with an empty vault** is selected by default. To import legacy data, explicitly select the original plaintext database or one of the listed migration backups.
2. Leave **Also save a private copy** checked to store a byte-for-byte encrypted copy in `vault-archives`. The archive directory uses mode `0700` and each copy uses mode `0600`.
3. Enter and confirm a new passphrase, then click **Create replacement vault**. LocalMind verifies the new encrypted vault before making it active. The original vault stays at its existing path, and LocalMind uses the highest-numbered `localmind-recovery-N.vault` on subsequent launches. Keep using a version that supports recovery vaults.

The original encrypted vault, previous replacement vaults, and existing plaintext sources and backups remain in place. Import copies the conversations, messages, memories, instructions and settings saved in the selected plaintext snapshot. An empty replacement starts without saved data. Data stored only in an older encrypted vault, including changes made after a plaintext snapshot, requires its original passphrase or another legitimate recovery key. LocalMind stores no separate recovery key.

To back up the active vault, quit LocalMind or lock it and copy the active encrypted file to a private backup location. Preserve any source WAL alongside its original database when making a raw filesystem copy. To open an old encrypted vault with its original passphrase, quit LocalMind and put a copy in the data folder under the next unused `localmind-recovery-N.vault` number above the current highest, with mode `0600`. Keep the existing files in place. LocalMind opens the copy as the active vault on launch.

## Ollama setup and verification

LocalMind sends HTTP requests only to literal `127.0.0.1:11434`. It ignores HTTP proxies and redirects. Before model discovery and again immediately before sending a prompt it requires Ollama's running `/api/status` response to report a boolean `cloud.disabled: true`. If that experimental endpoint is unavailable or changes shape, update to a compatible Ollama release before using chat. LocalMind filters cloud identifiers and models with remote metadata before sending the conversation. The app does not run search, tools, updates, model pulls, remote synchronization, request listeners, or account sign-in. [Ollama cloud configuration](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features), [Ollama status API implementation and tests](https://github.com/ollama/ollama/blob/main/cmd/launch/launch_test.go).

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

## Plaintext exports

Export Chat requires confirmation and a destination selected by the user. Choose a private directory outside the LocalMind data folder. An export and any staging file left by an interruption are plaintext, with mode `0600`. The exporter requires a new destination filename. Exports can enter system backups or synchronization if you choose a location managed by those services.

## Verify and archive legacy data

Quit LocalMind and other SQLite writers first. Run these commands from the project directory in an interactive Terminal. Passphrases are entered at a hidden prompt. Enter the existing passphrase only for vault verification and choose a long, unique passphrase for the archives.

```sh
legacy="$HOME/Library/Application Support/LocalMind"
.venv/bin/python -m scripts.vault_archive verify-vault --compare "$legacy/localmind.sqlite3"

archive="$HOME/LocalMind Legacy Archive"
mkdir -m 700 "$archive"
for source in "$legacy/localmind.sqlite3" "$legacy"/legacy-backups/*.sqlite3; do
  [ -f "$source" ] || continue
  target="$archive/${source##*/}.lma"
  .venv/bin/python -m scripts.vault_archive archive "$source" "$target" || break
  .venv/bin/python -m scripts.vault_archive verify-archive "$target" --against "$source" || break
done
```

The verifier reports row counts and the number of missing or changed rows at matching primary keys. Edits and settings changes can explain differences. It does not migrate or write the active vault.

An archive contains the exact original SQLite bytes, authenticated with AES-256-GCM and an Argon2id-derived key. Store a verified encrypted copy in a second private location. The archiver creates a new file and leaves originals and backups in place. It refuses SQLite sidecars, WAL-mode headers, and snapshots over 64 MiB. Preserve a live database and its sidecars together, and have SQLite produce a standalone copy before archiving it. Do not checkpoint or recover the original solely to make an archive. Keep the archive directory outside Git and avoid folders that automatically synchronize sensitive files.

For a restore drill, use `restore ARCHIVE NEW.sqlite3` in the same tool. It creates a new plaintext file in an owned mode-`0700` directory outside the active LocalMind data folder. Use an encrypted test location and verify that the restore matches the expected data before taking any action on the originals. The plaintext audit will continue to report the originals and backups until you explicitly decide how to handle them.

## Publication checks

Run `python scripts/publication_audit.py` before creating or pushing a release branch. The check covers reachable Git history, the index, and tracked or unignored working files. It reports category counts. Review ignored data locally, inspect source and history for private text, and verify the packaged bundle separately. Pattern matching can miss private content and can flag synthetic credentials.

## Threat model and remaining exposure

The vault is intended to protect copied files and encrypted backups against offline inspection and tampering, subject to a strong passphrase. Filesystem permissions limit access by other ordinary macOS accounts. Loopback binding prevents direct connections from other machines, while other local programs can still call the Ollama API. A compromised Ollama binary or a process impersonating it can read prompts while handling them. Local malware, privileged processes, screen capture, clipboard use, crash reports, swap and memory inspection can expose data during or after a session. LocalMind cannot control Ollama logs or internal model caches. Avoid debug request tracing with private data.

Enable FileVault in **System Settings → Privacy & Security → FileVault**, and store the recovery material securely. Use encrypted external backups for sensitive data. FileVault helps protect the Mac when powered down. Legacy files, backups, SSD remanence and existing snapshots can retain plaintext. Removing a file cannot guarantee erasure from those locations. [Apple FileVault instructions](https://support.apple.com/guide/mac-help/mh11785/mac).
