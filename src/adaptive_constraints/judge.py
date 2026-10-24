from __future__ import annotations

import json
import os
from dataclasses import dataclass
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


@dataclass(frozen=True, slots=True)
class ModelCheckReport:
    task_id: str
    status: CheckStatus
    evidence: tuple[str, ...]
    confidence: float
    model_id: str
    raw_text: str
    error: str | None = None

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
            "raw_text": self.raw_text,
            "error": self.error,
            "needs_human_review": self.needs_human_review,
        }


def _judge_messages(task: TaskSpec, text: str) -> list[Message]:
    rule_ids = ", ".join(rule.id for rule in task.checks) or "无"
    return [
        Message(
            "system",
            "你是实验中的第三个评分模型。只返回 JSON，不要 Markdown 或额外解释。"
            'JSON 必须包含 status（passed、failed 或 undetermined）、evidence（字符串或字符串数组）和 confidence（0 到 1 的数字）。',
        ),
        Message(
            "user",
            f"任务标识：{task.id}\n检查规则 ID：{rule_ids}\n候选文本：\n{text}\n"
            "请依据任务事实和规则判断候选文本整体是否满足约束。",
        ),
    ]


def _as_text(response: object) -> str:
    value = getattr(response, "text", response)
    return value if isinstance(value, str) else str(value)


def _safe_error(error: BaseException, client: object) -> str:
    secret = os.getenv("SILICONFLOW_API_KEY") or getattr(client, "api_key", None)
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
    """Ask only the configured third model for a JSON semantic judgment."""

    model = judge_model or load_experiment_config(config_path).judge_model
    raw_text = ""
    try:
        response = client.generate(_judge_messages(task, text), model, model.seeds[0])
        raw_text = _as_text(response)
        status, evidence, confidence = _parse_payload(raw_text)
        return ModelCheckReport(task.id, status, evidence, confidence, model.id, raw_text)
    except Exception as exc:
        return ModelCheckReport(
            task.id,
            "undetermined",
            ("评分模型响应无法解析",),
            0.0,
            model.id,
            raw_text,
            error=_safe_error(exc, client),
        )
