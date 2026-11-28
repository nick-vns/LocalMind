from contextlib import closing
import pytest

from localmind.storage.archive import (
    archive_legacy, comparison_counts, open_verified_snapshot, read_legacy,
    restore_legacy, verified_db,
)
from localmind.storage.database import open_database
from localmind.storage.repositories import Repository
from localmind.storage.secure import UnlockError, initialize
from scripts import security_audit, vault_archive

PHRASE = "synthetic archive test phrase"
PRIVATE = "synthetic archive message uniquely sensitive"


@pytest.fixture
def snapshots(tmp_path):
    active = tmp_path / "active"
    active.mkdir(mode=0o700)
    destination = tmp_path / "archives"
    destination.mkdir(mode=0o700)
    legacy = active / "localmind.sqlite3"
    with closing(open_database(legacy)) as db:
        Repository(db).add_user(None, PRIVATE, "test:local")
    return active, destination, legacy


def test_non_destructive_archive_and_byte_exact_restore(snapshots):
    active, destination, legacy = snapshots
    before = legacy.read_bytes()
    encrypted = destination / "original.lma"
    restored = destination / "restored.sqlite3"
    assert archive_legacy(legacy, encrypted, PHRASE, active)["messages"] == 1
    assert encrypted.stat().st_mode & 0o777 == 0o600
    assert PRIVATE.encode() not in encrypted.read_bytes()
    with pytest.raises(UnlockError):
        open_verified_snapshot(encrypted, PHRASE)
    with pytest.raises(UnlockError):
        restore_legacy(encrypted, restored, "incorrect", active)
    assert not restored.exists()
    assert restore_legacy(encrypted, restored, PHRASE, active)["messages"] == 1
    assert restored.read_bytes() == legacy.read_bytes() == before
    assert restored.stat().st_mode & 0o777 == 0o600
    existing = encrypted.read_bytes()
    with pytest.raises(FileExistsError):
        archive_legacy(legacy, encrypted, PHRASE, active)
    assert encrypted.read_bytes() == existing


def test_archive_rejects_sidecars_and_destination_aliases(snapshots):
    active, destination, legacy = snapshots
    alias = destination / "alias"
    alias.symlink_to(active, target_is_directory=True)
    with pytest.raises(ValueError, match="outside"):
        archive_legacy(legacy, alias / "copy.lma", PHRASE, active)
    sidecar = legacy.with_name(legacy.name + "-wal")
    sidecar.write_bytes(b"synthetic sidecar")
    with pytest.raises(ValueError, match="sidecars"):
        archive_legacy(legacy, destination / "copy.lma", PHRASE, active)
    assert sidecar.read_bytes() == b"synthetic sidecar"


def test_vault_verifier_prints_counts_without_writes(snapshots, monkeypatch, capsys):
    active, _, legacy = snapshots
    vault = active / "localmind.vault"
    initialize(vault, PHRASE, legacy)
    before = vault.read_bytes(), vault.stat().st_mtime_ns, vault.stat().st_ctime_ns
    monkeypatch.setattr(vault_archive, "data_directory", lambda: active)
    monkeypatch.setattr(vault_archive, "passphrase", lambda _: PHRASE)
    monkeypatch.setattr(vault_archive.sys.stdin, "isatty", lambda: True)
    assert vault_archive.main(["verify-vault", "--compare", str(legacy)]) == 0
    output = capsys.readouterr().out
    assert "messages: 1 legacy rows, 0 missing, 0 changed" in output
    assert PRIVATE not in output and PHRASE not in output
    assert (vault.read_bytes(), vault.stat().st_mtime_ns, vault.stat().st_ctime_ns) == before
    with closing(verified_db(read_legacy(legacy))) as snapshot:
        assert comparison_counts(snapshot, snapshot)["conversations"] == (1, 0, 0)


def test_audit_fails_on_residual_backups_or_sidecars(tmp_path):
    backups = tmp_path / "legacy-backups"
    backups.mkdir()
    assert not security_audit.legacy_artifacts(tmp_path)
    backup = backups / "old.sqlite3"
    backup.touch()
    assert security_audit.legacy_artifacts(tmp_path)
    backup.unlink()
    (tmp_path / "localmind.sqlite3-journal").touch()
    assert security_audit.legacy_artifacts(tmp_path)
