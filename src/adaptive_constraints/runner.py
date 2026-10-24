from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .artifacts import append_manifest, latest_record, latest_run_records, new_run_id, utc_now, write_json
from .config import ConfigurationError, load_experiment_config, load_task
from .domain import RunManifest
from .model_client import ModelClient, ModelResponse
from .prompts import Message
from .validate_corpus import task_paths
from .workflows import compile_messages

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "configs" / "experiment.json"
DEFAULT_TASKS = PROJECT_ROOT / "data" / "tasks"
DEFAULT_OUTPUT = PROJECT_ROOT / "results" / "runs"


def _task_path(task_id: str, tasks_root: Path) -> Path:
    matches = [path for path in task_paths(tasks_root) if path.stem == task_id]
    if len(matches) != 1:
        raise ConfigurationError(f"expected one task for {task_id!r}, found {len(matches)}")
    return matches[0]


def _model(config: Any, model_id: str) -> Any:
    for model in config.models:
        if model.id == model_id:
            return model
    raise ConfigurationError(f"unknown model ID: {model_id}")


def _base_manifest(task: Any, condition_id: str, model: Any, repetition: int, run_id: str, status: str) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "task_id": task.id,
        "condition_id": condition_id,
        "model_id": model.id,
        "repetition": repetition,
        "difficulty": task.difficulty.level,
        "round_count": task.round_count,
        "status": status,
        "created_at": utc_now().isoformat(),
        "request_parameters": {
            "temperature": model.temperature,
            "max_output_tokens": model.max_output_tokens,
            "seed": model.seeds[repetition - 1],
            "seed_sequence": list(model.seeds),
        },
    }


def _matching_runs(output_dir: Path, task_id: str, condition_id: str, model_id: str, repetition: int) -> list[tuple[str, list[dict[str, Any]]]]:
    runs = []
    for run_id, records in latest_run_records(output_dir).items():
        first = records[0]
        if (
            first.get("task_id") == task_id
            and first.get("condition_id") == condition_id
            and first.get("model_id") == model_id
            and int(first.get("repetition", 0)) == repetition
        ):
            runs.append((run_id, records))
    return runs


def _response_path(run_dir: Path, round_number: int) -> Path:
    return run_dir / f"round-{round_number:02d}.response.json"


def _request_path(run_dir: Path, round_number: int) -> Path:
    return run_dir / f"round-{round_number:02d}.request.json"


def _manifest_model(payload: dict[str, Any]) -> RunManifest:
    fields = RunManifest.model_fields
    return RunManifest.model_validate({key: value for key, value in payload.items() if key in fields})


def _unique_artifact_path(path: Path) -> Path:
    if not path.exists():
        return path
    match = re.match(r"^(.*)\.(request|response)\.json$", path.name)
    if match is None:
        raise ValueError(f"unsupported artifact path: {path}")
    prefix, kind = match.groups()
    attempt = 2
    while True:
        candidate = path.with_name(f"{prefix}.attempt-{attempt}.{kind}.json")
        if not candidate.exists():
            return candidate
        attempt += 1


def _load_completed_round(run_dir: Path, round_number: int) -> tuple[list[Message], str] | None:
    response_prefix = f"round-{round_number:02d}"
    for response_path in sorted(run_dir.glob(f"{response_prefix}*.response.json"), reverse=True):
        response = json.loads(response_path.read_text(encoding="utf-8"))
        if response.get("error") is not None or "text" not in response:
            continue
        request_path = response_path.with_name(response_path.name.replace(".response.json", ".request.json"))
        if not request_path.exists():
            continue
        request = json.loads(request_path.read_text(encoding="utf-8"))
        messages = [Message(message["role"], message["content"]) for message in request.get("messages", [])]
        return messages, str(response.get("text", ""))
    return None


def _safe_error(error: BaseException, client: object | None = None) -> str:
    secret = os.getenv("SILICONFLOW_API_KEY") or getattr(client, "api_key", None)
    message = str(error)
    return message.replace(secret, "[REDACTED]") if secret else message


