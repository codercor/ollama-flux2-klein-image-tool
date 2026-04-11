from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import requests

from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError


class OllamaFlux2KleinProvider(ToolProvider):
    def _validate_credentials(self, credentials: dict[str, Any]) -> None:
        base_url = str(credentials.get("base_url") or "").strip()
        if not base_url:
            raise ToolProviderCredentialValidationError("base_url is required")

        default_model = str(credentials.get("default_model") or "x/flux2-klein").strip()
        timeout = _parse_timeout(credentials.get("timeout"), default=20)
        api_key = str(credentials.get("api_key") or "ollama").strip() or "ollama"

        ollama_root = _normalize_ollama_root(base_url)
        headers = {"Authorization": f"Bearer {api_key}"}

        try:
            response = requests.get(
                f"{ollama_root}/api/tags",
                headers=headers,
                timeout=timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:  # pragma: no cover
            raise ToolProviderCredentialValidationError(
                f"Failed to reach Ollama at {ollama_root}: {exc}"
            ) from exc

        models: set[str] = set()
        for item in payload.get("models", []):
            name = str(item.get("name") or "").strip()
            model = str(item.get("model") or "").strip()
            if name:
                models.add(name)
            if model:
                models.add(model)

        if not models:
            raise ToolProviderCredentialValidationError(
                "Connected to Ollama, but no local models were found. Pull x/flux2-klein first."
            )

        if not _model_exists(default_model, models):
            available = ", ".join(sorted(models)[:20])
            raise ToolProviderCredentialValidationError(
                f"Model '{default_model}' was not found in Ollama. Available models: {available}"
            )


def _model_exists(target: str, models: set[str]) -> bool:
    if target in models:
        return True
    for model in models:
        if model.startswith(f"{target}:") or target.startswith(f"{model}:"):
            return True
    return False


def _normalize_ollama_root(base_url: str) -> str:
    normalized = base_url.strip().rstrip("/")
    if normalized.endswith("/v1"):
        normalized = normalized[:-3]
    if normalized.endswith("/api"):
        normalized = normalized[:-4]

    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"}:
        raise ToolProviderCredentialValidationError(
            "base_url must start with http:// or https://"
        )
    if not parsed.netloc:
        raise ToolProviderCredentialValidationError("base_url is invalid")
    return normalized


def _parse_timeout(value: Any, default: int) -> int:
    try:
        parsed = int(str(value or default).strip())
        return max(1, parsed)
    except Exception:
        return default
