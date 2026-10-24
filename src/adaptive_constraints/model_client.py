from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import httpx

from .domain import ModelSpec
from .prompts import Message


class ModelClientError(RuntimeError):
    """A model request failed without exposing credentials."""


@dataclass(frozen=True, slots=True)
class ModelResponse:
    text: str
    usage: dict[str, Any]
    request_id: str | None
    raw_response: dict[str, Any]
    elapsed_ms: int
    model_id: str
    temperature: float
    max_output_tokens: int
    seed: int


def _safe_error(exc: BaseException, secret: str | None) -> str:
    message = str(exc)
    if secret:
        message = message.replace(secret, "[REDACTED]")
    return message


def _redact(value: Any, secret: str) -> Any:
    if isinstance(value, str):
        return value.replace(secret, "[REDACTED]")
    if isinstance(value, dict):
        return {key: _redact(item, secret) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item, secret) for item in value]
    return value


class ModelClient:
    """Small OpenAI-compatible client for SiliconFlow and compatible endpoints."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("SILICONFLOW_BASE_URL") or "https://api.siliconflow.cn/v1").rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("SILICONFLOW_API_KEY")
        self.timeout = timeout
        self._http_client = http_client

    def generate(
        self,
        messages: list[Message] | Sequence[Mapping[str, str]],
        model: ModelSpec,
        seed: int,
    ) -> ModelResponse:
        if not self.api_key:
            raise ModelClientError("SILICONFLOW_API_KEY is required")
        payload = {
            "model": model.name,
            "messages": [dict(message) for message in messages],
            "temperature": model.temperature,
            "max_tokens": model.max_output_tokens,
            "seed": seed,
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        client = self._http_client or httpx.Client(timeout=self.timeout)
        started = time.perf_counter()
        try:
            response = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
            response.raise_for_status()
            raw = response.json()
        except Exception as exc:
            raise ModelClientError(_safe_error(exc, self.api_key)) from exc
        finally:
            if self._http_client is None:
                client.close()
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        if not isinstance(raw, dict):
            raise ModelClientError("model response must be a JSON object")
        try:
            choice = raw["choices"][0]
            content = choice["message"]["content"]
            if isinstance(content, list):
                content = "".join(
                    part.get("text", "") if isinstance(part, dict) else str(part) for part in content
                )
            text = str(content)
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelClientError("model response did not contain choices[0].message.content") from exc
        usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
        request_id = response.headers.get("x-request-id") or raw.get("id")
        return ModelResponse(
            text=text,
            usage=dict(usage),
            request_id=str(request_id) if request_id is not None else None,
            raw_response=_redact(raw, self.api_key),
            elapsed_ms=elapsed_ms,
            model_id=model.id,
            temperature=model.temperature,
            max_output_tokens=model.max_output_tokens,
            seed=seed,
        )
