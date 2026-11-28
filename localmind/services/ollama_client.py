import asyncio
import json
import logging
import re

import httpx

from localmind.core.config import CONTEXT_TOKENS, loopback_endpoint


class OllamaError(Exception):
    pass


class OllamaUnavailable(OllamaError):
    pass


def decode_object(payload):
    try:
        result = json.loads(payload)
        if isinstance(result, dict):
            return result
    except (ValueError, UnicodeError):
        pass
    raise OllamaError("Ollama returned an invalid response. Try restarting Ollama.")


def checked(response):
    if response.is_success:
        return
    status = response.status_code
    logging.warning("Ollama %s returned HTTP %d", response.request.url.path, status)
    if status == 404:
        raise OllamaError("The selected model is unavailable. Refresh the list and choose an installed model.")
    if status in (401, 403):
        raise OllamaError("Ollama refused the request. Select a local model and check Ollama settings.")
    raise OllamaError(
        f"Ollama returned HTTP {status}. Check that the model supports chat and fits in memory."
    )


def local_candidate(model):
    if not isinstance(model, str) or not re.fullmatch(
        r"(?:[a-zA-Z0-9_-]+/)?[a-zA-Z0-9_.-]+(?::[a-zA-Z0-9_.-]+)?", model
    ):
        return False
    return re.search(r"(?:^|[/:._-])cloud(?:$|[/:._-])", model.lower()) is None


def local_completion(info):
    return (
        not info.get("remote_host")
        and not info.get("remote_model")
        and isinstance(info.get("capabilities"), list)
        and "completion" in info["capabilities"]
    )


class OllamaClient:
    def __init__(self, endpoint, transport=None):
        self.endpoint = loopback_endpoint(endpoint)
        self.transport = transport

    def client(self, timeout):
        return httpx.AsyncClient(
            base_url=self.endpoint, timeout=timeout, transport=self.transport,
            trust_env=False, follow_redirects=False,
        )

    async def require_cloud_disabled(self, client):
        response = await client.get("/api/status", timeout=3.0)
        if response.is_success:
            cloud = decode_object(response.content).get("cloud")
            if isinstance(cloud, dict) and cloud.get("disabled") is True:
                return
        raise OllamaError(
            "Could not verify that Ollama cloud features are disabled. "
            "Set OLLAMA_NO_CLOUD=1, restart Ollama, and use a version with /api/status."
        )

    async def model_info(self, client, model):
        response = await client.post("/api/show", json={"model": model}, timeout=3.0)
        checked(response)
        return decode_object(response.content)

    async def models(self):
        try:
            async with self.client(3.0) as client:
                await self.require_cloud_disabled(client)
                response = await client.get("/api/tags")
                checked(response)
                tags = decode_object(response.content).get("models")
                if not isinstance(tags, list):
                    raise OllamaError("Ollama returned an invalid model list.")
                names = {item.get("name") for item in tags if isinstance(item, dict)
                         and local_candidate(item.get("name")) and not item.get("remote_host") and not item.get("remote_model")}
                semaphore = asyncio.Semaphore(4)

                async def eligible(name):
                    async with semaphore:
                        try:
                            return local_completion(await self.model_info(client, name))
                        except OllamaError:
                            return False

                ordered = sorted(names)
                async with asyncio.timeout(10):
                    available = await asyncio.gather(*(eligible(name) for name in ordered))
                return [name for name, usable in zip(ordered, available) if usable]
        except (TimeoutError, httpx.RequestError) as error:
            logging.warning("Ollama model discovery failed (%s)", type(error).__name__)
            raise OllamaUnavailable("Could not check Ollama. Open Ollama and refresh the model list.") from error

    async def chat(self, model, messages, temperature, on_text):
        if not local_candidate(model):
            raise OllamaError("Choose an installed local chat model.")
        try:
            async with self.client(httpx.Timeout(120, connect=3)) as client:
                await self.require_cloud_disabled(client)
                info = await self.model_info(client, model)
                if not local_completion(info):
                    raise OllamaError("Choose an installed model that supports local chat.")
                body = {
                    "model": model, "messages": messages, "stream": True,
                    "options": {"temperature": temperature, "num_ctx": CONTEXT_TOKENS},
                }
                thinking = info.get("thinking")
                if isinstance(thinking, dict) and isinstance(thinking.get("values"), list):
                    if any(value is False for value in thinking["values"]):
                        body["think"] = False
                await self.require_cloud_disabled(client)
                received_text = False
                async with client.stream("POST", "/api/chat", json=body) as response:
                    checked(response)
                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        item = decode_object(line)
                        if item.get("error") or item.get("remote_model") or item.get("remote_host"):
                            raise OllamaError("Ollama reported a generation failure. Check the model and Ollama logs.")
                        message = item.get("message", {})
                        if not isinstance(message, dict) or not isinstance(message.get("content", ""), str):
                            raise OllamaError("Ollama returned an invalid chat message.")
                        content = message.get("content", "")
                        if content:
                            received_text = received_text or bool(content.strip())
                            on_text(content)
                        if item.get("done") is True:
                            if received_text:
                                return
                            raise OllamaError("The model finished without a text reply. Try again or choose another model.")
                raise OllamaError("Ollama disconnected before completing the reply.")
        except httpx.TimeoutException as error:
            raise OllamaError("Ollama timed out. Try a smaller model or restart Ollama.") from error
        except httpx.ConnectError as error:
            raise OllamaUnavailable("Ollama is not reachable. Open Ollama and try again.") from error
        except httpx.RequestError as error:
            raise OllamaError("The connection to Ollama was interrupted. Try again.") from error
