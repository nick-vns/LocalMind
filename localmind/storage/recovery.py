"""Create a new active vault while retaining every previous encrypted vault."""
from contextlib import closing
import os
import re
import secrets
import stat
import tempfile
from pathlib import Path

from .migrations import migrate
from .secure import (
    LEGACY_NAME, VAULT_NAME, create_verified, initialize, legacy_counts,
    memory_database, private_path, publish, sync_directory, validate_passphrase,
    verify_database, verify_legacy_schema,
)

RECOVERY_NAME = re.compile(r"localmind-recovery-([1-9][0-9]{0,17})\.vault")


def active_vault(directory):
    generation = max(
        (int(match[1]) for path in directory.glob("localmind-recovery-*.vault")
         if (match := RECOVERY_NAME.fullmatch(path.name))),
        default=0,
    )
    return directory / (f"localmind-recovery-{generation}.vault" if generation else VAULT_NAME)


def owned_file(info):
    return stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()


def read_owned_file(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        if not owned_file(os.fstat(stream.fileno())):
            raise OSError("Unexpected recovery file type or owner.")
        return stream.read()


def legacy_sources(directory):
    """List local candidates without opening or displaying any private records."""
    backup_dir = directory / "legacy-backups"
    backups = []
    if not backup_dir.is_symlink() and backup_dir.is_dir():
        backups = sorted(backup_dir.glob("localmind-*.sqlite3"))
    candidates = [directory / LEGACY_NAME, *backups]
    return [path for path in candidates
            if os.path.lexists(path) and owned_file(path.lstat())]


def import_backup(destination, passphrase, source):
    if any(os.path.lexists(source.with_name(source.name + suffix))
           for suffix in ("-wal", "-shm", "-journal")):
        raise OSError("A migration backup must be a standalone SQLite snapshot.")
    with closing(memory_database(read_owned_file(source))) as db:
        verify_legacy_schema(db)
        verify_database(db)
        counts = legacy_counts(db)
        migrate(db)
        verify_database(db)
        if legacy_counts(db) != counts:
            raise ValueError("The imported row counts differ from the migration backup.")
        create_verified(destination, passphrase, db.serialize())


def initialize_from_source(destination, passphrase, directory, legacy):
    if legacy is not None and legacy not in legacy_sources(directory):
        raise OSError("The selected legacy source is unavailable.")
    if legacy is None or legacy == directory / LEGACY_NAME:
        initialize(destination, passphrase, legacy)
    else:
        validate_passphrase(passphrase)
        private_path(destination.parent, directory=True)
        import_backup(destination, passphrase, legacy)


def reset_vault(current, passphrase, *, legacy=None, archive=False):
    """Run under the application lock after the user confirms the reset."""
    validate_passphrase(passphrase)
    directory = current.parent
    private_path(directory, directory=True)
    if current != active_vault(directory) or not owned_file(current.lstat()):
        raise OSError("The active vault changed or has an unexpected file type or owner.")
    generation = RECOVERY_NAME.fullmatch(current.name)
    number = int(generation[1]) + 1 if generation else 1
    destination = directory / f"localmind-recovery-{number}.vault"
    if not RECOVERY_NAME.fullmatch(destination.name):
        raise OSError("Too many recovery vaults.")

    with tempfile.TemporaryDirectory(prefix=".localmind-verify-", dir=directory) as staging:
        prepared = Path(staging) / VAULT_NAME
        initialize_from_source(prepared, passphrase, directory, legacy)

        if archive:
            archive_dir = directory / "vault-archives"
            private_path(archive_dir, directory=True)
            copy = archive_dir / f"{current.stem}-{secrets.token_hex(8)}.vault"
            publish(copy, read_owned_file(current), create=True)
        os.link(prepared, destination)
        sync_directory(directory)
    return destination
