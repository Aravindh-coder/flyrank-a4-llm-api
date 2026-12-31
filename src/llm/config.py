"""Settings read from the environment (.env). Read on every call, so changing
LLM_STUB or LLM_ENABLED takes effect without editing code."""
import os

from dotenv import load_dotenv

load_dotenv()


def flag(name: str, default: str) -> str:
    return os.getenv(name, default).strip().lower()


def stub_mode() -> bool:
    return flag("LLM_STUB", "0") in ("1", "true", "yes")


def llm_enabled() -> bool:
    return flag("LLM_ENABLED", "true") not in ("0", "false", "no", "off")


def base_url() -> str:
    return os.getenv("LLM_BASE_URL", "http://localhost:11434/v1/")


def api_key() -> str:
    return os.getenv("LLM_API_KEY", "ollama")


def model() -> str:
    return os.getenv("LLM_MODEL", "llama3.2:3b")


def timeout_seconds() -> float:
    return min(float(os.getenv("LLM_TIMEOUT", "30")), 60.0)  # never more than 60 s
