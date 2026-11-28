"""Opt-in live check against a running Ollama service and an installed model."""

import argparse
import asyncio

from localmind.core.config import Config, PREFERRED_MODEL
from localmind.services.chat_service import build_context
from localmind.services.ollama_client import OllamaClient, OllamaError


async def check(requested_model):
    config = Config()
    client = OllamaClient(config.endpoint)
    models = await client.models()
    print("Installed local chat models:", ", ".join(models) or "none", flush=True)
    if not models:
        raise OllamaError(f"Install a model explicitly with ollama pull {PREFERRED_MODEL}.")
    model = requested_model or (PREFERRED_MODEL if PREFERRED_MODEL in models else models[0])
    if model not in models:
        raise OllamaError("Choose a model shown in the installed local chat models list.")
    print(f"Streaming from {model}…", flush=True)
    messages = build_context(
        config, [{"role": "user", "content": "Say hello in one short sentence."}], [],
    )
    await client.chat(model, messages, config.temperature, lambda part: print(part, end="", flush=True))
    print("\nStream completed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Use a specific installed local chat model")
    try:
        asyncio.run(check(parser.parse_args().model))
    except OllamaError as error:
        parser.exit(1, f"{error}\n")
