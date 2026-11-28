# Contributing to LocalMind

Use an Apple Silicon Mac and a native Python 3.13 environment for release validation. Set up the project as described in [README.md](README.md).

- Keep the existing PySide6 desktop and encrypted-vault architecture.
- Use synthetic conversations, memory entries, passphrases, and screenshots in tests and examples.
- Test schema changes with a temporary migrated vault and verify that interruption leaves the last committed vault usable.
- Keep Ollama requests on literal IPv4 loopback, with cloud policy verification before prompts.
- Run the full tests, runtime security diagnostic, and publication audit before handing off a release.
- Report potential privacy issues without attaching production data or credentials. See [SECURITY.md](SECURITY.md).
