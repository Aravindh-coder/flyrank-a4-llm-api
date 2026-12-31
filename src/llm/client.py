"""Talks to the model. Works with Ollama, OpenRouter or any OpenAI-compatible provider."""
from openai import OpenAI

from src.llm import config


def make_client() -> OpenAI:
    return OpenAI(base_url=config.base_url(), api_key=config.api_key())


def ask_model(messages: list[dict]) -> str:
    client = make_client()
    res = client.chat.completions.create(
        model=config.model(),
        messages=messages,
        temperature=0,  # same input -> same answer, as far as possible
    )
    return res.choices[0].message.content or ""
