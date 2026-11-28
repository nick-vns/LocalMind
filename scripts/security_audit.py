"""LocalMind privacy diagnostics. Only /api/status is queried, on literal loopback."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from localmind.core.config import OLLAMA_ENDPOINT
from localmind.core.paths import data_directory
from localmind.storage.recovery import active_vault
from localmind.storage.secure import LEGACY_NAME, MAGIC, SQLITE_HEADER

SECRET_PATTERN = (
    r"-----BEGIN (OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----"
    r"|AKIA[A-Z0-9]{16}|sk-[a-zA-Z0-9_-]{24,}|gh[pousr]_[a-zA-Z0-9]{24,}"
    r"|(api[_-]?key|access[_-]?token|client[_-]?secret)[[:space:]]*[:=][[:space:]]*[\"'][a-zA-Z0-9_./+-]{20,}"
)
PRIVATE_NAME = re.compile(
    r"(?:\.sqlite(?:3)?(?:[-.].*)?|\.db(?:[-.].*)?|\.vault(?:[-.].*)?|\.lma|\.pem|\.key|\.p12|\.pfx)$",
    re.IGNORECASE,
)
LISTENER = re.compile(r"\b(?:listen|start_server|serve_forever|HTTPServer|QTcpServer|QWebSocketServer)\s*\(")
URL = re.compile(r"https?://[^\s\"'<>]+")
KNOWN_URLS = {OLLAMA_ENDPOINT, "http://localhost:11434", "https://ollama.com/download/mac."}


def command(*args):
    try:
        return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None


def tracked_findings():
    tracked = command("git", "ls-files", "-z")
    if tracked is None or tracked.returncode:
        return None
    names = [name for name in tracked.stdout.split("\0") if name]
    results = [name for name in names if PRIVATE_NAME.search(name)
               or Path(name).name in {".env", "id_ed25519", "id_rsa"}
               or Path(name).name.startswith(".env.") and Path(name).name != ".env.example"
               or { "legacy-backups", "vault-archives" }.intersection(Path(name).parts)]
    matches = command("git", "grep", "--cached", "-ilzE", "-e", SECRET_PATTERN, "--")
    if matches is None or matches.returncode not in (0, 1):
        return None
    results.extend(name for name in matches.stdout.split("\0") if name)
    return sorted(set(results))


def cloud_status():
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=2)
    try:
        connection.request("GET", "/api/status")
        response = connection.getresponse()
        if response.status == 200:
            cloud = json.loads(response.read(65536)).get("cloud")
            if isinstance(cloud, dict) and isinstance(cloud.get("disabled"), bool):
                return cloud["disabled"]
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        pass
    finally:
        connection.close()
    return None


def inspect_permissions(directory):
    if directory.is_symlink():
        print("LocalMind data directory is a symbolic link (review).")
        return False
    if not directory.exists():
        print("LocalMind data directory does not exist yet.")
        return True
    okay = True
    for path in (directory, *directory.rglob("*")):
        info = path.lstat()
        expected = 0o700 if stat.S_ISDIR(info.st_mode) else 0o600
        mode = stat.S_IMODE(info.st_mode)
        valid = (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode))
        valid = valid and info.st_uid == os.getuid() and mode == expected
        print(f"{path} — {mode:04o} ({'OK' if valid else 'review'})")
        okay &= valid
    return okay


def inspect_database(directory, name, expected):
    path = directory / name
    if not os.path.lexists(path):
        print(f"{path} — absent")
        return False
    if path.is_symlink() or not path.is_file():
        print(f"{path} — unexpected file type")
        return False
    with path.open("rb") as stream:
        recognized = stream.read(len(expected)) == expected
    label = ("encrypted vault format (authentication requires unlock)"
             if expected == MAGIC else "plaintext SQLite")
    print(f"{path} — {label if recognized else 'unrecognized format'}")
    return recognized


def legacy_artifacts(directory):
    """Treat residual originals, sidecars, and backup files as requiring review."""
    backups = directory / "legacy-backups"
    return (
        any(os.path.lexists(directory / (LEGACY_NAME + suffix)) for suffix in ("", "-wal", "-shm", "-journal"))
        or backups.is_symlink()
        or (backups.exists() and (not backups.is_dir() or any(backups.iterdir())))
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-tests", action="store_true", help="Omit the test subprocess")
    parser.add_argument("--pid", type=int, help="Inspect sockets for a source-launched LocalMind PID")
    options = parser.parse_args()
    directory = data_directory()
    print(f"Allowed Ollama endpoint — {OLLAMA_ENDPOINT}")
    result = command("lsof", "-nP", "-a", "-iTCP:11434", "-sTCP:LISTEN", "-Fn")
    listeners = [] if result is None else [line[1:] for line in result.stdout.splitlines()
                                           if line.startswith("n")]
    print(f"Ollama port listeners — {', '.join(listeners) or 'none visible or inspection unavailable'}")
    bound = bool(listeners) and set(listeners) == {"127.0.0.1:11434"}
    config_path = Path.home() / ".ollama" / "server.json"
    try:
        configured = json.loads(config_path.read_text()).get("disable_ollama_cloud") is True
        print(f"Ollama server.json disables cloud — {configured}")
    except (OSError, ValueError, AttributeError):
        print("Ollama server.json cloud setting — absent or unreadable")
    shell_disabled = os.getenv("OLLAMA_NO_CLOUD") in ("1", "true")
    launch_cloud = command("launchctl", "getenv", "OLLAMA_NO_CLOUD")
    launch_host = command("launchctl", "getenv", "OLLAMA_HOST")
    gui_disabled = bool(launch_cloud and launch_cloud.stdout.strip() in ("1", "true"))
    gui_bound = bool(launch_host and launch_host.stdout.strip() == "127.0.0.1:11434")
    print(f"Cloud disabled in audit shell / GUI launch environment — {shell_disabled} / {gui_disabled}")
    print(f"Exact host configured in GUI launch environment — {gui_bound}")
    disabled = cloud_status()
    print(f"Cloud disabled on running server — {disabled if disabled is not None else 'unverified'}")

    findings = []
    for path in sorted((ROOT / "localmind").rglob("*.py")):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if LISTENER.search(line) or any(url not in KNOWN_URLS for url in URL.findall(line)):
                findings.append(f"{path.relative_to(ROOT)}:{number}")
    print(f"Source listener or unapproved URL candidates — {', '.join(findings) or 'none found'}")
    process_lookup = command("pgrep", "-x", "LocalMind") if options.pid is None else None
    pids = ([str(options.pid)] if options.pid else
            [pid for pid in (process_lookup.stdout.split() if process_lookup else []) if pid.isdecimal()])
    local_listeners = []
    verified_processes = 0
    for pid in pids:
        sockets = command("lsof", "-nP", "-a", "-p", pid, "-iTCP", "-sTCP:LISTEN", "-Fn")
        if sockets is not None and not sockets.stderr and sockets.returncode in (0, 1):
            verified_processes += 1
            local_listeners.extend(line[1:] for line in sockets.stdout.splitlines() if line.startswith("n"))
    print(f"LocalMind TCP listeners — {', '.join(local_listeners) or ('none visible' if verified_processes else 'unverified')}")
    print("Source scanning is heuristic. Observe runtime connections separately.")
    permissions = inspect_permissions(directory)
    encrypted = inspect_database(directory, active_vault(directory).name, MAGIC)
    inspect_database(directory, LEGACY_NAME, SQLITE_HEADER)
    plaintext = legacy_artifacts(directory)
    if plaintext:
        print("Legacy plaintext data or backups require separate protection.")
    tracked = tracked_findings()
    print(f"Git index — {'unavailable' if tracked is None else ', '.join(tracked) or 'no heuristic matches'}")
    print("Git index scan reports matching paths only and does not cover Git history.")

    tests_ok = options.skip_tests
    if not options.skip_tests:
        print("Running the full test suite with temporary data…", flush=True)
        tests_ok = subprocess.call([sys.executable, "-m", "pytest", "-q"], cwd=ROOT) == 0
        print(f"Test result — {'passed' if tests_ok else 'failed or unavailable'}")
    return 0 if all((bound, disabled is True, not findings, not local_listeners, permissions,
                     encrypted, not plaintext, tracked == [], tests_ok)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
