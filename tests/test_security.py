import asyncio
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys

import httpx
import pytest

from localmind.core.config import Config
from localmind.services.ollama_client import OllamaClient, OllamaError
from localmind.storage.database import open_database
from localmind.storage.recovery import active_vault, legacy_sources, reset_vault
from localmind.storage.repositories import Repository
from localmind.storage import secure
from scripts.security_audit import tracked_findings


PASSPHRASE = "synthetic test passphrase"
REPLACEMENT = "猫 aβ 🌲  "
PRIVATE = ("test title sentinel", "test user prompt sentinel", "test model response sentinel",
           "test private memory sentinel", "test system instruction sentinel")


def test_publication_scan_covers_vault_archives_and_pkcs12_names():
    from scripts.publication_audit import forbidden
    from scripts.security_audit import PRIVATE_NAME

    assert forbidden(b"vault-archives/plainly-named-backup")
    for path in ("certificate.p12", "certificate.PFX", "data.vault-old"):
        assert forbidden(path.encode())
        assert PRIVATE_NAME.search(path)


def add_data(repo):
    chat = repo.create_conversation("test:latest")
    repo.add_user(chat, PRIVATE[1], "test:latest")
    repo.rename(chat, PRIVATE[0])
    repo.save_reply(chat, PRIVATE[2], "test:latest")
    repo.save_memory(PRIVATE[3], True)
    repo.save_config(replace(Config(), system_prompt=PRIVATE[4], lock_minutes=22))


def assert_data(repo):
    chat = repo.conversations()[0]
    assert chat["title"] == PRIVATE[0]
    assert [row["content"] for row in repo.messages(chat["id"])] == list(PRIVATE[1:3])
    assert repo.memories()[0]["content"] == PRIVATE[3]
    assert repo.config().system_prompt == PRIVATE[4]
    assert repo.config().lock_minutes == 22


def test_encrypted_store_reopens_and_rotates(tmp_path):
    path = tmp_path / "private" / secure.VAULT_NAME
    secure.initialize(path, PASSPHRASE)
    with closing(secure.unlock(path, PASSPHRASE)) as db:
        add_data(Repository(db))
    blob = path.read_bytes()
    assert blob.startswith(secure.MAGIC)
    assert all(marker.encode() not in blob for marker in (*PRIVATE, "CREATE TABLE", "system_prompt"))
    assert list(path.parent.iterdir()) == [path]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    with closing(sqlite3.connect(path)) as plain:
        with pytest.raises(sqlite3.DatabaseError):
            plain.execute("SELECT name FROM sqlite_schema").fetchall()
    with pytest.raises(secure.UnlockError, match="Incorrect passphrase"):
        secure.unlock(path, REPLACEMENT)
    assert path.read_bytes() == blob
    with closing(secure.unlock(path, PASSPHRASE)) as db:
        assert_data(Repository(db))
        with pytest.raises(secure.UnlockError, match="Incorrect passphrase"):
            db.change_passphrase("incorrect", REPLACEMENT)
        assert path.read_bytes() == blob
        db.change_passphrase(PASSPHRASE, REPLACEMENT)
        Repository(db).save_memory("after rotation", True)
    with pytest.raises(secure.UnlockError):
        secure.unlock(path, PASSPHRASE)
    assert path.read_bytes()[len(secure.MAGIC):][:16] != blob[len(secure.MAGIC):][:16]
    with closing(secure.unlock(path, REPLACEMENT)) as db:
        assert_data(Repository(db))
        assert Repository(db).memories()[-1]["content"] == "after rotation"
    damaged = bytearray(path.read_bytes())
    damaged[-1] ^= 1
    path.write_bytes(damaged)
    with pytest.raises(secure.UnlockError):
        secure.unlock(path, REPLACEMENT)


def test_eight_unicode_characters_and_spaces_are_preserved(tmp_path):
    assert len(REPLACEMENT) == 8
    path = tmp_path / secure.VAULT_NAME
    with pytest.raises(ValueError, match="Minimum 8 characters"):
        secure.initialize(path, REPLACEMENT[:-1])
    assert not path.exists()
    secure.initialize(path, REPLACEMENT)
    with closing(secure.unlock(path, REPLACEMENT)):
        pass
    with pytest.raises(secure.UnlockError, match="Incorrect passphrase"):
        secure.unlock(path, REPLACEMENT.strip())


