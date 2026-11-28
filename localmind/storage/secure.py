"""Authenticated snapshots of an in-memory SQLite database."""
from contextlib import closing, contextmanager
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import tempfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from .migrations import MIGRATIONS, migrate

VAULT_NAME = "localmind.vault"
LEGACY_NAME = "localmind.sqlite3"
MAGIC = b"LocalMindVault\x01"
SQLITE_HEADER = b"SQLite format 3\x00"
MIN_PASSPHRASE = 8
PASSPHRASE_GUIDANCE = f"Minimum {MIN_PASSPHRASE} characters. A longer, unique passphrase is strongly recommended."
LEGACY_TABLES = ("conversations", "messages", "memories", "settings")


class UnlockError(Exception):
    pass


def private_path(path, *, directory=False):
    if directory:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or info.st_uid != os.getuid():
        raise OSError("Unexpected storage file type or owner.")
    path.chmod(0o700 if directory else 0o600)


def derive(passphrase, salt):
    return Argon2id(salt=salt, length=32, iterations=3, lanes=4,
                    memory_cost=65536).derive(passphrase.encode("utf-8"))


def validate_passphrase(passphrase):
    if len(passphrase) < MIN_PASSPHRASE:
        raise ValueError(PASSPHRASE_GUIDANCE)


def seal(image, key, salt, *, magic=MAGIC):
    nonce = secrets.token_bytes(12)
    header = magic + salt + nonce
    return header + AESGCM(key).encrypt(nonce, image, header)


def unseal(blob, passphrase, *, magic=MAGIC):
    start = len(magic)
    end = start + 28
    if not blob.startswith(magic) or len(blob) < end + 16:
        raise UnlockError("The encrypted database format is invalid or unsupported.")
    salt = blob[start:start + 16]
    key = derive(passphrase, salt)
    try:
        image = AESGCM(key).decrypt(blob[start + 16:end], blob[end:], blob[:end])
    except InvalidTag:
        raise UnlockError("Incorrect passphrase or damaged encrypted database.") from None
    return image, key, salt


