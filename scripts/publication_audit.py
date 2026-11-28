"""Scan a release locally and report category counts without revealing content."""
import argparse
from collections import Counter
import os
from pathlib import Path, PurePosixPath
import re
import subprocess

FORBIDDEN = re.compile(
    r"(?:^\.env(?:\.|$)|^\._|^\.localmind-(?:encrypted|verify|export)-|"
    r"\.(?:db|sqlite3?|vault|lma)(?:[-.]|$)|\.log(?:\.|$)|"
    r"\.(?:bak|backup|dmp|crash|ips|tmp|pem|key|p12|pfx|py[cod]|gguf)$|"
    r"\.localmind-export\.txt$)", re.IGNORECASE,
)
DIRECTORIES = {
    ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache",
    "legacy-backups", "vault-archives", "build", "dist", ".ollama", "logs",
}
FILENAMES = {".ds_store", "localmind.lock", "id_ed25519", "id_rsa"}
SIGNATURES = (
    b"SQLite format 3\0", b"LocalMindVault\x01", b"LocalMindArchive\x01", b"GGUF",
    b"LocalMind conversation export\n",
)
SECRET = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
    rb"|(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    rb"|(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-)[a-zA-Z0-9_-]{24,}"
    rb"|(?:api[_-]?key|access[_-]?token|client[_-]?secret|password)"
    rb"\s*[:=]\s*[\"'][a-zA-Z0-9_./+-]{20,}[\"']",
    re.IGNORECASE,
)
PERSONAL_INVENTORY = re.compile(rb"legacy SQLite database contained [a-z0-9]+ conversation", re.I)


def git(*args, input=None):
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    return subprocess.run(
        ["git", *args], input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        check=True, env=env,
    ).stdout


def forbidden(path):
    parts = PurePosixPath(os.fsdecode(path).lower()).parts
    return any(part in DIRECTORIES or part in FILENAMES or FORBIDDEN.search(part)
               for part in parts)


def inspect(payload, findings):
    if payload.startswith(SIGNATURES):
        findings["private file signature"] += 1
    if SECRET.search(payload):
        findings["possible credential"] += 1
    if PERSONAL_INVENTORY.search(payload):
        findings["personal data inventory"] += 1


def scan(entries, cache):
    findings = Counter()
    for path, oid, mode in entries:
        if forbidden(path):
            findings["forbidden path"] += 1
        if mode in (b"120000", b"160000"):
            findings["symbolic link or submodule"] += 1
            continue
        if oid not in cache:
            matches = Counter()
            inspect(git("cat-file", "blob", oid.decode("ascii")), matches)
            cache[oid] = matches
        findings.update(cache[oid])
    return findings


def index_entries():
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if record:
            metadata, path = record.split(b"\t", 1)
            mode, oid, stage = metadata.split()
            if stage != b"0":
                raise ValueError("Unmerged index")
            yield path, oid, mode


def history_entries(commits):
    seen = set()
    for commit in commits:
        for record in git("ls-tree", "-r", "-z", commit.decode("ascii")).split(b"\0"):
            if record:
                metadata, path = record.split(b"\t", 1)
                mode, _, oid = metadata.split()
                entry = path, oid, mode
                if entry not in seen:
                    seen.add(entry)
                    yield entry


def working_tree():
    findings = Counter()
    for name in set(git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split(b"\0")) - {b""}:
        path = Path(os.fsdecode(name))
        if path.is_symlink():
            findings["symbolic link or submodule"] += 1
        elif path.is_file():
            if forbidden(name):
                findings["forbidden path"] += 1
            inspect(path.read_bytes(), findings)
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history-only", action="store_true")
    args = parser.parse_args()
    try:
        os.chdir(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\n")))
        if git("rev-parse", "--is-shallow-repository").strip() == b"true":
            raise ValueError("Incomplete history")
        cache = {}
        commits = git("rev-list", "--all").split()
        head = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"], capture_output=True,
        )
        if head.returncode == 0:
            commits = list(dict.fromkeys([*commits, *git("rev-list", "HEAD").split()]))
        history = scan(history_entries(commits), cache)
        for commit in commits:
            inspect(git("cat-file", "commit", commit.decode("ascii")), history)
        reports = {"Reachable history": history}
        if not args.history_only:
            reports["Index"] = scan(index_entries(), cache)
            reports["Working tree (tracked and unignored)"] = working_tree()
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Publication audit incomplete. Check Git access and repository integrity.")
        return 2
    for label, findings in reports.items():
        summary = ", ".join(f"{name} ({count})" for name, count in sorted(findings.items()))
        print(f"{label} — {summary or 'no matches'}")
    return int(any(reports.values()))


if __name__ == "__main__":
    raise SystemExit(main())
