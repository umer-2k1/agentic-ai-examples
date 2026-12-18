"""Paths, environment loading and YAML config parsing.

This module keeps no secrets in memory beyond the root .env values.
The UI receives the raw YAML (which only contains ${VAR} placeholders).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Iterator

import yaml

ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT.parent
ENV_FILES = (ROOT / ".env", REPO_ROOT / ".env")
CONFIG_PATH = ROOT / "config.yaml"
WEB_DIR = ROOT / "web"

_PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def load_env() -> None:
    """Load KEY=VALUE lines without overwriting existing environment values."""
    for path in ENV_FILES:
        if not path.exists():
            continue
        for raw in path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value:
                os.environ.setdefault(key, value)


load_env()


def env_status() -> dict[str, bool]:
    return {
        "OPENCODE_BASE_URL": bool(os.getenv("OPENCODE_BASE_URL")),
        "OPENCODE_API_KEY": bool(os.getenv("OPENCODE_API_KEY")),
        "GROQ_API_KEY": bool(os.getenv("GROQ_API_KEY")),
    }


def read_raw_config() -> str:
    return CONFIG_PATH.read_text()


def write_raw_config(text: str) -> dict[str, Any]:
    """Validate YAML shape and save it. Raises ValueError on a bad config."""
    parsed = yaml.safe_load(text)
    if not isinstance(parsed, dict):
        raise ValueError("config must be a YAML mapping")
    models = parsed.get("model_list")
    if not isinstance(models, list) or not models:
        raise ValueError("model_list must be a non-empty list")
    for item in models:
        if not isinstance(item, dict) or not item.get("model_name"):
            raise ValueError("each model_list entry needs a model_name")
        params = item.get("litellm_params")
        if not isinstance(params, dict) or not params.get("model"):
            raise ValueError(f"{item.get('model_name')}: litellm_params.model is required")
    CONFIG_PATH.write_text(text)
    return parsed


def expand_env(value: Any) -> Any:
    """Recursively replace ${VAR} in parsed YAML values."""
    if isinstance(value, str):
        return _PLACEHOLDER.sub(lambda m: os.getenv(m.group(1), ""), value)
    if isinstance(value, list):
        return [expand_env(v) for v in value]
    if isinstance(value, dict):
        return {k: expand_env(v) for k, v in value.items()}
    return value


def load_config() -> dict[str, Any]:
    raw = yaml.safe_load(read_raw_config())
    if not isinstance(raw, dict):
        raise ValueError("config.yaml must contain a mapping")
    return expand_env(raw)


def iter_deployments(config: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for item in config.get("model_list", []):
        info = item.get("model_info") or {}
        params = item.get("litellm_params") or {}
        yield {
            "alias": item.get("model_name"),
            "model": params.get("model"),
            "provider": info.get("provider", _provider_from_model(params.get("model", ""))),
            "id": info.get("id", params.get("model")),
            "display_name": info.get("display_name", params.get("model")),
            "role": info.get("role", ""),
            "description": info.get("description", ""),
            "weight": params.get("weight", info.get("weight", 1)),
        }


def _provider_from_model(model: str) -> str:
    prefix = model.split("/", 1)[0]
    return {"openai": "OpenCode", "groq": "Groq"}.get(prefix, prefix)
