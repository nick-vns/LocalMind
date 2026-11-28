"""Verify or archive LocalMind snapshots locally. Prompts for passphrases without echo."""
import argparse
from contextlib import closing
from getpass import GetPassWarning, getpass
from pathlib import Path
import sqlite3
import sys
import warnings

from localmind.core.paths import data_directory
from localmind.storage.archive import (
    archive_legacy, comparison_counts, open_verified_snapshot, read_legacy, restore_legacy,
    verified_db,
)
from localmind.storage.recovery import active_vault
from localmind.storage.secure import UnlockError, legacy_counts


def passphrase(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return getpass(prompt)


def show_counts(counts):
    for table, count in counts.items():
        print(f"{table}: {count}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify-vault", help="Authenticate and verify the active vault without writing it")
    verify.add_argument("--compare", type=Path, action="append", default=[], help="Compare with a standalone legacy snapshot")
    archive = commands.add_parser("archive", help="Create a new encrypted archive, preserving the original")
    archive.add_argument("source", type=Path)
    archive.add_argument("destination", type=Path)
    check = commands.add_parser("verify-archive", help="Reopen and verify an encrypted archive")
    check.add_argument("source", type=Path)
    check.add_argument("--against", type=Path, help="Compare the authenticated payload byte-for-byte with the original")
    restore = commands.add_parser("restore", help="Create a new plaintext copy in a private directory")
    restore.add_argument("source", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args(argv)
    if not sys.stdin.isatty():
        parser.exit(1, "Use an interactive Terminal for the hidden passphrase prompt.\n")
    directory = data_directory()
    try:
        if args.command == "archive":
            key = passphrase("New archive passphrase: ")
            if key != passphrase("Confirm archive passphrase: "):
                parser.exit(1, "The archive passphrases do not match.\n")
            show_counts(archive_legacy(args.source, args.destination, key, directory))
            print("Encrypted archive created. Original preserved.")
        elif args.command == "restore":
            show_counts(restore_legacy(args.source, args.destination, passphrase("Archive passphrase: "), directory))
            print("Plaintext copy created with mode 0600.")
        elif args.command == "verify-vault":
            _, db = open_verified_snapshot(active_vault(directory), passphrase("Current vault passphrase: "))
            with closing(db):
                print("Vault authenticated. SQLite integrity and foreign-key checks passed.")
                show_counts(legacy_counts(db))
                for index, source in enumerate(args.compare, 1):
                    with closing(verified_db(read_legacy(source))) as legacy:
                        print(f"Legacy comparison {index} (same primary keys)")
                        for table, (total, missing, changed) in comparison_counts(db, legacy).items():
                            print(f"{table}: {total} legacy rows, {missing} missing, {changed} changed")
        else:
            image, db = open_verified_snapshot(args.source, passphrase("Archive passphrase: "), archive=True)
            with closing(db):
                if args.against is not None and read_legacy(args.against) != image:
                    parser.exit(1, "The authenticated payload differs from the specified source.\n")
                show_counts(legacy_counts(db))
            print("Archive authenticated. SQLite integrity and foreign-key checks passed.")
            if args.against is not None:
                print("The authenticated payload matches the original byte-for-byte.")
    except (GetPassWarning, EOFError, KeyboardInterrupt):
        parser.exit(1, "\nHidden passphrase input was unavailable or cancelled.\n")
    except UnlockError:
        parser.exit(1, "Authentication failed or the encrypted file is unsupported.\n")
    except FileExistsError:
        parser.exit(1, "Destination already exists. Choose a new filename.\n")
    except (OSError, sqlite3.Error, ValueError):
        parser.exit(1, "Operation failed. Check file ownership, directory mode 0700, format, size limit, and SQLite sidecars.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
