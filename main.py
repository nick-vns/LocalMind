import importlib.util
import sys


if __name__ == "__main__":
    if sys.argv[1:] in (["--version"], ["--ui-info"]):
        from localmind.runtime import ui_details

        details = ui_details()
        print(details["Version"] if sys.argv[1] == "--version" else
              "\n".join(f"{label}: {value}" for label, value in details.items()))
        raise SystemExit(0)
    if sys.version_info < (3, 12):
        sys.exit("LocalMind requires Python 3.12 or newer.")
    if any(importlib.util.find_spec(name) is None for name in ("PySide6", "httpx", "platformdirs", "cryptography")):
        sys.exit("LocalMind dependencies are missing. Run: python -m pip install -r requirements.txt")
    from localmind.app import main

    raise SystemExit(main())
