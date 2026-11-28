"""Opt-in live check against a running Ollama service and an installed model."""

import argparse
import asyncio

from localmind.core.config import Config
from localmind.services.chat_service import build_context
from localmind.services.ollama_client import OllamaClient, OllamaError


async def check(requested_model):
    config = Config()
    client = OllamaClient(config.endpoint)
    models = await client.models()
    print("Installed local chat models:", ", ".join(models) or "none", flush=True)
    if not models:
        raise OllamaError(f"Install a model explicitly with ollama pull {config.preferred_model}.")
    model = requested_model or config.preferred_model
    if model not in models:
        raise OllamaError("Pass --model with a tag shown in the installed local model list.")
    print(f"Streaming from {model} with {config.request_tokens} context tokens…", flush=True)
    messages = build_context(
        config, [{"role": "user", "content": "Say hello in one short sentence."}], [],
    )
    await client.chat(
        model, messages, config.temperature, lambda part: print(part, end="", flush=True),
        num_ctx=config.request_tokens, keep_alive=config.request_keep_alive,
    )
    print("\nStream completed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Use a specific installed local chat model")
    try:
        asyncio.run(check(parser.parse_args().model))
    except OllamaError as error:
        parser.exit(1, f"{error}\n")
