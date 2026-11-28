"""Non-destructive archival of standalone legacy SQLite snapshots."""

import os
import secrets
import sqlite3
import stat
from contextlib import closing

from .secure import (
    LEGACY_TABLES, MAGIC, derive, legacy_counts, memory_database, publish, seal, unseal,
    validate_passphrase, verify_database,
)

MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
SQLITE_SIDECARS = ("-wal", "-shm", "-journal")
ARCHIVE_MAGIC = b"LocalMindArchive\x01"


def read_snapshot(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid():
            raise OSError("Expected an owned regular file.")
        if before.st_size > MAX_SNAPSHOT_BYTES:
            raise ValueError("Snapshot exceeds the 64 MiB verification limit.")
        contents = stream.read(MAX_SNAPSHOT_BYTES + 1)
        after = os.fstat(stream.fileno())
        current = path.lstat()
        if (len(contents) != before.st_size or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns or before.st_ctime_ns != after.st_ctime_ns
                or (current.st_dev, current.st_ino, current.st_mtime_ns, current.st_ctime_ns)
                != (before.st_dev, before.st_ino, before.st_mtime_ns, before.st_ctime_ns)):
            raise OSError("The source changed during verification.")
        return contents


def read_legacy(path):
    def require_no_sidecars():
        if any(os.path.lexists(path.with_name(path.name + suffix)) for suffix in SQLITE_SIDECARS):
            raise ValueError("SQLite sidecars are present. Preserve the file set and prepare a standalone copy.")

    require_no_sidecars()
    image = read_snapshot(path)
    require_no_sidecars()
    return image


def verified_db(image):
    db = memory_database(image)
    try:
        db.execute("PRAGMA query_only = ON")
        verify_database(db)
        legacy_counts(db)
        return db
    except BaseException:
        db.close()
        raise


def open_verified_snapshot(path, passphrase, *, archive=False):
    image, _, _ = unseal(read_snapshot(path), passphrase, magic=ARCHIVE_MAGIC if archive else MAGIC)
    return image, verified_db(image)


def require_new_destination(path, suffix, data_directory):
    if path.suffix.lower() != suffix:
        raise ValueError(f"Choose a new destination with the {suffix} extension.")
    parent = path.parent.resolve(strict=True)
    info = parent.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError("The destination directory must be owned by you and have mode 0700.")
    data_directory = data_directory.resolve()
    if data_directory.exists() and any(
        ancestor.samefile(data_directory) for ancestor in (parent, *parent.parents)
    ):
        raise ValueError("Choose a destination outside the active LocalMind data folder.")
    if os.path.lexists(path):
        raise FileExistsError("The destination already exists.")


def archive_legacy(source, destination, passphrase, data_directory):
    require_new_destination(destination, ".lma", data_directory)
    validate_passphrase(passphrase)
    image = read_legacy(source)
    with closing(verified_db(image)) as db:
        counts = legacy_counts(db)
    salt = secrets.token_bytes(16)
    blob = seal(image, derive(passphrase, salt), salt, magic=ARCHIVE_MAGIC)
    if len(blob) > MAX_SNAPSHOT_BYTES or unseal(blob, passphrase, magic=ARCHIVE_MAGIC)[0] != image:
        raise ValueError("The snapshot could not be archived and verified within the size limit.")
    if read_legacy(source) != image:
        raise OSError("The source changed before the archive could be published.")
    publish(destination, blob, create=True)
    return counts


def restore_legacy(source, destination, passphrase, data_directory):
    require_new_destination(destination, ".sqlite3", data_directory)
    image, db = open_verified_snapshot(source, passphrase, archive=True)
    with closing(db):
        counts = legacy_counts(db)
    publish(destination, image, create=True, prefix=".localmind-export-")
    return counts


def comparison_counts(current, legacy):
    """Count same-identity rows and exact field matches without displaying any values."""
    differences = {}
    for table in LEGACY_TABLES:
        identity = "key" if table == "settings" else "id"
        old = 0
        missing = 0
        changed = 0
        for row in legacy.execute(f"SELECT * FROM {table}"):
            old += 1
            match = current.execute(
                f"SELECT * FROM {table} WHERE {identity} = ?", (row[identity],),
            ).fetchone()
            missing += match is None
            changed += match is not None and dict(match) != dict(row)
        differences[table] = (old, missing, changed)
    return differences
