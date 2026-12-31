"""The AI step, made trustworthy.

    build prompt -> call model -> parse + validate -> repair once if needed
                 -> return clean TriageResult   or   raise TriageFailed (-> 422)

The model's answer is treated like any untrusted outside data: it never reaches
the caller unless it passes the schema.
"""
import hashlib
import json
import re
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from src.llm.client import ask_model
from src.llm.prompts import PROMPT_VERSION, build_messages
from src.llm.schema import TriageResult

LOGS_DIR = Path(__file__).resolve().parents[2] / "logs"


class TriageFailed(Exception):
    """The model could not produce a valid answer, even after one repair."""


def parse_and_validate(raw: str) -> TriageResult:
    """Models like to add chatter or ```json fences. Find the JSON object, then
    check it against the schema. Raises ValueError with a readable reason."""
    text = re.sub(r"```(?:json)?", "", raw).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("The answer did not contain a JSON object.")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"The JSON could not be parsed: {exc.msg}.")
    try:
        return TriageResult.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'answer'}: {err['msg']}" for err in exc.errors())
        raise ValueError(f"The JSON did not match the schema ({problems}).")


def quarantine(task_text: str, raw_outputs: list[str], error: str) -> None:
    """Keep the bad answers for a human to look at later. Never crash."""
    LOGS_DIR.mkdir(exist_ok=True)
    entry = {"time": datetime.now(timezone.utc).isoformat(), "prompt_version": PROMPT_VERSION,
             "input": task_text, "raw_outputs": raw_outputs, "error": error}
    with open(LOGS_DIR / "quarantine.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


# ---------- Extra: a small in-memory cache ----------
# The key includes the prompt version: a new prompt makes old answers stale.
CACHE_SIZE = 500
_cache: "OrderedDict[str, TriageResult]" = OrderedDict()


def cache_key(task_text: str) -> str:
    normalised = " ".join(task_text.lower().split())
    return hashlib.sha256(f"{PROMPT_VERSION}|{normalised}".encode()).hexdigest()


def run_triage(task_text: str) -> TriageResult:
    key = cache_key(task_text)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    result = _run_triage_uncached(task_text)
    _cache[key] = result
    if len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)  # forget the oldest entry
    return result


def _run_triage_uncached(task_text: str) -> TriageResult:
    messages = build_messages(task_text)
    first_raw = ask_model(messages, prompt_version=PROMPT_VERSION)
    try:
        return parse_and_validate(first_raw)
    except ValueError as first_error:
        # One repair retry: show the model its own answer and exactly what was wrong.
        repair_messages = messages + [
            {"role": "assistant", "content": first_raw},
            {"role": "user", "content": (
                f"Your previous answer was rejected for this reason: {first_error} "
                "Return only corrected JSON matching the schema.")},
        ]
        second_raw = ask_model(repair_messages, prompt_version=PROMPT_VERSION, repair=True)
        try:
            return parse_and_validate(second_raw)
        except ValueError as second_error:
            quarantine(task_text, [first_raw, second_raw], str(second_error))
            raise TriageFailed(str(second_error))
