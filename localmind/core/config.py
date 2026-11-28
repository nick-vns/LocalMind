from dataclasses import asdict, dataclass

PREFERRED_MODEL = "qwen3.5:4b"
CONTEXT_TOKENS = 8192


OLLAMA_ENDPOINT = "http://127.0.0.1:11434"


def loopback_endpoint(value: str) -> str:
    if value.strip().rstrip("/") not in {OLLAMA_ENDPOINT, "http://localhost:11434"}:
        raise ValueError(f"LocalMind requires Ollama at {OLLAMA_ENDPOINT}.")
    return OLLAMA_ENDPOINT


@dataclass(frozen=True)
class Config:
    model: str = ""
    system_prompt: str = "You are my private personal assistant. Give accurate, practical answers."
    temperature: float = 0.7
    theme: str = "dark"
    context_messages: int = 24
    context_chars: int = 6000
    endpoint: str = OLLAMA_ENDPOINT
    lock_minutes: int = 10
    memory_enabled: bool = True

    def __post_init__(self):
        if not 0 <= self.temperature <= 2 or self.theme not in {"light", "dark"}:
            raise ValueError("Choose a supported theme and temperature between 0 and 2.")
        if not 1 <= self.context_messages <= 100 or not 500 <= self.context_chars <= 24000:
            raise ValueError("Choose 1–100 messages and 500–24,000 context characters.")
        if not 1 <= self.lock_minutes <= 120:
            raise ValueError("Choose an inactivity lock time from 1 to 120 minutes.")
        object.__setattr__(self, "endpoint", loopback_endpoint(self.endpoint))

    @classmethod
    def from_settings(cls, values):
        result = asdict(cls())
        for key, default in result.items():
            if key in values:
                value = values[key]
                if isinstance(default, bool):
                    if str(value).lower() not in {"true", "false"}:
                        raise ValueError("Choose a valid memory setting.")
                    value = str(value).lower() == "true"
                result[key] = type(default)(value)
        return cls(**result)
