import ctypes
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from functools import lru_cache

PREFERRED_MODEL = "qwen3.5:4b"
LOW_MEMORY_MODEL = "qwen3.5:0.8b"
CONTEXT_TOKENS = 8192
LOW_MEMORY_TOKENS = 2048
GIB = 1024 ** 3


OLLAMA_ENDPOINT = "http://127.0.0.1:11434"
ACCENTS = {
    "Ocean Blue": "#2169c4",
    "Forest Green": "#25815f",
    "Violet": "#8357d6",
    "Amber": "#bd791a",
    "Rose": "#cb5274",
}
BUTTON_STYLES = ("Rounded", "Square", "Pill")
DENSITIES = ("Comfortable", "Compact")
FONT_SIZES = ("Small", "Medium", "Large")


@lru_cache(maxsize=1)
def physical_memory():
    if sys.platform == "darwin":
        sysctl = ctypes.CDLL(None).sysctlbyname
        sysctl.argtypes = [ctypes.c_char_p, ctypes.c_void_p,
                           ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
        amount = ctypes.c_uint64()
        length = ctypes.c_size_t(ctypes.sizeof(amount))
        if sysctl(b"hw.memsize", ctypes.byref(amount), ctypes.byref(length), None, 0) == 0:
            return amount.value
        return None
    try:
        amount = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        return amount if amount > 0 else None
    except (AttributeError, OSError, ValueError):
        return None


def default_low_memory():
    amount = physical_memory()
    return amount is None or amount <= 8 * GIB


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
    low_memory: bool = field(default_factory=default_low_memory)
    context_tokens: int = CONTEXT_TOKENS
    keep_alive_seconds: int = 0
    reopen_last_chat: bool = True
    accent: str = "Ocean Blue"
    button_style: str = "Rounded"
    density: str = "Comfortable"
    font_size: str = "Medium"

    @property
    def preferred_model(self):
        return LOW_MEMORY_MODEL if self.low_memory else PREFERRED_MODEL

    @property
    def request_tokens(self):
        return LOW_MEMORY_TOKENS if self.low_memory else self.context_tokens

    @property
    def request_keep_alive(self):
        return 0 if self.low_memory else self.keep_alive_seconds

    @property
    def prompt_char_limit(self):
        return min(self.context_chars, self.request_tokens) if self.low_memory else self.context_chars

    def __post_init__(self):
        if not 0 <= self.temperature <= 2 or self.theme not in {"light", "dark", "system"}:
            raise ValueError("Choose a supported theme and temperature between 0 and 2.")
        if (self.accent not in ACCENTS and not re.fullmatch(r"#[0-9a-fA-F]{6}", self.accent)
            or self.button_style not in BUTTON_STYLES or self.density not in DENSITIES
            or self.font_size not in FONT_SIZES):
            raise ValueError("Choose valid appearance settings.")
        if not 1 <= self.context_messages <= 100 or not 500 <= self.context_chars <= 24000:
            raise ValueError("Choose 1–100 messages and 500–24,000 context characters.")
        if not 1 <= self.lock_minutes <= 120:
            raise ValueError("Choose an inactivity lock time from 1 to 120 minutes.")
        if not 512 <= self.context_tokens <= 131072 or not 0 <= self.keep_alive_seconds <= 3600:
            raise ValueError("Choose 512–131,072 context tokens and 0–3,600 keep-alive seconds.")
        object.__setattr__(self, "endpoint", loopback_endpoint(self.endpoint))

    @classmethod
    def from_settings(cls, values):
        result = asdict(cls())
        for key, default in result.items():
            if key in values:
                value = values[key]
                if isinstance(default, bool):
                    if str(value).lower() not in {"true", "false"}:
                        raise ValueError("Choose a valid on/off setting.")
                    value = str(value).lower() == "true"
                result[key] = type(default)(value)
        return cls(**result)
