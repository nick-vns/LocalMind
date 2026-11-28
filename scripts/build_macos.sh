#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
    echo "Run this build on macOS using a native Apple Silicon terminal." >&2
    exit 1
fi
python="${LOCALMIND_PYTHON:-.venv/bin/python}"
if ! command -v "$python" >/dev/null; then
    echo "Create the virtual environment first with: python3 -m venv .venv" >&2
    exit 1
fi
if [[ "$("$python" -c 'import platform; print(platform.machine())')" != arm64 ]]; then
    echo "Create .venv with native arm64 Python 3.12–3.13 before building." >&2
    exit 1
fi
if ! "$python" -c 'import PyInstaller, PySide6' 2>/dev/null; then
    echo "Install the build dependencies with: $python -m pip install -r requirements-dev.txt" >&2
    exit 1
fi
"$python" -m PyInstaller --noconfirm --clean LocalMind.spec
test -x dist/LocalMind.app/Contents/MacOS/LocalMind
echo "Built dist/LocalMind.app"
