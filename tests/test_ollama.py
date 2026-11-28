import asyncio
import json

import httpx
import pytest

from localmind.services.ollama_client import (
    OllamaClient,
    OllamaError,
    OllamaUnavailable,
)

ENDPOINT = "http://localhost:11434"
LOCAL = {"capabilities": ["completion", "thinking"], "thinking": {"values": [False, True]}}
MESSAGES = [{"role": "user", "content": "Hello"}]


def client(handler):
    def cloud_disabled(request):
        if request.url.path == "/api/status":
            return httpx.Response(200, json={"cloud": {"disabled": True}})
        return handler(request)

    return OllamaClient(ENDPOINT, httpx.MockTransport(cloud_disabled))


def test_model_discovery_filters_remote_and_embedding_models():
    def handle(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": "alias"}, {"name": "test:latest"}, {"name": "embedding"},
                {"name": "example:cloud"},
            ]})
        name = json.loads(request.content)["model"]
        assert name != "example:cloud"
        return httpx.Response(200, json={
            "alias": {**LOCAL, "remote_host": "https://example.com"},
            "embedding": {"capabilities": ["embedding"]},
            "test:latest": LOCAL,
        }[name])

    assert asyncio.run(client(handle).models()) == ["test:latest"]


class Chunks(httpx.AsyncByteStream):
    def __init__(self, chunks, stall=False):
        self.chunks = chunks
        self.closed = False
        self.stall = stall

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk
        if self.stall:
            await asyncio.Event().wait()

    async def aclose(self):
        self.closed = True


def test_streaming_handles_split_json_and_ignores_thinking():
    stream = Chunks([
        b'{"message":{"thinking":"ignored"},"done":false}\n{"message":{"cont',
        b'ent":"Hi"},"done":false}\n',
        b'{"message":{"content":" there"},"done":true}\n',
    ])

    def handle(request):
        assert request.url.host == "127.0.0.1"
        if request.url.path == "/api/show":
            return httpx.Response(200, json=LOCAL)
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["messages"] == MESSAGES
        assert payload["stream"] is True
        assert payload["options"]["temperature"] == 0.25
        assert payload["options"]["num_ctx"] == 2048
        assert payload["keep_alive"] == 0
        assert payload["think"] is False
        return httpx.Response(200, stream=stream)

    output = []
    asyncio.run(client(handle).chat("test:latest", MESSAGES, 0.25, output.append, num_ctx=2048))
    assert output == ["Hi", " there"]
    assert stream.closed


def test_models_with_named_thinking_levels_use_the_default():
    def handle(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={**LOCAL, "thinking": {"values": ["low", "high"]}})
        assert "think" not in json.loads(request.content)
        return httpx.Response(200, content=b'{"message":{"content":"OK"},"done":true}\n')

    asyncio.run(client(handle).chat("test", MESSAGES, 0.7, lambda _: None))


def test_switching_models_unloads_previous_retained_model_before_sending_prompt():
    requests = []

    def handle(request):
        path = request.url.path
        payload = json.loads(request.content)
        if path == "/api/show":
            return httpx.Response(200, json=LOCAL)
        requests.append((path, payload["model"], payload["keep_alive"]))
        if path == "/api/generate":
            assert "messages" not in payload
            return httpx.Response(200, json={"done": True})
        return httpx.Response(200, content=b'{"message":{"content":"OK"},"done":true}\n')

    async def exercise():
        ollama = client(handle)
        await ollama.chat("first", MESSAGES, 0.7, lambda _: None, keep_alive=30)
        await ollama.chat("first", MESSAGES, 0.7, lambda _: None, keep_alive=30)
        await ollama.chat("next", MESSAGES, 0.7, lambda _: None)

    asyncio.run(exercise())
    assert requests == [
        ("/api/chat", "first", 30), ("/api/chat", "first", 30),
        ("/api/generate", "first", 0), ("/api/chat", "next", 0),
    ]


