"""User-initiated plaintext conversation exports."""
from pathlib import Path

from localmind.storage.secure import publish

HEADER = "LocalMind conversation export"


def export_conversation(destination: Path, title, messages, private_directory: Path):
    destination = destination.absolute()
    if destination.suffix.lower() != ".txt":
        raise ValueError("Choose a filename ending in .txt.")
    if destination.parent.resolve().is_relative_to(private_directory.resolve()):
        raise ValueError("Choose a destination outside the LocalMind data folder.")

    lines = [HEADER, title]
    for message in messages:
        author = "You" if message["role"] == "user" else "Assistant"
        lines.append(f"{author}\n{message['content']}")
    payload = ("\n\n".join(lines) + "\n").encode("utf-8")
    publish(destination, payload, create=True, prefix=".localmind-export-")
