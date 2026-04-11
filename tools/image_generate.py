from __future__ import annotations

import base64
import re
from collections.abc import Generator
from typing import Any
from urllib.parse import urlparse

import requests

from dify_plugin import Tool
from dify_plugin.entities.tool import ToolInvokeMessage


class ImageGenerateTool(Tool):
    def _invoke(self, tool_parameters: dict[str, Any]) -> Generator[ToolInvokeMessage]:
        prompt = str(tool_parameters.get("prompt") or "").strip()
        if not prompt:
            raise ValueError("prompt is required")

        credentials = self.runtime.credentials or {}
        base_url = _normalize_openai_base_url(str(credentials.get("base_url") or "http://localhost:11434"))
        api_key = str(credentials.get("api_key") or "ollama").strip() or "ollama"
        model = str(tool_parameters.get("model") or credentials.get("default_model") or "x/flux2-klein").strip()
        size = str(tool_parameters.get("size") or "1024x1024").strip() or "1024x1024"
        n = _parse_n(tool_parameters.get("n"), default=1)
        timeout = _parse_timeout(credentials.get("timeout"), default=180)

        payload = {
            "model": model,
            "prompt": prompt,
            "size": size,
            "response_format": "b64_json",
            "n": n,
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }

        response = requests.post(
            f"{base_url}/images/generations",
            headers=headers,
            json=payload,
            timeout=timeout,
        )

        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            raise RuntimeError(_build_error_message(response)) from exc

        data = response.json().get("data", [])
        if not data:
            raise RuntimeError("Ollama returned no image data.")

        successful = 0
        yield self.create_text_message(
            f"Generated {len(data)} image(s) with {model}."
        )

        for index, item in enumerate(data, start=1):
            b64_json = item.get("b64_json")
            if not b64_json:
                continue
            blob = base64.b64decode(b64_json)
            filename = f"{_slugify_filename(prompt)}-{index}.png"
            successful += 1
            yield self.create_blob_message(
                blob=blob,
                meta={
                    "filename": filename,
                    "mime_type": "image/png",
                },
            )

        if successful == 0:
            raise RuntimeError("Ollama returned a response, but no usable image blobs were found.")

        yield self.create_variable_message("model", model)
        yield self.create_variable_message("image_count", successful)
        yield self.create_variable_message("prompt_used", prompt)
        yield self.create_json_message(
            {
                "model": model,
                "image_count": successful,
                "size": size,
                "prompt_used": prompt,
            }
        )


def _normalize_openai_base_url(base_url: str) -> str:
    normalized = base_url.strip().rstrip("/")
    if normalized.endswith("/api"):
        normalized = normalized[:-4]
    if not normalized.endswith("/v1"):
        normalized = f"{normalized}/v1"

    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("base_url must start with http:// or https://")
    if not parsed.netloc:
        raise ValueError("base_url is invalid")
    return normalized


def _parse_timeout(value: Any, default: int) -> int:
    try:
        parsed = int(str(value or default).strip())
        return max(1, parsed)
    except Exception:
        return default


def _parse_n(value: Any, default: int) -> int:
    try:
        parsed = int(float(value or default))
        return min(max(parsed, 1), 4)
    except Exception:
        return default


def _slugify_filename(prompt: str) -> str:
    head = prompt[:50].strip().lower() or "generated-image"
    slug = re.sub(r"[^a-z0-9]+", "-", head).strip("-")
    return slug or "generated-image"


def _build_error_message(response: requests.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict):
            detail = payload.get("error") or payload.get("message") or payload
        else:
            detail = payload
    except Exception:
        detail = response.text
    return f"Ollama image request failed with status {response.status_code}: {detail}"
