"""Settings from .env (GEMINI_API_KEY, POSTGRES_URL) and secret redaction."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

from .errors import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_URL_CREDENTIALS = re.compile(r"(\w+://)[^/@\s]+@")
_GOOGLE_KEY = re.compile(r"AIza[0-9A-Za-z_\-]{20,}")


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    postgres_url: str


def load_settings() -> Settings:
    """Read both variables; shell variables take precedence over .env."""
    env_file = find_dotenv(usecwd=True) or PROJECT_ROOT / ".env"
    load_dotenv(env_file, override=False)

    values = {}
    for name in ("GEMINI_API_KEY", "POSTGRES_URL"):
        value = os.environ.get(name, "").strip()
        if not value:
            raise ConfigError(f"{name} is not set (copy .env.example to .env and fill it in)")
        values[name] = value
    return Settings(values["GEMINI_API_KEY"], values["POSTGRES_URL"])


def redact(text: str, *secrets: str) -> str:
    """Hide URL credentials, Google API keys and any given secret values."""
    text = _URL_CREDENTIALS.sub(r"\1***@", text)
    text = _GOOGLE_KEY.sub("AIza***", text)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text