def test_source_entry_reports_version_and_active_ui_paths():
    from localmind import __version__

    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, str(root / "main.py"), "--ui-info"],
                            capture_output=True, text=True, check=True)
    assert f"LocalMind v{__version__}" in result.stdout
    assert "Running from: Python source" in result.stdout
    assert str(root / "localmind/ui/main_window.py") in result.stdout
    assert str(root / "localmind/ui/theme.py") in result.stdout


def test_custom_appearance_round_trips_in_encrypted_settings(tmp_path):
    path = tmp_path / secure.VAULT_NAME
    secure.initialize(path, PASSPHRASE)
    config = replace(Config(), theme="system", accent="#5641e9", button_style="Pill",
                     density="Compact", font_size="Large")
    with closing(secure.unlock(path, PASSPHRASE)) as vault:
        Repository(vault).save_config(config)
    assert b"#5641e9" not in path.read_bytes()
    with closing(secure.unlock(path, PASSPHRASE)) as vault:
        assert Repository(vault).config() == config


def test_migration_includes_wal_and_preserves_legacy(tmp_path):
    path = tmp_path / secure.VAULT_NAME
    source = tmp_path / secure.LEGACY_NAME
    with closing(open_database(source)) as legacy:
        legacy.execute("PRAGMA journal_mode = WAL")
        legacy.execute("PRAGMA wal_autocheckpoint = 0")
        add_data(Repository(legacy))
        original = source.read_bytes()
        wal = Path(f"{source}-wal")
        assert wal.stat().st_size > 32
        original_wal = wal.read_bytes()
        secure.initialize(path, PASSPHRASE, source)
        assert source.read_bytes() == original
        assert wal.read_bytes() == original_wal
    backup, = (tmp_path / "legacy-backups").iterdir()
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    with closing(open_database(backup)) as db:
        assert_data(Repository(db))
    with closing(secure.unlock(path, PASSPHRASE)) as db:
        assert_data(Repository(db))


@pytest.mark.parametrize("backup", [False, True])
@pytest.mark.parametrize("schema, message", [
    ("CREATE VIEW additional_view AS SELECT 1", "Unsupported trigger or view"),
    ("CREATE TRIGGER additional_trigger BEFORE INSERT ON settings BEGIN SELECT 1; END",
     "Unsupported trigger or view"),
])
def test_legacy_import_rejects_unexpected_schema_objects(tmp_path, backup, schema, message):
    from localmind.storage.recovery import initialize_from_source

    source = tmp_path / secure.LEGACY_NAME
    if backup:
        source = tmp_path / "legacy-backups" / "localmind-example.sqlite3"
    path = tmp_path / secure.VAULT_NAME
    with closing(open_database(source)) as connection:
        connection.execute(schema)
    before = source.read_bytes()
    with pytest.raises(sqlite3.DatabaseError, match=message):
        initialize_from_source(path, PASSPHRASE, tmp_path, source)
    assert source.read_bytes() == before
    assert not path.exists()


def test_migration_aborts_on_writer_or_failure(tmp_path, monkeypatch):
    source = tmp_path / secure.LEGACY_NAME
    path = tmp_path / secure.VAULT_NAME
    with closing(open_database(source)) as legacy:
        add_data(Repository(legacy))
        legacy.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            secure.initialize(path, PASSPHRASE, source)
        legacy.rollback()
        original = source.read_bytes()

        def fail(*args):
            raise OSError("simulated write failure")

        monkeypatch.setattr(secure, "create_verified", fail)
        with pytest.raises(OSError):
            secure.initialize(path, PASSPHRASE, source)
        assert not path.exists()
        assert source.read_bytes() == original
        backup, = (tmp_path / "legacy-backups").iterdir()
        with closing(open_database(backup)) as db:
            assert_data(Repository(db))


