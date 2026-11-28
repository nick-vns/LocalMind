from dataclasses import replace

import pytest

from localmind.core.config import Config
from localmind.services.chat_service import build_context


def message(role, content):
    return {"role": role, "content": content}


def test_instructions_memory_history_and_newest_message():
    history = [message("user", "old"), message("assistant", "reply"), message("user", "new")]
    context = build_context(replace(Config(), system_prompt="Be clear."), history,
                            [{"content": "I am learning Japanese."}])
    assert context == [
        message("system", "Be clear.\n\n<personal_memory>\n- I am learning Japanese.\n</personal_memory>"),
        *history,
    ]


def test_context_limits_drop_old_turns():
    history = [message("user", "a" * 499), message("assistant", "reply"), message("user", "new")]
    for config in (Config(context_chars=500), Config(context_messages=2), Config(context_messages=1)):
        context = build_context(config, history, [])
        assert context == [message("system", config.system_prompt), history[-1]]


def test_rejects_oversized_latest_instead_of_truncating():
    with pytest.raises(ValueError, match="exceed the context limit"):
        build_context(Config(context_chars=500), [message("user", "a" * 500)], [])


@pytest.mark.parametrize(("ram_gib", "expected"), [(4, True), (8, True), (16, False)])
def test_memory_defaults_and_saved_overrides(monkeypatch, ram_gib, expected):
    monkeypatch.setattr("localmind.core.config.physical_memory", lambda: ram_gib * 1024 ** 3)
    assert Config.from_settings({"theme": "light"}).low_memory is expected
    config = Config.from_settings({
        "low_memory": "false", "context_tokens": "4096", "keep_alive_seconds": "30",
    })
    assert (config.request_tokens, config.request_keep_alive, config.prompt_char_limit) == (4096, 30, 6000)
    low = replace(config, low_memory=True)
    assert (low.request_tokens, low.request_keep_alive, low.prompt_char_limit) == (2048, 0, 2048)
    history = [message("user", "a" * 2100), message("assistant", "Reply"), message("user", "New")]
    assert build_context(low, history, [])[-1:] == history[-1:]
    assert len(build_context(low, history, [])) == 2
