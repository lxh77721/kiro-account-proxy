"""Configuration helpers."""

import os
import tempfile
from pathlib import Path

KIRO_API_URL = "https://q.us-east-1.amazonaws.com/generateAssistantResponse"
MODELS_URL = "https://q.us-east-1.amazonaws.com/ListAvailableModels"

APP_HOME = Path(os.getenv("KIRO_PROXY_HOME", "~/.kiro-proxy")).expanduser()


def _iter_token_dir_candidates():
    """Yield token-cache candidates in priority order."""
    env_dir = os.getenv("KIRO_PROXY_TOKEN_DIR", "").strip()
    if env_dir:
        yield Path(env_dir).expanduser()

    yield Path.home() / ".aws/sso/cache"
    yield APP_HOME / "tokens"

    # Service users and containers often have a read-only HOME. Fall back to a
    # project-local cache and finally to the system temp directory.
    try:
        yield Path.cwd() / ".kiro-proxy" / "tokens"
    except Exception:
        pass

    yield Path(tempfile.gettempdir()) / "kiro-proxy" / "tokens"


def get_token_cache_dir() -> Path:
    """Return a writable credential directory."""
    for directory in _iter_token_dir_candidates():
        try:
            directory.mkdir(parents=True, exist_ok=True)
            probe = directory / ".kiro-proxy-write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return directory
        except Exception:
            continue

    raise PermissionError(
        "No writable token cache directory available. "
        "Set KIRO_PROXY_TOKEN_DIR to a writable path."
    )


TOKEN_PATH = get_token_cache_dir() / "kiro-auth-token.json"

# Quota config
QUOTA_COOLDOWN_SECONDS = 300

# Model mapping
MODEL_MAPPING = {
    "claude-3-5-sonnet-20241022": "claude-sonnet-4",
    "claude-3-5-sonnet-latest": "claude-sonnet-4",
    "claude-3-5-sonnet": "claude-sonnet-4",
    "claude-3-5-haiku-20241022": "claude-haiku-4.5",
    "claude-3-5-haiku-latest": "claude-haiku-4.5",
    "claude-3-opus-20240229": "claude-opus-4.5",
    "claude-3-opus-latest": "claude-opus-4.5",
    "claude-3-sonnet-20240229": "claude-sonnet-4",
    "claude-3-haiku-20240307": "claude-haiku-4.5",
    "claude-4-sonnet": "claude-sonnet-4",
    "claude-4-opus": "claude-opus-4.5",
    "gpt-4o": "claude-sonnet-4",
    "gpt-4o-mini": "claude-haiku-4.5",
    "gpt-4-turbo": "claude-sonnet-4",
    "gpt-4": "claude-sonnet-4",
    "gpt-3.5-turbo": "claude-haiku-4.5",
    "o1": "claude-opus-4.5",
    "o1-preview": "claude-opus-4.5",
    "o1-mini": "claude-sonnet-4",
    "gemini-2.0-flash": "claude-sonnet-4",
    "gemini-2.0-flash-thinking": "claude-opus-4.5",
    "gemini-1.5-pro": "claude-sonnet-4.5",
    "gemini-1.5-flash": "claude-sonnet-4",
    "sonnet": "claude-sonnet-4",
    "haiku": "claude-haiku-4.5",
    "opus": "claude-opus-4.5",
}

KIRO_MODELS = {
    "auto",
    "claude-sonnet-4.5",
    "claude-sonnet-4",
    "claude-haiku-4.5",
    "claude-opus-4.5",
}


def map_model_name(model: str) -> str:
    """Map external model names to Kiro-supported names."""
    if not model:
        return "claude-sonnet-4"
    if model in MODEL_MAPPING:
        return MODEL_MAPPING[model]
    if model in KIRO_MODELS:
        return model

    model_lower = model.lower()
    if "opus" in model_lower:
        return "claude-opus-4.5"
    if "haiku" in model_lower:
        return "claude-haiku-4.5"
    if "sonnet" in model_lower:
        return "claude-sonnet-4.5" if "4.5" in model_lower else "claude-sonnet-4"
    return "claude-sonnet-4"