@pytest.mark.parametrize("source_kind", [None, "legacy", "backup"])
def test_reset_preserves_old_vault_and_uses_only_selected_source(tmp_path, source_kind):
    old = tmp_path / secure.VAULT_NAME
    source = tmp_path / secure.LEGACY_NAME
    with closing(open_database(source)) as db:
        add_data(Repository(db))
    secure.initialize(old, PASSPHRASE, source)
    with closing(secure.unlock(old, PASSPHRASE)) as db:
        Repository(db).save_memory("only in old vault", True)
    original = old.read_bytes()
    _, backup = legacy_sources(tmp_path)
    legacy_bytes = source.read_bytes(), backup.read_bytes()

    selected = {None: None, "legacy": source, "backup": backup}[source_kind]
    new = reset_vault(old, REPLACEMENT, legacy=selected, archive=True)
    assert new == active_vault(tmp_path)
    copy, = (tmp_path / "vault-archives").iterdir()
    assert stat.S_IMODE(copy.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(copy.stat().st_mode) == 0o600
    assert old.read_bytes() == copy.read_bytes() == original
    assert (source.read_bytes(), backup.read_bytes()) == legacy_bytes
    with pytest.raises(secure.UnlockError):
        secure.unlock(old, REPLACEMENT)
    with closing(secure.unlock(copy, PASSPHRASE)) as db:
        assert Repository(db).memories()[-1]["content"] == "only in old vault"
    with pytest.raises(secure.UnlockError):
        secure.unlock(new, PASSPHRASE)
    with closing(secure.unlock(new, REPLACEMENT)) as db:
        repo = Repository(db)
        if selected:
            assert_data(repo)
            assert len(repo.memories()) == 1
        else:
            assert not repo.conversations()
            assert not repo.memories()


def test_failed_import_keeps_active_vault_and_fresh_reset_can_be_retried(tmp_path):
    old = tmp_path / secure.VAULT_NAME
    secure.initialize(old, PASSPHRASE)
    original = old.read_bytes()
    backups = tmp_path / "legacy-backups"
    backups.mkdir()
    broken = backups / "localmind-invalid.sqlite3"
    broken.write_bytes(b"invalid SQLite snapshot")
    with pytest.raises(sqlite3.DatabaseError):
        reset_vault(old, REPLACEMENT, legacy=broken, archive=True)
    assert active_vault(tmp_path) == old
    assert old.read_bytes() == original
    assert not (tmp_path / "vault-archives").exists()
    first = reset_vault(old, REPLACEMENT)
    first_bytes = first.read_bytes()
    second = reset_vault(first, "third synthetic passphrase")
    assert active_vault(tmp_path) == second
    assert first.read_bytes() == first_bytes
    assert old.read_bytes() == original
    assert not (tmp_path / "vault-archives").exists()


def test_failed_persistence_restores_unlocked_state(tmp_path, monkeypatch):
    path = tmp_path / secure.VAULT_NAME
    secure.initialize(path, PASSPHRASE)
    original = path.read_bytes()
    with closing(secure.unlock(path, PASSPHRASE)) as db:
        repo = Repository(db)
        with monkeypatch.context() as patch:
            def fail(*args):
                raise OSError("simulated write failure")

            patch.setattr(secure, "publish", fail)
            with pytest.raises(OSError):
                repo.save_memory("failed write", True)
        assert not repo.memories()
        assert path.read_bytes() == original
        repo.save_memory("successful retry", True)
    with closing(secure.unlock(path, PASSPHRASE)) as db:
        assert [row["content"] for row in Repository(db).memories()] == ["successful retry"]


@pytest.mark.parametrize("endpoint", [
    "http://localhost:2345", "http://127.0.0.1:80", "http://[::1]:11434",
    "http://192.168.1.10:11434", "https://example.test", "http://127.0.0.1:11434?query",
])
def test_disallowed_endpoints(endpoint):
    with pytest.raises(ValueError):
        OllamaClient(endpoint)


@pytest.mark.parametrize("model", ["example:cloud", "example:latest-cloud", "example-cloud:latest",
                                  "https://example.test/model", "example.test:443/team/model"])
def test_rejects_cloud_model_before_any_http(model):
    def handle(request):
        pytest.fail("Model should be rejected without making a request")

    client = OllamaClient(Config().endpoint, httpx.MockTransport(handle))
    with pytest.raises(OllamaError, match="installed local"):
        asyncio.run(client.chat(model, [], 0.7, lambda _: None))


@pytest.mark.parametrize("status,body", [(200, {"cloud": {"disabled": False}}), (404, {}),
                                        (200, {"cloud": {"disabled": "true"}})])
def test_unverified_cloud_policy_stops_before_prompt(status, body):
    def handle(request):
        assert request.url.path == "/api/status"
        assert not request.content
        return httpx.Response(status, json=body)

    client = OllamaClient(Config().endpoint, httpx.MockTransport(handle))
    with pytest.raises(OllamaError, match="verify"):
        asyncio.run(client.chat("local:latest", [], 0.7, lambda _: None))


def test_private_content_never_logged(caplog):
    def handle(request):
        if request.url.path == "/api/status":
            return httpx.Response(200, json={"cloud": {"disabled": True}})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion"]})
        assert PRIVATE[1].encode() in request.content
        return httpx.Response(500, text=PRIVATE[2])

    client = OllamaClient(Config().endpoint, httpx.MockTransport(handle))
    with pytest.raises(OllamaError, match="500"):
        asyncio.run(client.chat("local:latest", [{"role": "user", "content": PRIVATE[1]}],
                                0.7, lambda _: None))
    assert "HTTP 500" in caplog.text
    assert all(marker not in caplog.text for marker in PRIVATE)


def test_no_private_data_or_secret_patterns_in_git_index():
    results = tracked_findings()
    if results is None:
        pytest.skip("Git index unavailable")
    assert not results


def test_git_index_scanner_reports_paths_for_private_data(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "--quiet")
    (tmp_path / "test.sqlite3-wal").write_bytes(b"synthetic placeholder")
    secret_shaped_value = "ghp_" + "x" * 30
    (tmp_path / "sample.txt").write_text(secret_shaped_value)
    git("add", "--", "test.sqlite3-wal", "sample.txt")
    monkeypatch.setattr("scripts.security_audit.ROOT", tmp_path)
    assert tracked_findings() == ["sample.txt", "test.sqlite3-wal"]


def test_migration_does_not_checkpoint_orphaned_wal(tmp_path):
    source = tmp_path / secure.LEGACY_NAME
    path = tmp_path / secure.VAULT_NAME
    child = """
import os
from pathlib import Path
import sys
from localmind.storage.database import open_database
from localmind.storage.repositories import Repository

db = open_database(Path(sys.argv[1]))
db.execute("PRAGMA journal_mode = WAL")
Repository(db).save_memory("committed to an orphaned WAL", True)
os._exit(0)
"""
    subprocess.run([sys.executable, "-c", child, str(source)], check=True)
    wal = source.with_name(source.name + "-wal")
    original, original_wal = source.read_bytes(), wal.read_bytes()
    secure.initialize(path, PASSPHRASE, source)
    assert source.read_bytes() == original
    assert wal.read_bytes() == original_wal
    with closing(secure.unlock(path, PASSPHRASE)) as db:
        assert Repository(db).memories()[0]["content"] == "committed to an orphaned WAL"


def test_encrypted_database_persists_across_processes(tmp_path):
    path = tmp_path / secure.VAULT_NAME
    secure.initialize(path, PASSPHRASE)
    with closing(secure.unlock(path, PASSPHRASE)) as vault:
        add_data(Repository(vault))
    child = """
from contextlib import closing
from pathlib import Path
import sys
from localmind.storage.repositories import Repository
from localmind.storage.secure import unlock

with closing(unlock(Path(sys.argv[1]), sys.stdin.read())) as db:
    assert Repository(db).config().lock_minutes == 22
    assert len(Repository(db).conversations()) == 1
"""
    subprocess.run([sys.executable, "-c", child, str(path)],
                   input=PASSPHRASE, text=True, check=True)


def test_publication_audit_finds_removed_history_without_printing_values(tmp_path):
    audit = Path(__file__).resolve().parents[1] / "scripts" / "publication_audit.py"

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "--quiet")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Test")
    path = tmp_path / "disguised.txt"
    marker = "ghp_" + "z" * 35
    path.write_bytes(secure.SQLITE_HEADER + marker.encode())
    git("add", "--", path.name)
    git("commit", "-qm", "Add synthetic fixture")
    git("rm", "-q", "--", path.name)
    git("commit", "-qm", "Remove synthetic fixture")
    result = subprocess.run(
        [sys.executable, str(audit)], cwd=tmp_path, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    assert "Reachable history — possible credential (1), private file signature (1)" in result.stdout
    assert "Index — no matches" in result.stdout
    assert marker not in result.stdout and path.name not in result.stdout