def run_task(
    task_id: str,
    condition_id: str,
    model_id: str,
    repetition: int,
    output_dir: Path,
    *,
    client: ModelClient | None = None,
    config_path: Path = DEFAULT_CONFIG,
    tasks_root: Path = DEFAULT_TASKS,
    resume: bool = False,
    force_new_run: bool = False,
    max_retries: int = 2,
) -> RunManifest:
    config = load_experiment_config(config_path)
    task = load_task(_task_path(task_id, tasks_root))
    if condition_id not in config.conditions:
        raise ConfigurationError(f"unknown condition ID: {condition_id}")
    model = _model(config, model_id)
    if repetition < 1 or repetition > len(model.seeds):
        raise ConfigurationError(f"repetition must be between 1 and {len(model.seeds)} for {model_id}")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    existing = _matching_runs(output_dir, task_id, condition_id, model_id, repetition)
    selected_run: tuple[str, list[dict[str, Any]]] | None = None
    if not force_new_run and existing:
        completed = [item for item in existing if latest_record(item[1]).get("status") == "completed"]
        if completed:
            selected_run = sorted(completed, key=lambda item: item[0])[-1]
            return _manifest_model(latest_record(selected_run[1]) or {})
        if resume:
            selected_run = sorted(existing, key=lambda item: item[0])[-1]

    run_id = selected_run[0] if selected_run else new_run_id(task_id, condition_id, model_id, repetition)
    run_dir = output_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    if selected_run:
        initial = latest_record(selected_run[1]) or {}
        manifest_data = dict(initial)
    else:
        manifest_data = _base_manifest(task, condition_id, model, repetition, run_id, "planned")
        append_manifest(output_dir, run_dir, manifest_data)

    manifest_data["status"] = "running"
    append_manifest(output_dir, run_dir, manifest_data)

    history: list[Message] = []
    for round_number in range(1, task.round_count + 1):
        response_path = _response_path(run_dir, round_number)
        request_path = _unique_artifact_path(_request_path(run_dir, round_number))
        completed_round = _load_completed_round(run_dir, round_number)
        if completed_round is not None:
            prior_messages, text = completed_round
            history.extend((*prior_messages, Message("assistant", text)))
            continue
        messages = compile_messages(task, condition_id, round_number, history)
        request_payload = {
            "run_id": run_id,
            "round": round_number,
            "model_id": model.id,
            "model": model.name,
            "temperature": model.temperature,
            "max_output_tokens": model.max_output_tokens,
            "seed": model.seeds[repetition - 1],
            "messages": [dict(message) for message in messages],
        }
        write_json(request_path, request_payload)
        last_error: str | None = None
        result: ModelResponse | None = None
        active_client = client or ModelClient()
        for attempt in range(max_retries + 1):
            try:
                result = active_client.generate(messages, model, model.seeds[repetition - 1])
                break
            except Exception as exc:
                last_error = _safe_error(exc, active_client)
                if attempt >= max_retries:
                    break
        if result is None:
            error_payload = {
                "run_id": run_id,
                "round": round_number,
                "model_id": model.id,
                "temperature": model.temperature,
                "max_output_tokens": model.max_output_tokens,
                "seed": model.seeds[repetition - 1],
                "attempts": max_retries + 1,
                "error": last_error or "unknown model error",
                "raw_response": None,
            }
            write_json(_unique_artifact_path(response_path), error_payload)
            manifest_data["status"] = "failed"
            append_manifest(output_dir, run_dir, manifest_data)
            return _manifest_model(manifest_data)
        response_payload = {
            "run_id": run_id,
            "round": round_number,
            "model_id": result.model_id,
            "temperature": result.temperature,
            "max_output_tokens": result.max_output_tokens,
            "seed": result.seed,
            "request_id": result.request_id,
            "usage": result.usage,
            "elapsed_ms": result.elapsed_ms,
            "text": result.text,
            "raw_response": result.raw_response,
            "error": None,
        }
        write_json(_unique_artifact_path(response_path), response_payload)
        history.extend((*messages, Message("assistant", result.text)))
    manifest_data["status"] = "completed"
    append_manifest(output_dir, run_dir, manifest_data)
    return _manifest_model(manifest_data)
