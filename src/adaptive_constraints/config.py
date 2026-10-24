from __future__ import annotations

import json
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from .domain import ExperimentConfig, TaskSpec

T = TypeVar("T")


class ConfigurationError(ValueError):
    """Raised when an experiment or task file violates its public contract."""


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigurationError(f"cannot read configuration file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"invalid JSON in configuration file: {path}") from exc


def _validate(model_type: type[T], path: Path) -> T:
    try:
        return model_type.model_validate(_read_json(path))
    except ValidationError as exc:
        messages = "; ".join(_format_error(error) for error in exc.errors())
        raise ConfigurationError(messages) from exc


def _format_error(error: dict[str, object]) -> str:
    location = tuple(error.get("loc", ()))
    message = str(error.get("msg", "invalid configuration"))
    if "seeds" in location:
        return "model seeds must contain at least one seed"
    if "conditions" in location:
        return "workflow condition IDs must be C1, C2, C3, or C4"
    return message


def load_experiment_config(path: Path) -> ExperimentConfig:
    return _validate(ExperimentConfig, path)


def load_task(path: Path) -> TaskSpec:
    return _validate(TaskSpec, path)
