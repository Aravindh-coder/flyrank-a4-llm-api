"""Talks to the model. Works with Ollama, OpenRouter or any OpenAI-compatible provider.

Production rules built in here:
- a real timeout (the SDK's default is 10 minutes, which is not a timeout at all)
- retries ONLY on timeouts, 429 and 5xx, with exponential backoff + jitter
- never retry 400 / 401 / 403: a bad key is still bad four seconds later
- one structured cost-log line per call
"""
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

import openai
from openai import OpenAI

from src.llm import config

LOGS_DIR = Path(__file__).resolve().parents[2] / "logs"
MAX_RETRIES = 3          # so up to 4 attempts: waits of ~1 s, 2 s, 4 s in between
BASE_DELAY_SECONDS = 1.0
MAX_RETRY_AFTER = 30.0   # never wait longer than this, whatever the provider says


class ModelTimeout(Exception):
    """The model did not answer within the timeout (after retries) -> 504."""


class ModelUnavailable(Exception):
    """Rate-limited, provider errors or unreachable (after retries) -> 503."""


class ModelRejected(Exception):
    """400/401/403 from the provider: our request or key is wrong -> 502, no retry."""


def make_client() -> OpenAI:
    # max_retries=0: the SDK would silently retry twice on its own. We switch that
    # off and use our own policy below, so one request never becomes six calls.
    return OpenAI(base_url=config.base_url(), api_key=config.api_key(),
                  timeout=config.timeout_seconds(), max_retries=0)


def log_call(**fields) -> None:
    LOGS_DIR.mkdir(exist_ok=True)
    fields = {"time": datetime.now(timezone.utc).isoformat(), **fields}
    with open(LOGS_DIR / "llm_calls.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(fields) + "\n")


def backoff_delay(attempt: int, retry_after: str | None = None) -> float:
    """1 s, 2 s, 4 s ... plus a little random 'jitter' so many clients don't retry
    at the same instant. If the provider sends Retry-After, obey it instead."""
    if retry_after is not None:
        try:
            return min(float(retry_after), MAX_RETRY_AFTER)
        except ValueError:
            pass
    return BASE_DELAY_SECONDS * (2 ** attempt) + random.uniform(0, BASE_DELAY_SECONDS / 2)


def ask_model(messages: list[dict], *, prompt_version: str, repair: bool = False) -> str:
    client = make_client()
    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        started = time.perf_counter()
        try:
            res = client.chat.completions.create(model=config.model(), messages=messages, temperature=0)
        except openai.APITimeoutError as exc:
            last_error, retry_after = ModelTimeout(
                f"The model did not answer within the {config.timeout_seconds():g}-second limit."), None
            status = "timeout"
        except (openai.RateLimitError, openai.InternalServerError) as exc:
            last_error = ModelUnavailable(f"The model provider is busy or failing (HTTP {exc.status_code}).")
            retry_after = exc.response.headers.get("retry-after") if exc.response is not None else None
            status = f"http_{exc.status_code}"
        except (openai.AuthenticationError, openai.PermissionDeniedError, openai.BadRequestError) as exc:
            log_call(prompt_version=prompt_version, model=config.model(), status=f"http_{exc.status_code}",
                     attempt=attempt + 1, repair=repair,
                     duration_ms=round((time.perf_counter() - started) * 1000))
            raise ModelRejected(f"The model provider rejected the request (HTTP {exc.status_code}). "
                                "Check LLM_API_KEY and LLM_MODEL.") from exc
        except openai.APIConnectionError as exc:
            log_call(prompt_version=prompt_version, model=config.model(), status="unreachable",
                     attempt=attempt + 1, repair=repair)
            raise ModelUnavailable(f"Could not reach the model at {config.base_url()}. "
                                   "Is Ollama running (or the URL right)?") from exc
        else:
            usage = res.usage
            log_call(prompt_version=prompt_version, model=res.model or config.model(), status="ok",
                     attempt=attempt + 1, repair=repair,
                     input_tokens=getattr(usage, "prompt_tokens", None),
                     output_tokens=getattr(usage, "completion_tokens", None),
                     duration_ms=round((time.perf_counter() - started) * 1000))
            return res.choices[0].message.content or ""

        log_call(prompt_version=prompt_version, model=config.model(), status=status,
                 attempt=attempt + 1, repair=repair,
                 duration_ms=round((time.perf_counter() - started) * 1000))
        if attempt < MAX_RETRIES:
            time.sleep(backoff_delay(attempt, retry_after))
    raise last_error
