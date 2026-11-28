import sqlite3
from dataclasses import replace

import pytest

from localmind.core.config import Config
from localmind.storage.database import open_database
from localmind.storage.repositories import Repository


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "data" / "localmind.sqlite3"
    connection = open_database(path)
    yield path, connection, Repository(connection)
    connection.close()


def test_creates_schema_and_enables_foreign_keys(db):
    path, connection, _ = db
    assert path.is_file()
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
    assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_conversation_and_messages_survive_reopen(db):
    path, _, repo = db
    first = repo.create_conversation("model:4b")
    second = repo.create_conversation()
    repo.add_user(first, "Hello there", "model:4b")
    repo.save_reply(first, "Hi!", "model:4b")
    assert {row["id"]: row["title"] for row in repo.conversations()} == {
        first: "Hello there", second: "New chat",
    }
    repo.rename(first, "Greeting")
    reopened = open_database(path)
    try:
        saved = Repository(reopened)
        assert next(row for row in saved.conversations() if row["id"] == first)["title"] == "Greeting"
        assert [(row["role"], row["content"]) for row in saved.messages(first)] == [
            ("user", "Hello there"), ("assistant", "Hi!"),
        ]
        assert saved.messages(second) == []
    finally:
        reopened.close()


def test_conversation_delete_cascades(db):
    _, connection, repo = db
    first = repo.create_conversation()
    second = repo.create_conversation()
    repo.add_user(first, "Delete me", "test")
    repo.add_user(second, "Keep me", "test")
    repo.delete(first)
    assert repo.messages(first) == []
    assert len(repo.messages(second)) == 1
    assert [chat["id"] for chat in repo.conversations()] == [second]
    with pytest.raises(sqlite3.IntegrityError):
        repo.add_user(999, "Orphan", "test")
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_regeneration_replaces_only_the_assistant(db):
    _, _, repo = db
    chat = repo.create_conversation()
    repo.add_user(chat, "Question", "test")
    repo.save_reply(chat, "First", "test")
    first = repo.messages(chat)[-1]["id"]
    repo.save_reply(chat, "Second", "other", first)
    assert [(row["role"], row["content"]) for row in repo.messages(chat)] == [
        ("user", "Question"), ("assistant", "Second"),
    ]
    assert repo.conversations()[0]["model"] == "other"


def test_memory_crud_and_enabled_filter(db):
    _, _, repo = db
    memory = repo.save_memory("I am learning Japanese.", True)
    assert repo.memories(True)[0]["content"] == "I am learning Japanese."
    repo.save_memory("I study Japanese daily.", False, memory)
    assert repo.memories()[0]["content"] == "I study Japanese daily."
    assert repo.memories(True) == []
    repo.delete_memory(memory)
    assert repo.memories() == []


def test_settings_survive_reopen(db):
    path, _, repo = db
    assert repo.config() == Config()
    custom = replace(Config(), system_prompt="Be concise", model="test", theme="light",
                     temperature=0.2, context_messages=12, context_chars=5000,
                     endpoint="http://localhost:11434/")
    repo.save_config(custom)
    reopened = open_database(path)
    try:
        assert Repository(reopened).config() == custom
        assert custom.endpoint == "http://127.0.0.1:11434"
    finally:
        reopened.close()


@pytest.mark.parametrize("settings", [
    {"temperature": "NaN"}, {"theme": "blue"}, {"context_messages": "0"},
    {"endpoint": "https://example.com"}, {"endpoint": "http://localhost:bad"},
    {"endpoint": "http://localhost@external.example"}, {"endpoint": "http://127.0.0.1/api"},
])
def test_invalid_settings(settings):
    with pytest.raises(ValueError):
        Config.from_settings(settings)


def test_export_is_private_and_refuses_overwrite(tmp_path):
    from localmind.services.conversation_export import export_conversation

    private = tmp_path / "private"
    private.mkdir()
    destination = tmp_path / "sample.txt"
    messages = [{"role": "user", "content": "Synthetic example"}]
    export_conversation(destination, "Example", messages, private)
    assert destination.read_text().splitlines() == [
        "LocalMind conversation export", "", "Example", "", "You", "Synthetic example",
    ]
    assert destination.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        export_conversation(destination, "Do not overwrite", [], private)
    assert "Synthetic example" in destination.read_text()
    with pytest.raises(ValueError):
        export_conversation(private / "sample.txt", "Example", messages, private)
    assert not list(tmp_path.rglob(".localmind-export-*"))


def test_export_refuses_private_directory_alias(tmp_path):
    from localmind.services.conversation_export import export_conversation

    private = tmp_path / "Private"
    private.mkdir()
    alias = tmp_path / "private"
    if not alias.exists():
        pytest.skip("Case-sensitive filesystem")
    with pytest.raises(ValueError, match="outside"):
        export_conversation(alias / "example.txt", "Example", [], private)
    assert not list(private.iterdir())


def test_memory_switch_persists_and_defaults_to_enabled(db):
    from dataclasses import replace

    _, _, repo = db
    assert repo.config().memory_enabled
    repo.save_config(replace(repo.config(), memory_enabled=False))
    assert repo.config().memory_enabled is False
