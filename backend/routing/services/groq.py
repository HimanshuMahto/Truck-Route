from __future__ import annotations

from .openai_compat import Provider

PROVIDER = Provider(name="groq", label="Groq", key_setting="GROQ_API_KEY", model_setting="GROQ_MODEL", url_setting="GROQ_URL")


def enabled() -> bool:
    return PROVIDER.enabled()


def model() -> str:
    return PROVIDER.model()


def chat(messages: list[dict], **kwargs) -> dict:
    return PROVIDER.chat(messages, **kwargs)
