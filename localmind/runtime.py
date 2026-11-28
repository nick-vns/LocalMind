import sys
from pathlib import Path

from localmind import __version__
from localmind.core.paths import data_directory


def ui_details():
    ui_path = Path(__file__).resolve().parent / "ui"
    return {
        "Version": f"LocalMind v{__version__}",
        "Running from": "Packaged application" if getattr(sys, "frozen", False) else "Python source",
        "Executable": str(Path(sys.executable).absolute()),
        "Window module": str(ui_path / "main_window.py"),
        "Theme module": str(ui_path / "theme.py"),
        "Data directory": str(data_directory()),
    }
