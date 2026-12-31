"""Prompts live in files under prompts/, each with a version number in its name."""
import json
from functools import lru_cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
PROMPT_VERSION = "triage-v1"


@lru_cache
def load_prompt(version: str = PROMPT_VERSION) -> str:
    return (PROMPTS_DIR / f"{version}.md").read_text(encoding="utf-8")


def build_messages(task_text: str, version: str = PROMPT_VERSION) -> list[dict]:
    """System prompt = our instructions. User message = the task, JSON-encoded.

    Keeping the user's text in its own message (and inside JSON quotes) builds a
    wall between our instructions and their content: a defence against prompt injection.
    """
    return [
        {"role": "system", "content": load_prompt(version)},
        {"role": "user", "content": json.dumps({"task_text": task_text})},
    ]
