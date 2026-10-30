"""Validate the experiment task corpus against schema and study contracts."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

try:
    from jsonschema import Draft202012Validator
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal runtimes
    Draft202012Validator = None  # type: ignore[assignment,misc]

from .config import ConfigurationError
from .difficulty import score_task_difficulty
from .domain import TaskSpec


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORPUS = PROJECT_ROOT / "data" / "tasks"
DEFAULT_SCHEMA = PROJECT_ROOT / "configs" / "schemas" / "task.schema.json"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigurationError(f"cannot read task file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"invalid JSON in task file: {path}") from exc
    if not isinstance(value, dict):
        raise ConfigurationError(f"task file must contain an object: {path}")
    return value


def _validate_schema(payload: dict[str, Any], path: Path, schema_path: Path) -> None:
    if Draft202012Validator is None:
        return
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(payload), key=lambda error: error.path)
    if errors:
        details = "; ".join(error.message for error in errors)
        raise ConfigurationError(f"{path}: {details}")


_META_PLACEHOLDER = re.compile(r"^(?:长期规则|可编辑边界|必须保留|禁止事项)\s*\d+\s*[：:]")


def _validate_check_values(task: TaskSpec, path: Path) -> None:
    """Reject template placeholders and checks without a literal value."""

    fields = {
        "long_term_rules": task.long_term_rules,
        "editable_bounds": task.editable_bounds,
        "must_include": task.must_include,
        "forbidden": task.forbidden,
    }
    for name, values in fields.items():
        for value in values:
            if _META_PLACEHOLDER.match(str(value).strip()):
                raise ConfigurationError(f"{path}: {name} contains a template placeholder: {value!r}")
    for rule in task.checks:
        value = rule.value
        if isinstance(value, str) and _META_PLACEHOLDER.match(value.strip()):
            raise ConfigurationError(f"{path}: check {rule.id} contains a template placeholder")
        if rule.kind in {"contains", "forbidden", "field"} and value is None:
            raise ConfigurationError(f"{path}: check {rule.id} requires an explicit value")


def _validate_task_file(path: Path, schema_path: Path) -> TaskSpec:
    payload = _read_json(path)
    _validate_schema(payload, path, schema_path)
    try:
        task = TaskSpec.model_validate(payload)
    except ValidationError as exc:
        raise ConfigurationError(f"{path}: {exc}") from exc
    _validate_check_values(task, path)
    scored = score_task_difficulty(payload)
    if task.difficulty.model_dump() != {
        "material_length": scored.material_length,
        "constraint_count": scored.constraint_count,
        "step_count": scored.step_count,
        "pressure_count": scored.pressure_count,
        "level": scored.level,
    }:
        raise ConfigurationError(f"{path}: difficulty metadata does not match score_task_difficulty")
    expected_repetitions = {"simple": 3, "general": 5, "difficult": 7}[scored.level]
    if task.repetitions != expected_repetitions:
        raise ConfigurationError(f"{path}: repetitions do not match difficulty level")
    return task


def validate_task(path: Path, schema_path: Path = DEFAULT_SCHEMA) -> TaskSpec:
    """Validate one task file against the JSON schema and domain contract."""

    return _validate_task_file(path, schema_path)


def task_paths(corpus_root: Path = DEFAULT_CORPUS) -> tuple[Path, ...]:
    """Return task JSON files in deterministic category and ID order."""

    return tuple(sorted((*corpus_root.glob("basic/*.json"), *corpus_root.glob("stress/*.json"))))


def validate_corpus(
    corpus_root: Path = DEFAULT_CORPUS,
    schema_path: Path = DEFAULT_SCHEMA,
) -> tuple[TaskSpec, ...]:
    """Validate all task files and the corpus index, returning parsed tasks."""

    index_path = corpus_root / "index.json"
    index = _read_json(index_path)
    entries = index.get("tasks")
    if not isinstance(entries, list):
        raise ConfigurationError(f"{index_path}: tasks must be a list")
    if index.get("task_count") != 20:
        raise ConfigurationError(f"{index_path}: task_count must be 20")
    if index.get("category_counts") != {"basic": 10, "stress": 10}:
        raise ConfigurationError(f"{index_path}: category_counts must be basic=10 and stress=10")

    paths = task_paths(corpus_root)
    if len(paths) != 20:
        raise ConfigurationError(f"expected 20 task files, found {len(paths)}")
    tasks = tuple(_validate_task_file(path, schema_path) for path in paths)
    ids = [task.id for task in tasks]
    if len(set(ids)) != len(ids):
        raise ConfigurationError("task IDs must be unique")
    if {task.category for task in tasks} != {"basic", "stress"}:
        raise ConfigurationError("corpus must contain basic and stress tasks")
    if sum(task.category == "basic" for task in tasks) != 10:
        raise ConfigurationError("corpus must contain exactly 10 basic tasks")
    if sum(task.category == "stress" for task in tasks) != 10:
        raise ConfigurationError("corpus must contain exactly 10 stress tasks")

    expected_index = {
        (task.id, task.category, f"{task.category}/{task.id}.json", task.difficulty.level, task.round_count, task.repetitions)
        for task in tasks
    }
    actual_index = {
        (
            str(entry.get("id")),
            str(entry.get("category")),
            str(entry.get("path")),
            str(entry.get("difficulty")),
            int(entry.get("rounds", -1)),
            int(entry.get("repetitions", -1)),
        )
        for entry in entries
        if isinstance(entry, dict)
    }
    if len(entries) != len(expected_index) or len(actual_index) != len(entries) or actual_index != expected_index:
        raise ConfigurationError(f"{index_path}: index entries do not match task files")
    return tasks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", nargs="?", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    args = parser.parse_args()
    tasks = validate_corpus(args.corpus, args.schema)
    print(f"validated {len(tasks)} tasks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
