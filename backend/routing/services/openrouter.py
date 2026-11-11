from __future__ import annotations

from .openai_compat import Provider

PROVIDER = Provider(
    name="openrouter",
    label="OpenRouter",
    key_setting="OPENROUTER_API_KEY",
    model_setting="OPENROUTER_MODEL",
    url_setting="OPENROUTER_URL",
    headers={"X-Title": "Route weather check"},
)


def enabled() -> bool:
    return PROVIDER.enabled()


def model() -> str:
    return PROVIDER.model()


def chat(messages: list[dict], **kwargs) -> dict:
    return PROVIDER.chat(messages, **kwargs)
