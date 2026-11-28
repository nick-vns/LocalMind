from pathlib import Path

from platformdirs import user_data_path


def data_directory() -> Path:
    return user_data_path("LocalMind", appauthor=False)
