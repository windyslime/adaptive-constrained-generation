"""Local blind-rating web application.

The web layer deliberately delegates all rating state transitions to
``ScoringDatabase``.  Artifact files are read-only inputs and are never used to
decide whether reference material may be revealed.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .rubric import DIMENSIONS, DIMENSION_KEYS, Rubric, get_rubric
from .scoring_db import (
    InvalidScoreError,
    ReferenceUnavailableError,
    ScoringDatabase,
    ScoringError,
    ScoringStateError,
    UnknownSampleError,
)


_PACKAGE_ROOT = Path(__file__).resolve().parent
_TEMPLATE_ROOT = _PACKAGE_ROOT / "templates"
_STATIC_ROOT = _PACKAGE_ROOT / "static"
_DEFAULT_RATER = "local-rater"
_CONFLICT_PREFIX = "[冲突标记]"
_SAFE_TEXT_KEYS = ("output_text", "final_output", "model_output", "text", "content")


@dataclass
class ArtifactSample:
    """Safe, presentation-oriented view of one artifact sample."""

    sample_id: str
    category: str = "basic"
    condition_key: str = "unknown"
    condition_label: str = "匿名条件 01"
    title: str = "待评分样本"
    current_task: str = "暂无任务说明"
    input_material: str = "暂无输入材料"
    long_term_rules: tuple[str, ...] = ()
    editable_bounds: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()
    outputs: list[dict[str, str]] = field(default_factory=list)


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    return ""


def _as_strings(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value.strip() else ()
    if isinstance(value, (list, tuple)):
        return tuple(item.strip() for item in value if isinstance(item, str) and item.strip())
    return ()


def _json_documents(root: Path) -> list[tuple[Path, Any]]:
    if not root.exists():
        return []
    documents: list[tuple[Path, Any]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".json", ".jsonl"}:
            continue
        try:
            if path.suffix.lower() == ".jsonl":
                value = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            else:
                value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        documents.append((path, value))
    return documents


def _mapping_candidates(value: Any) -> list[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, Mapping)]
    return []


def _candidate_sample_id(path: Path, payload: Mapping[str, Any]) -> str:
    for key in ("sample_id", "sample", "run_id"):
        value = _as_text(payload.get(key))
        if value:
            return value
    for key in ("sample_id", "sample", "run_id"):
        nested = payload.get("manifest")
        if isinstance(nested, Mapping):
            value = _as_text(nested.get(key))
            if value:
                return value
    return path.parent.name


def _extract_output(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Mapping):
        for key in _SAFE_TEXT_KEYS:
            text = _as_text(value.get(key))
            if text:
                return text
        response = value.get("response")
        if isinstance(response, str):
            return response.strip()
        choices = value.get("choices")
        if isinstance(choices, list) and choices:
            text = _extract_output(choices[0])
            if text:
                return text
        message = value.get("message")
        if isinstance(message, Mapping):
            text = _extract_output(message)
            if text:
                return text
        output = value.get("output")
        if output is not None and output is not value:
            return _extract_output(output)
    if isinstance(value, list):
        parts = [_extract_output(item) for item in value]
        return "\n".join(part for part in parts if part).strip()
    return ""


def _task_mapping(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    for key in ("task", "task_spec", "task_data"):
        task = payload.get(key)
        if isinstance(task, Mapping):
            return task
    return payload


def _payload_matches(sample_id: str, path: Path, payload: Any) -> bool:
    for candidate in _mapping_candidates(payload):
        candidate_id = _candidate_sample_id(path, candidate)
        if candidate_id == sample_id or sample_id in path.parts or path.stem == sample_id:
            return True
    return sample_id in path.parts or path.stem == sample_id


def _read_text_outputs(directory: Path) -> list[dict[str, str]]:
    if not directory.exists() or not directory.is_dir():
        return []
    outputs: list[dict[str, str]] = []
    patterns = ("output*", "response*", "final*", "*.txt", "*.md")
    paths: set[Path] = set()
    for pattern in patterns:
        paths.update(directory.glob(pattern))
    for path in sorted(paths):
        if not path.is_file() or path.suffix.lower() not in {".txt", ".md", ".out"}:
            continue
        try:
            text = path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            continue
        if text:
            outputs.append({"label": path.stem, "text": text})
    return outputs


def _artifact_sample(sample_id: str, category: str, artifact_root: Path, labels: Mapping[str, str]) -> ArtifactSample:
    result = ArtifactSample(sample_id=sample_id, category=category)
    documents = _json_documents(artifact_root)
    matches: list[tuple[Path, Mapping[str, Any]]] = []
    for path, payload in documents:
        for candidate in _mapping_candidates(payload):
            if _payload_matches(sample_id, path, candidate):
                matches.append((path, candidate))

    task: Mapping[str, Any] = {}
    output_candidates: list[dict[str, str]] = []
    for path, payload in matches:
        candidate_task = _task_mapping(payload)
        if not task or any(candidate_task.get(key) for key in ("title", "current_task", "input_material")):
            task = candidate_task
        condition = _as_text(payload.get("condition_id")) or _as_text(payload.get("condition"))
        model = _as_text(payload.get("model_id")) or _as_text(payload.get("model"))
        result.condition_key = f"{condition}|{model}" if condition or model else result.condition_key
        for key in ("outputs", "responses", "round_outputs"):
            items = payload.get(key)
            if isinstance(items, list):
                for index, item in enumerate(items, 1):
                    text = _extract_output(item)
                    if text:
                        output_candidates.append({"label": f"第 {index} 轮", "text": text})
        for key in _SAFE_TEXT_KEYS + ("response", "output"):
            text = _extract_output(payload.get(key))
            if text:
                output_candidates.append({"label": "模型输出", "text": text})
        nested_manifest = payload.get("manifest")
        if isinstance(nested_manifest, Mapping):
            condition = _as_text(nested_manifest.get("condition_id")) or condition
            model = _as_text(nested_manifest.get("model_id")) or model
            result.condition_key = f"{condition}|{model}" if condition or model else result.condition_key

    result.condition_label = labels.get(result.condition_key, "匿名条件 01")
    result.title = _as_text(task.get("title")) or f"样本 {sample_id}"
    result.current_task = _as_text(task.get("current_task")) or "暂无任务说明"
    result.input_material = _as_text(task.get("input_material")) or "暂无输入材料"
    result.long_term_rules = _as_strings(task.get("long_term_rules"))
    result.editable_bounds = _as_strings(task.get("editable_bounds"))
    result.checks = tuple(
        _as_text(item.get("description"))
        for item in (task.get("checks") or ())
        if isinstance(item, Mapping) and _as_text(item.get("description"))
    )

    sample_directory = artifact_root / sample_id
    output_candidates.extend(_read_text_outputs(sample_directory))
    if not output_candidates:
        output_candidates.append({"label": "模型输出", "text": "暂无模型输出，请检查 artifact_root 中的运行记录。"})
    # Preserve round order while avoiding duplicate copies from manifest and raw response files.
    seen: set[tuple[str, str]] = set()
    result.outputs = []
    for item in output_candidates:
        key = (item["label"], item["text"])
        if key not in seen:
            result.outputs.append(item)
            seen.add(key)
    return result


def _condition_labels(artifact_root: Path) -> dict[str, str]:
    keys: set[str] = set()
    for path, payload in _json_documents(artifact_root):
        for candidate in _mapping_candidates(payload):
            condition = _as_text(candidate.get("condition_id")) or _as_text(candidate.get("condition"))
            model = _as_text(candidate.get("model_id")) or _as_text(candidate.get("model"))
            nested = candidate.get("manifest")
            if isinstance(nested, Mapping):
                condition = condition or _as_text(nested.get("condition_id"))
                model = model or _as_text(nested.get("model_id"))
            if condition or model:
                keys.add(f"{condition}|{model}")
    return {key: f"匿名条件 {index:02d}" for index, key in enumerate(sorted(keys), 1)}


def _registered_samples(database: ScoringDatabase) -> list[tuple[str, str]]:
    with database._connect() as connection:  # The database intentionally has no read-model API.
        rows = connection.execute("SELECT sample_id, category FROM samples ORDER BY sample_id").fetchall()
    return [(str(row["sample_id"]), str(row["category"])) for row in rows]


def _parse_scores(form: Mapping[str, Any]) -> dict[str, int]:
    values: dict[str, int] = {}
    for dimension, key in zip(DIMENSIONS, DIMENSION_KEYS):
        raw = form.get(dimension)
        if raw is None:
            raw = form.get(key)
        if raw is None:
            raw = form.get(f"score_{DIMENSIONS.index(dimension)}")
        try:
            values[dimension] = int(raw)
        except (TypeError, ValueError):
            values[dimension] = 0
    return values


def _notes(form: Mapping[str, Any]) -> str:
    notes = _as_text(form.get("notes"))
    conflict = str(form.get("conflict", "")).lower() in {"1", "true", "yes", "on"}
    if conflict:
        notes = f"{_CONFLICT_PREFIX} {notes}".strip()
    return notes


async def _form_data(request: Request) -> dict[str, Any]:
    body = await request.body()
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return dict(payload) if isinstance(payload, Mapping) else {}
    parsed = urllib.parse.parse_qs(body.decode("utf-8"), keep_blank_values=True)
    return {key: values[-1] for key, values in parsed.items()}


def _rater_id(request: Request, value: str | None = None) -> str:
    candidate = value or request.query_params.get("rater_id") or request.cookies.get("rater_id") or _DEFAULT_RATER
    candidate = re.sub(r"[^\w.:-]+", "-", candidate.strip(), flags=re.UNICODE)
    return candidate[:120] or _DEFAULT_RATER


def _error(status_code: int, message: str) -> HTMLResponse:
    if message == "reference is unavailable until the initial rating is submitted":
        message = "请先提交初评分，提交后才能揭示参考结果。"
    elif message == "reference must be revealed before final rating":
        message = "请先打开参考结果页面，再提交复评分。"
    return HTMLResponse(
        f"<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>评分操作失败</title>"
        f"<body><main><h1>评分操作失败</h1><p>{message}</p><a href='/rating'>返回待评分列表</a></main></body></html>",
        status_code=status_code,
    )


def _template_context(request: Request, sample: ArtifactSample, rubric: Rubric, **extra: Any) -> dict[str, Any]:
    context = {
        "request": request,
        "sample": sample,
        "rubric": rubric,
        "dimensions": rubric.dimensions,
        "dimension_keys": DIMENSION_KEYS,
    }
    context.update(extra)
    return context


def create_app(db_path: str | Path, artifact_root: str | Path) -> FastAPI:
    """Create a self-contained local FastAPI rating application."""

    database = ScoringDatabase(db_path)
    artifact_path = Path(artifact_root)
    templates = Jinja2Templates(directory=str(_TEMPLATE_ROOT))
    app = FastAPI(title="本地盲评分平台", docs_url=None, redoc_url=None)
    app.state.database = database
    app.state.artifact_root = artifact_path
    app.state.templates = templates
    app.mount("/static", StaticFiles(directory=str(_STATIC_ROOT)), name="static")

    def sample_view(sample_id: str) -> tuple[ArtifactSample, Rubric]:
        registered = dict(_registered_samples(database))
        if sample_id not in registered:
            raise UnknownSampleError(f"unknown sample: {sample_id}")
        labels = _condition_labels(artifact_path)
        sample = _artifact_sample(sample_id, registered[sample_id], artifact_path, labels)
        return sample, get_rubric(registered[sample_id])

    @app.get("/rating", response_class=HTMLResponse)
    async def rating_index(request: Request, status: str = "all", conflict: bool = False, rater_id: str | None = None) -> HTMLResponse:
        rater = _rater_id(request, rater_id)
        entries: list[dict[str, Any]] = []
        for sample_id, category in _registered_samples(database):
            state = database.state(sample_id, rater)
            events = database.events(sample_id=sample_id, rater_id=rater)
            has_conflict = any(_CONFLICT_PREFIX in event.notes for event in events)
            if status == "pending" and state != "initial_pending":
                continue
            if status in {"reference", "reference_ready"} and state != "reference_ready":
                continue
            if status in {"complete", "final_complete"} and state != "final_complete":
                continue
            if conflict and not has_conflict:
                continue
            sample, _ = sample_view(sample_id)
            entries.append({"sample": sample, "state": state, "has_conflict": has_conflict})
        total = len(_registered_samples(database))
        complete = sum(database.state(sample_id, rater) == "final_complete" for sample_id, _ in _registered_samples(database))
        return templates.TemplateResponse(
            request=request,
            name="rating.html",
            context={
                "request": request,
                "index": True,
                "entries": entries,
                "status_filter": status,
                "conflict_filter": conflict,
                "rater_id": rater,
                "progress": {"complete": complete, "total": total},
            },
        )

    @app.get("/rating/{sample_id}", response_class=HTMLResponse)
    async def rating_page(request: Request, sample_id: str, rater_id: str | None = None, error: str | None = None) -> HTMLResponse:
        try:
            sample, rubric = sample_view(sample_id)
            rater = _rater_id(request, rater_id)
            state = database.state(sample_id, rater)
            events = database.events(sample_id=sample_id, rater_id=rater)
        except UnknownSampleError as exc:
            return _error(404, str(exc))
        return templates.TemplateResponse(
            request=request,
            name="rating.html",
            context=_template_context(
                request,
                sample,
                rubric,
                index=False,
                rater_id=rater,
                state=state,
                events=events,
                error=error,
            ),
        )

    @app.post("/rating/{sample_id}/initial", response_model=None)
    async def initial_rating(request: Request, sample_id: str, rater_id: str | None = None) -> RedirectResponse | HTMLResponse:
        form = await _form_data(request)
        rater = _rater_id(request, _as_text(form.get("rater_id")) or rater_id)
        try:
            sample, rubric = sample_view(sample_id)
            event = database.save_initial_rating(sample_id, rater, _parse_scores(form), _notes(form))
        except UnknownSampleError as exc:
            return _error(404, str(exc))
        except InvalidScoreError as exc:
            return RedirectResponse(
                url=f"/rating/{sample_id}?rater_id={urllib.parse.quote(rater)}&error={urllib.parse.quote(str(exc))}",
                status_code=303,
            )
        except ScoringStateError as exc:
            return _error(409, str(exc))
        response = RedirectResponse(
            url=f"/rating/{sample_id}/reveal?rater_id={urllib.parse.quote(event.rater_id)}",
            status_code=303,
        )
        response.set_cookie("rater_id", event.rater_id, httponly=True, samesite="lax")
        return response

    @app.get("/rating/{sample_id}/reveal", response_class=HTMLResponse)
    async def reveal_page(request: Request, sample_id: str, rater_id: str | None = None) -> HTMLResponse:
        rater = _rater_id(request, rater_id)
        try:
            sample, rubric = sample_view(sample_id)
            reference = database.reveal_reference(sample_id, rater)
            events = database.events(sample_id=sample_id, rater_id=rater)
        except UnknownSampleError as exc:
            return _error(404, str(exc))
        except ReferenceUnavailableError as exc:
            return _error(409, str(exc))
        return templates.TemplateResponse(
            request=request,
            name="reveal.html",
            context=_template_context(
                request,
                sample,
                rubric,
                rater_id=rater,
                reference=reference,
                events=events,
                state=database.state(sample_id, rater),
            ),
        )

    @app.post("/rating/{sample_id}/final", response_model=None)
    async def final_rating(request: Request, sample_id: str, rater_id: str | None = None) -> RedirectResponse | HTMLResponse:
        form = await _form_data(request)
        rater = _rater_id(request, _as_text(form.get("rater_id")) or rater_id)
        try:
            database.save_final_rating(sample_id, rater, _parse_scores(form), _notes(form))
        except UnknownSampleError as exc:
            return _error(404, str(exc))
        except InvalidScoreError as exc:
            return _error(400, str(exc))
        except ReferenceUnavailableError as exc:
            return _error(409, str(exc))
        except ScoringStateError as exc:
            return _error(409, str(exc))
        response = RedirectResponse(
            url=f"/rating/{sample_id}?rater_id={urllib.parse.quote(rater)}&saved=final",
            status_code=303,
        )
        response.set_cookie("rater_id", rater, httponly=True, samesite="lax")
        return response

    async def export_ratings(request: Request, format: str) -> FileResponse | HTMLResponse:
        if format not in {"csv", "json"}:
            return _error(400, "导出格式必须是 csv 或 json")
        destination = database.path.parent / "exports" / f"ratings.{format}"
        database.export_ratings(format, destination)  # type: ignore[arg-type]
        media_type = "text/csv; charset=utf-8" if format == "csv" else "application/json"
        return FileResponse(destination, media_type=media_type, filename=destination.name)

    app.add_api_route("/export/{format}", export_ratings, methods=["GET"], response_class=FileResponse, response_model=None)
    app.add_api_route("/export.{format}", export_ratings, methods=["GET"], response_class=FileResponse, response_model=None)
    return app


__all__ = ["create_app"]
