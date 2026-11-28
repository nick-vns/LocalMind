import importlib.util
import sys


if __name__ == "__main__":
    if sys.version_info < (3, 12):
        sys.exit("LocalMind requires Python 3.12 or newer.")
    if any(importlib.util.find_spec(name) is None for name in ("PySide6", "httpx", "platformdirs", "cryptography")):
        sys.exit("LocalMind dependencies are missing. Run: python -m pip install -r requirements.txt")
    from localmind.app import main

    raise SystemExit(main())
