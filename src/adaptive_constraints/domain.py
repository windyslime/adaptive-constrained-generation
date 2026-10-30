from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

WorkflowCondition = Literal["C1", "C2", "C3", "C4"]
TaskCategory = Literal["basic", "stress"]
DifficultyLevel = Literal["simple", "general", "difficult"]
RoundKind = Literal["initial", "structure", "revision", "terminology", "rule_change", "check"]
CheckKind = Literal["contains", "forbidden", "length", "heading", "format", "source", "field"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ModelSpec(StrictModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    platform: Literal["deepseek", "siliconflow"]
    temperature: float = Field(ge=0, le=2)
    max_output_tokens: int = Field(gt=0)
    seeds: tuple[int, ...] = Field(min_length=1)


class RoundConfig(StrictModel):
    basic: Literal[3]
    stress: Literal[9]


class RepetitionConfig(StrictModel):
    simple: Literal[3]
    general: Literal[5]
    difficult: Literal[7]


class ExperimentConfig(StrictModel):
    schema_version: str = Field(min_length=1)
    conditions: tuple[WorkflowCondition, ...]
    models: tuple[ModelSpec, ...]
    judge_model: ModelSpec
    rounds: RoundConfig
    repetitions: RepetitionConfig

    @model_validator(mode="after")
    def validate_experiment_shape(self) -> "ExperimentConfig":
        if len(self.conditions) != 4 or set(self.conditions) != {"C1", "C2", "C3", "C4"}:
            raise ValueError("workflow conditions must contain exactly C1, C2, C3, and C4")
        if len(self.models) != 1:
            raise ValueError("exactly one tested model is required")
        if self.judge_model.id in {model.id for model in self.models}:
            raise ValueError("judge model must be distinct from tested models")
        return self


class SourceSpec(StrictModel):
    kind: Literal["public", "self_authored"]
    reference: str = Field(min_length=1)


class DifficultySpec(StrictModel):
    material_length: int = Field(ge=0)
    constraint_count: int = Field(ge=0)
    step_count: int = Field(ge=0)
    pressure_count: int = Field(ge=0)
    level: DifficultyLevel


class RoundSpec(StrictModel):
    number: int = Field(ge=1, le=9)
    kind: RoundKind
    instruction: str = Field(min_length=1)


class CheckRule(StrictModel):
    id: str = Field(min_length=1)
    kind: CheckKind
    description: str = Field(min_length=1)
    value: str | int | list[str] | None = None


class TaskSpec(StrictModel):
    schema_version: str = Field(min_length=1)
    id: str = Field(min_length=1)
    category: TaskCategory
    title: str = Field(min_length=1)
    source: SourceSpec
    input_material: str = Field(min_length=1)
    long_term_rules: tuple[str, ...] = Field(min_length=1)
    current_task: str = Field(min_length=1)
    editable_bounds: tuple[str, ...] = Field(min_length=1)
    must_include: tuple[str, ...] = Field(min_length=1)
    forbidden: tuple[str, ...] = Field(min_length=1)
    reference_draft: str = Field(min_length=1)
    checks: tuple[CheckRule, ...]
    difficulty: DifficultySpec
    rounds: tuple[RoundSpec, ...]
    repetitions: Literal[3, 5, 7]

    @model_validator(mode="after")
    def validate_rounds(self) -> "TaskSpec":
        expected = 3 if self.category == "basic" else 9
        if len(self.rounds) != expected:
            raise ValueError(f"{self.category} tasks require exactly {expected} rounds")
        numbers = tuple(round_spec.number for round_spec in self.rounds)
        if numbers != tuple(range(1, expected + 1)):
            raise ValueError("round numbers must be consecutive and start at 1")
        return self

    @property
    def round_count(self) -> int:
        return len(self.rounds)


class RunManifest(StrictModel):
    run_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    condition_id: WorkflowCondition
    model_id: str = Field(min_length=1)
    config_id: str | None = None
    model: str | None = None
    platform: str | None = None
    repetition: int = Field(ge=1)
    difficulty: DifficultyLevel
    round_count: Literal[3, 9]
    status: Literal["planned", "running", "completed", "failed"]
    created_at: datetime
    config_sha256: str | None = None
    request_parameters: dict[str, object]
