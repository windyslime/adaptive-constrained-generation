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
    """Small OpenAI-compatible client with per-platform credentials.

    Tested models may use SiliconFlow while the judge uses DeepSeek in the same
    process.  Explicit ``base_url``/``api_key`` arguments override both; without
    them credentials are selected from the environment by ``ModelSpec.platform``.
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 120.0,
        proxy: str | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url_override = base_url.rstrip("/") if base_url else None
        self._api_key_override = api_key
        self.base_url = self._base_url_override or "https://api.deepseek.com"
        self.api_key = (
            api_key
            if api_key is not None
            else (
                os.getenv("DEEPSEEK_API_KEY")
                or os.getenv("SILICONFLOW_API_KEY")
                or os.getenv("OPENAI_API_KEY")
            )
        )
        # httpx 0.28 parses NO_PROXY entries as URL patterns and rejects values
        # such as "[::1]".  Read the proxy explicitly and disable environment
        # proxy discovery so a malformed NO_PROXY cannot block every call.
        selected_proxy = proxy
        if selected_proxy is None:
            selected_proxy = (
                os.getenv("DEEPSEEK_PROXY")
                or os.getenv("HTTPS_PROXY")
                or os.getenv("https_proxy")
                or os.getenv("HTTP_PROXY")
                or os.getenv("http_proxy")
            )
        self.proxy = selected_proxy.strip() if selected_proxy else None
        self.timeout = timeout
        self._http_client = http_client

    def _credentials(self, model: ModelSpec) -> tuple[str, str | None]:
        if self._base_url_override:
            base_url = self._base_url_override
        elif model.platform == "siliconflow":
            base_url = (
                os.getenv("SILICONFLOW_BASE_URL")
                or os.getenv("OPENAI_BASE_URL")
                or "https://api.siliconflow.cn/v1"
            )
        else:
            base_url = os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com"
        if self._api_key_override is not None:
            api_key = self._api_key_override
        elif model.platform == "siliconflow":
            api_key = os.getenv("SILICONFLOW_API_KEY") or os.getenv("OPENAI_API_KEY")
        else:
            api_key = os.getenv("DEEPSEEK_API_KEY")
        return base_url.rstrip("/"), api_key

    def _new_http_client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": self.timeout, "trust_env": False}
        if self.proxy:
            kwargs["proxy"] = self.proxy
        return httpx.Client(**kwargs)

    def generate(
        self,
        messages: list[Message] | Sequence[Mapping[str, str]],
        model: ModelSpec,
        seed: int,
        extra_payload: Mapping[str, Any] | None = None,
    ) -> ModelResponse:
        base_url, api_key = self._credentials(model)
        if not api_key:
            raise ModelClientError(f"API key is required for platform {model.platform!r}")
        payload: dict[str, Any] = {
            "model": model.name,
            "messages": [dict(message) for message in messages],
            "temperature": model.temperature,
            "max_tokens": model.max_output_tokens,
            "seed": seed,
        }
        if extra_payload:
            payload.update(dict(extra_payload))
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        client = self._http_client or self._new_http_client()
        started = time.perf_counter()
        response = None
        try:
            response = client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
            response.raise_for_status()
            raw = response.json()
        except Exception as exc:
            message = _safe_error(exc, api_key)
            if response is not None:
                try:
                    body = _safe_error(response.text[:800], api_key)
                except Exception:
                    body = ""
                if body:
                    message = f"{message} | response_body={body}"
            raise ModelClientError(message) from exc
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
            raw_response=_redact(raw, api_key),
            elapsed_ms=elapsed_ms,
            model_id=model.id,
            temperature=model.temperature,
            max_output_tokens=model.max_output_tokens,
            seed=seed,
        )
