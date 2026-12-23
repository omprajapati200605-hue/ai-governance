import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AIProvider


PROVIDER_SPECS = (
    ("openai", "openai", "OPENAI_API_KEY", "OPENAI_MODEL", "gpt-4o-mini"),
    ("anthropic", "anthropic", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "claude-sonnet-5-5"),
    ("gemini", "gemini", "GEMINI_API_KEY", "GEMINI_MODEL", "gemini-3.5-flash-lite"),
    ("sarvam", "sarvam", "SARVAM_API_KEY", "SARVAM_MODEL", "sarvam-105b"),
    ("deepseek", "deepseek", "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL", "deepseek-chat"),
    ("nvidia_nim", "nvidia_nim", "NVIDIA_NIM_API_KEY", "NVIDIA_NIM_MODEL", ""),
)
API_KEY_BY_KIND = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "sarvam": "SARVAM_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "nvidia": "NVIDIA_NIM_API_KEY",
    "nvidia_nim": "NVIDIA_NIM_API_KEY",
}
UNWANTED_NVIDIA_MODEL = "meta/llama-3.3-70b-instruct"


def provider_api_key_name(kind: str) -> str | None:
    return API_KEY_BY_KIND.get(kind)


def _configured_key(value: str) -> bool:
    return bool(value and value.lower() not in {
        "your_key", "your-key", "your key", "changeme", "replace_me", "replace-me",
    })


def ensure_provider_catalog(db: Session) -> None:
    existing = {
        provider.name: provider
        for provider in db.scalars(select(AIProvider))
    }
    for name, kind, key_name, model_name, default_model in PROVIDER_SPECS:
        model = os.getenv(model_name, default_model).strip() or default_model
        if name == "nvidia_nim" and model == UNWANTED_NVIDIA_MODEL:
            model = ""
        if name in existing:
            if name == "nvidia_nim":
                provider = existing[name]
                if model:
                    was_removed_model = (
                        not provider.model
                        or provider.model == UNWANTED_NVIDIA_MODEL
                    )
                    provider.model = model
                    if was_removed_model:
                        provider.enabled = _configured_key(os.getenv(key_name, "").strip())
                elif provider.model == UNWANTED_NVIDIA_MODEL:
                    provider.model = ""
                    provider.enabled = False
            continue
        api_key = os.getenv(key_name, "").strip()
        db.add(AIProvider(
            name=name,
            kind=kind,
            model=model,
            enabled=bool(_configured_key(api_key) and (name != "nvidia_nim" or model)),
            allowed_departments=[],
        ))


def provider_is_configured(kind: str) -> bool:
    if kind == "mock":
        return True
    key_name = provider_api_key_name(kind)
    if not key_name:
        return False
    api_key = os.getenv(key_name, "").strip()
    return _configured_key(api_key)
