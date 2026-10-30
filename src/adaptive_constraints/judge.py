from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from .checks import CheckStatus
from .config import load_experiment_config
from .domain import ModelSpec, TaskSpec
from .model_client import ModelClient
from .prompts import Message

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "configs" / "experiment.json"
LOW_CONFIDENCE_THRESHOLD = 0.8


def _config_digest(config_path: Path) -> str | None:
    try:
        return hashlib.sha256(Path(config_path).read_bytes()).hexdigest()
    except OSError:
        return None


@dataclass(frozen=True, slots=True)
class ModelCheckReport:
    task_id: str
    status: CheckStatus
    evidence: tuple[str, ...]
    confidence: float
    model_id: str
    raw_text: str
    error: str | None = None
    config_id: str | None = None
    model_name: str | None = None
    platform: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    seed: int | None = None
    request_messages: tuple[dict[str, str], ...] = ()
    timestamp: str | None = None
    elapsed_ms: int | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    raw_response: dict[str, Any] | None = None
    request_id: str | None = None
    config_sha256: str | None = None

    @property
    def needs_human_review(self) -> bool:
        return self.error is not None or self.status == "undetermined" or self.confidence < LOW_CONFIDENCE_THRESHOLD

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "evidence": list(self.evidence),
            "confidence": self.confidence,
            "model_id": self.model_id,
            "config_id": self.config_id,
            "model": self.model_name,
            "platform": self.platform,
            "temperature": self.temperature,
            "max_output_tokens": self.max_output_tokens,
            "seed": self.seed,
            "request_messages": list(self.request_messages),
            "timestamp": self.timestamp,
            "elapsed_ms": self.elapsed_ms,
            "usage": self.usage,
            "raw_text": self.raw_text,
            "raw_response": self.raw_response,
            "request_id": self.request_id,
            "config_sha256": self.config_sha256,
            "error": self.error,
            "needs_human_review": self.needs_human_review,
        }


def _judge_messages(task: TaskSpec, text: str) -> list[Message]:
    rules = "\n".join(
        f"- {rule.id}（{rule.kind}）：{rule.description}；value={json.dumps(rule.value, ensure_ascii=False)}"
        for rule in task.checks
    ) or "- 无"
    must = "\n".join(f"- {item}" for item in task.must_include) or "- 无"
    forbidden = "\n".join(f"- {item}" for item in task.forbidden) or "- 无"
    rules_long = "\n".join(f"- {item}" for item in task.long_term_rules) or "- 无"
    bounds = "\n".join(f"- {item}" for item in task.editable_bounds) or "- 无"
    return [
        Message(
            "system",
            "你是独立于被测模型的语义检查模型，只作为辅助证据，不是人工评分者。"
            "只返回 JSON，不要 Markdown 或额外解释。"
            'JSON 必须包含 status（passed、failed 或 undetermined）、evidence（字符串或字符串数组）和 confidence（0 到 1 的数字）。',
        ),
        Message(
            "user",
            f"任务标识：{task.id}\n任务标题：{task.title}\n"
            f"输入材料：\n{task.input_material}\n"
            f"当前任务：\n{task.current_task}\n"
            f"长期规则：\n{rules_long}\n"
            f"可调整范围：\n{bounds}\n"
            f"必须包含：\n{must}\n"
            f"禁止事项：\n{forbidden}\n"
            f"检查规则：\n{rules}\n"
            f"候选文本：\n{text}\n"
            "请依据以上任务事实、必须包含项、禁止事项和检查规则，判断候选文本整体是否满足约束；"
            "缺少信息时返回 undetermined。",
        ),
    ]


def _as_text(response: object) -> str:
    value = getattr(response, "text", response)
    return value if isinstance(value, str) else str(value)


def _safe_error(error: BaseException, client: object) -> str:
    secret = (
        os.getenv("DEEPSEEK_API_KEY")
        or os.getenv("SILICONFLOW_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or getattr(client, "api_key", None)
    )
    message = str(error)
    return message.replace(secret, "[REDACTED]") if secret else message


def _parse_payload(raw_text: str) -> tuple[CheckStatus, tuple[str, ...], float]:
    payload = json.loads(raw_text)
    if not isinstance(payload, dict):
        raise ValueError("judge response must be a JSON object")
    status = payload.get("status")
    if status not in {"passed", "failed", "undetermined"}:
        raise ValueError("judge status must be passed, failed, or undetermined")
    evidence_value = payload.get("evidence")
    if isinstance(evidence_value, str):
        evidence = (evidence_value,)
    elif isinstance(evidence_value, list) and all(isinstance(item, str) for item in evidence_value):
        evidence = tuple(evidence_value)
    else:
        raise ValueError("judge evidence must be a string or string array")
    confidence = payload.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise ValueError("judge confidence must be a number between 0 and 1")
    return status, evidence, float(confidence)


def run_model_checks(
    task: TaskSpec,
    text: str,
    client: ModelClient,
    *,
    judge_model: ModelSpec | None = None,
    config_path: Path = DEFAULT_CONFIG,
) -> ModelCheckReport:
    """Ask only the configured third model for a JSON semantic judgment.

    The returned report contains the complete request messages, model metadata,
    usage, latency, raw server JSON, and config hash so judge calls can be
    audited exactly like generation calls.  The judge shares its model name with
    ``model_a`` and is therefore auxiliary evidence, never an independent rater.
    """

    model = judge_model or load_experiment_config(config_path).judge_model
    config_sha256 = _config_digest(config_path)
    messages = _judge_messages(task, text)
    request_messages = tuple(dict(message) for message in messages)
    seed = model.seeds[0]
    timestamp = datetime.now(timezone.utc).isoformat()
    raw_text = ""
    response = None
    status: CheckStatus = "undetermined"
    evidence: tuple[str, ...] = ("评分模型响应无法解析",)
    confidence = 0.0
    error: str | None = None
    try:
        response = client.generate(messages, model, seed)
        raw_text = _as_text(response)
        status, evidence, confidence = _parse_payload(raw_text)
    except Exception as exc:
        error = _safe_error(exc, client)
    elapsed_ms = getattr(response, "elapsed_ms", None) if response is not None else None
    usage = getattr(response, "usage", None) if response is not None else None
    return ModelCheckReport(
        task.id,
        status,
        evidence,
        confidence,
        model.id,
        raw_text,
        error=error,
        config_id=model.id,
        model_name=model.name,
        platform=model.platform,
        temperature=model.temperature,
        max_output_tokens=model.max_output_tokens,
        seed=seed,
        request_messages=request_messages,
        timestamp=timestamp,
        elapsed_ms=elapsed_ms,
        usage=dict(usage) if isinstance(usage, dict) else {},
        raw_response=getattr(response, "raw_response", None) if response is not None else None,
        request_id=getattr(response, "request_id", None) if response is not None else None,
        config_sha256=config_sha256,
    )