def sync_directory(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        # Publication already happened. Keep the live connection consistent with it.
        logging.warning("Could not synchronize the destination directory after saving")


def publish(path, blob, *, create=False, prefix=".localmind-encrypted-"):
    fd, name = tempfile.mkstemp(prefix=prefix, dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(blob)
            output.flush()
            os.fsync(output.fileno())
        if create:
            os.link(name, path)
        else:
            os.replace(name, path)
        sync_directory(path.parent)
    finally:
        try:
            Path(name).unlink(missing_ok=True)
        except OSError:
            logging.warning("Could not remove a LocalMind staging file")


def memory_database(image=None):
    db = sqlite3.connect(":memory:")
    try:
        if image is not None:
            if not image.startswith(SQLITE_HEADER) or image[18:20] != b"\x01\x01":
                raise sqlite3.DatabaseError("Unsupported SQLite snapshot.")
            db.deserialize(image)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA temp_store = MEMORY")
        db.execute("PRAGMA journal_mode = MEMORY")
        return db
    except BaseException:
        db.close()
        raise


def verify_database(db):
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise sqlite3.DatabaseError("Database integrity check failed.")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise sqlite3.DatabaseError("Database foreign key check failed.")


def legacy_counts(db):
    return {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in LEGACY_TABLES}


def verify_legacy_schema(db):
    """Legacy LocalMind used ordinary tables and indexes only."""
    if db.execute("SELECT 1 FROM sqlite_schema WHERE type IN ('trigger', 'view') LIMIT 1").fetchone():
        raise sqlite3.DatabaseError("Unsupported trigger or view in the legacy database.")
    if any(row[2] in ("virtual", "shadow") for row in db.execute("PRAGMA main.table_list")):
        raise sqlite3.DatabaseError("Unsupported virtual table in the legacy database.")


class Vault:
    """Repository connection facade. Every successful write publishes a snapshot."""

    def __init__(self, path, db, key, salt):
        self.path = path
        self._db = db
        self._key = key
        self._salt = salt

    def execute(self, sql, parameters=()):
        return self._db.execute(sql, parameters)

    def executemany(self, sql, parameters):
        return self._db.executemany(sql, parameters)

    def __enter__(self):
        before = self._db.serialize()
        self._db.execute("BEGIN IMMEDIATE")
        self._before = before
        return self

    def __exit__(self, kind, error, traceback):
        try:
            if kind is not None:
                self._db.rollback()
                return
            self._db.commit()
            publish(self.path, seal(self._db.serialize(), self._key, self._salt))
        except Exception:
            previous = memory_database(self._before)
            self._db.close()
            self._db = previous
            raise
        finally:
            self._before = None

    def change_passphrase(self, current, replacement):
        validate_passphrase(replacement)
        unseal(self.path.read_bytes(), current)
        salt = secrets.token_bytes(16)
        key = derive(replacement, salt)
        image = self._db.serialize()
        blob = seal(image, key, salt)
        if unseal(blob, replacement)[0] != image:
            raise sqlite3.DatabaseError("Passphrase change verification failed.")
        publish(self.path, blob)
        self._key, self._salt = key, salt

    def close(self):
        try:
            self._db.close()
        finally:
            self._key = None
            self._before = None


def unlock(path, passphrase):
    private_path(path)
    image, key, salt = unseal(path.read_bytes(), passphrase)
    db = memory_database(image)
    try:
        verify_database(db)
        version = db.execute("PRAGMA user_version").fetchone()[0]
        migrate(db)
        if version != len(MIGRATIONS):
            publish(path, seal(db.serialize(), key, salt))
        return Vault(path, db, key, salt)
    except BaseException:
        db.close()
        raise


@contextmanager
def legacy_snapshot(source):
    """Block SQLite writers and verify a consistent backup, including committed WAL rows."""
    if source.is_symlink():
        raise OSError("Unexpected legacy database path.")
    journal = source.with_name(source.name + "-journal")
    if os.path.lexists(journal):
        raise OSError("A legacy rollback journal requires recovery on a copy before migration.")
    original = source.stat()
    if not stat.S_ISREG(original.st_mode) or original.st_uid != os.getuid():
        raise OSError("Unexpected legacy database type or owner.")
    backups = source.parent / "legacy-backups"
    private_path(backups, directory=True)
    with closing(sqlite3.connect(source.as_uri() + "?mode=rw", uri=True, timeout=0)) as writer:
        # Avoid checkpointing the user's WAL into the original on the last close.
        writer.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        writer.execute("BEGIN IMMEDIATE")
        try:
            fd, name = tempfile.mkstemp(prefix=".pending-localmind-", suffix=".sqlite3", dir=backups)
            os.close(fd)
            backup = Path(name)
            try:
                with (
                    closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as reader,
                    closing(sqlite3.connect(backup)) as target,
                ):
                    reader.execute("PRAGMA trusted_schema = OFF")
                    verify_legacy_schema(reader)
                    reader.backup(target)
                    target.execute("PRAGMA journal_mode = DELETE")
                with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as verified:
                    verify_database(verified)
                    schema = verified.execute(
                        "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
                    ).fetchall()
                    counts = legacy_counts(verified)
                    # The backup itself remains the authoritative schema record.
                    image = verified.serialize()
                os.utime(backup, ns=(original.st_atime_ns, original.st_mtime_ns))
                with backup.open("rb") as stream:
                    os.fsync(stream.fileno())
                verified_path = backup.with_name(backup.name.removeprefix(".pending-"))
                os.link(backup, verified_path)
                backup.unlink()
                sync_directory(backups)
            except BaseException:
                backup.unlink(missing_ok=True)
                raise
            yield image, schema, counts
        finally:
            writer.rollback()


def initialize(path, passphrase, legacy=None):
    validate_passphrase(passphrase)
    private_path(path.parent, directory=True)
    if os.path.lexists(path):
        raise FileExistsError("An encrypted database already exists.")
    if legacy is None:
        with closing(memory_database()) as db:
            migrate(db)
            create_verified(path, passphrase, db.serialize())
        return

    with legacy_snapshot(legacy) as (image, schema, counts):
        with closing(memory_database(image)) as db:
            migrated_schema = db.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
            ).fetchall()
            if [tuple(row) for row in migrated_schema] != schema:
                raise sqlite3.DatabaseError("The migrated schema differs from the backup.")
            migrate(db)
            verify_database(db)
            if legacy_counts(db) != counts:
                raise sqlite3.DatabaseError("The migrated row counts differ from the backup.")
            create_verified(path, passphrase, db.serialize())


def create_verified(path, passphrase, image):
    salt = secrets.token_bytes(16)
    blob = seal(image, derive(passphrase, salt), salt)
    if unseal(blob, passphrase)[0] != image:
        raise sqlite3.DatabaseError("Encrypted snapshot differs from the verified database.")
    with tempfile.TemporaryDirectory(prefix=".localmind-verify-", dir=path.parent) as directory:
        staging = Path(directory) / VAULT_NAME
        publish(staging, blob, create=True)
        try:
            unlock(staging, secrets.token_hex(32)).close()
        except UnlockError:
            pass
        else:
            raise sqlite3.DatabaseError("The encrypted database accepted an unrelated passphrase.")
        with closing(unlock(staging, passphrase)) as reopened:
            if reopened._db.serialize() != image:
                raise sqlite3.DatabaseError("Encrypted database changed during verification.")
        with closing(sqlite3.connect(staging.as_uri() + "?mode=ro", uri=True)) as ordinary:
            try:
                ordinary.execute("SELECT count(*) FROM sqlite_schema").fetchone()
            except sqlite3.DatabaseError:
                pass
            else:
                raise sqlite3.DatabaseError("Plain SQLite could read the encrypted database.")
        os.link(staging, path)
        sync_directory(path.parent)