def test_cancel_closes_active_stream_before_another_chunk_arrives():
    stream = Chunks([b'{"message":{"content":"Partial"},"done":false}\n'], stall=True)
    paths = []

    def handle(request):
        paths.append(request.url.path)
        if request.url.path == "/api/show":
            return httpx.Response(200, json=LOCAL)
        if request.url.path == "/api/generate":
            assert json.loads(request.content) == {"model": "test", "stream": False, "keep_alive": 0}
            return httpx.Response(200, json={"done": True, "done_reason": "unload"})
        return httpx.Response(200, stream=stream)

    async def exercise():
        ollama = client(handle)
        token = asyncio.Event()
        task = asyncio.create_task(ollama.chat("test", MESSAGES, 0.7, lambda _: token.set()))
        await asyncio.wait_for(token.wait(), timeout=2)
        with pytest.raises(OllamaError, match="already active"):
            await ollama.chat("test", MESSAGES, 0.7, lambda _: None)
        with pytest.raises(OllamaError, match="already active"):
            await ollama.unload("test")
        assert paths == ["/api/show", "/api/chat"]
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=2)
        assert stream.closed
        await ollama.unload("test")
        assert paths == ["/api/show", "/api/chat", "/api/show", "/api/generate"]

    asyncio.run(exercise())
    assert stream.closed


def test_unavailable():
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    ollama = client(refuse)
    with pytest.raises(OllamaUnavailable, match="Open Ollama"):
        asyncio.run(ollama.models())
    with pytest.raises(OllamaUnavailable, match="Open Ollama"):
        asyncio.run(ollama.chat("test", MESSAGES, 0.7, lambda _: None))


@pytest.mark.parametrize(("status", "payload", "notice"), [
    (404, b'{"error":"model not found"}', "unavailable"),
    (500, b'{"error":"private raw diagnostic"}', "HTTP 500"),
    (500, b'{"error":"model requires more system memory than is available"}', "ran out of memory"),
    (200, b'{"error":"Metal failed to allocate buffer"}\n', "ran out of memory"),
    (200, b'{"error":"private raw diagnostic"}\n', "generation failure"),
    (200, b'{"message":{"content":"partial"},"done":false}\n', "before completing"),
    (200, b'not JSON\n', "invalid response"),
    (200, b'{"done":true}\n', "without a text reply"),
])
def test_friendly_generation_errors(status, payload, notice):
    def handle(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json=LOCAL)
        return httpx.Response(status, content=payload)

    with pytest.raises(OllamaError, match=notice):
        asyncio.run(client(handle).chat("test", MESSAGES, 0.7, lambda _: None))


def test_remote_alias_is_rejected_before_prompt_is_sent():
    def handle(request):
        assert request.url.path == "/api/show"
        assert "messages" not in json.loads(request.content)
        return httpx.Response(200, json={**LOCAL, "remote_model": "hosted"})

    with pytest.raises(OllamaError, match="supports local chat"):
        asyncio.run(client(handle).chat("alias", MESSAGES, 0.7, lambda _: None))


def test_redirect_is_rejected_before_prompt_is_sent():
    def handle(request):
        assert request.url.path == "/api/show"
        return httpx.Response(307, headers={"location": "https://example.com"})

    with pytest.raises(OllamaError, match="HTTP 307"):
        asyncio.run(client(handle).chat("alias", MESSAGES, 0.7, lambda _: None))


def test_timeout():
    def handle(request):
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(OllamaError, match="timed out"):
        asyncio.run(client(handle).chat("test", MESSAGES, 0.7, lambda _: None))


def test_cloud_policy_is_rechecked_after_model_lookup():
    paths = []

    def handle(request):
        path = request.url.path
        paths.append(path)
        assert b"messages" not in request.content
        if path == "/api/status":
            return httpx.Response(200, json={"cloud": {"disabled": len(paths) == 1}})
        assert path == "/api/show"
        return httpx.Response(200, json=LOCAL)

    ollama = OllamaClient(ENDPOINT, httpx.MockTransport(handle))
    with pytest.raises(OllamaError, match="verify"):
        asyncio.run(ollama.chat("test", MESSAGES, 0.7, lambda _: None))
    assert paths == ["/api/status", "/api/show", "/api/status"]
