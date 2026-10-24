"""Sample-level outcome metrics.

The analysis pipeline deliberately keeps the raw outcomes separate.  This
module only derives metrics from a run manifest, reconciled checks and human
ratings; it does not collapse them into a single score.  The implementation is
permissive about input containers so that it can consume both the typed domain
objects used by the runner and JSON/CSV records used by the analysis script.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from math import isfinite
from collections.abc import Iterable, Mapping, Sequence
from typing import Any


_PASS = "passed"
_FAIL = "failed"
_UNKNOWN = {"undetermined", "needs_human_review", "unknown", "pending", None}
_FORBIDDEN_KINDS = {
    "forbidden",
    "prohibited",
    "forbidden_item",
    "forbidden_rule",
    "forbidden_constraint",
    "disallowed",
    "禁用",
    "禁用项",
}
_FACT_KINDS = {
    "fact",
    "fact_overreach",
    "fact_overreach_rule",
    "factuality",
    "hallucination",
    "boundary",
    "事实",
    "事实越界",
}
_FIELD_KINDS = {
    "field",
    "required_field",
    "missing_field",
    "key_field_missing",
    "key_field",
    "关键字段",
    "字段",
}


def _value(value: object, key: str, default: Any = None) -> Any:
    """Read a field from mappings, dataclasses and pydantic-like objects."""

    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


def _number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return result if isfinite(result) else None


def _int(value: object) -> int | None:
    result = _number(value)
    if result is None or int(result) != result:
        return None
    return int(result)


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _clean_kind(value: object) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def _status(value: object) -> str | None:
    result = str(value).strip().lower() if value is not None else None
    return result or None


def _round_number(value: object) -> int | None:
    if isinstance(value, Mapping):
        for key in ("round_number", "round", "number"):
            result = _int(value.get(key))
            if result is not None:
                return result
    else:
        for key in ("round_number", "round", "number"):
            result = _int(getattr(value, key, None))
            if result is not None:
                return result
    return None


def _items(report: object) -> list[object]:
    """Extract check items from a report or a JSON-compatible mapping."""

    if isinstance(report, Mapping):
        for key in ("results", "items", "checks"):
            candidate = report.get(key)
            if isinstance(candidate, Sequence) and not isinstance(candidate, (str, bytes)):
                return list(candidate)
        # A single check item is also accepted as a convenient fixture shape.
        if "status" in report:
            return [report]
    for key in ("results", "items", "checks"):
        candidate = getattr(report, key, None)
        if isinstance(candidate, Sequence) and not isinstance(candidate, (str, bytes)):
            return list(candidate)
    return []


def _round_reports(checks: object) -> list[tuple[int | None, object]]:
    """Return ``(round_number, report)`` pairs, retaining report boundaries."""

    candidates: object = None
    if isinstance(checks, Mapping):
        candidates = checks.get("rounds")
    else:
        candidates = getattr(checks, "rounds", None)
    if isinstance(candidates, Mapping):
        result: list[tuple[int | None, object]] = []
        for key, item in candidates.items():
            number = _round_number(item)
            result.append((number if number is not None else _int(key), item))
        return result
    if isinstance(candidates, Sequence) and not isinstance(candidates, (str, bytes)):
        return [(_round_number(item), item) for item in candidates]
    if isinstance(checks, Sequence) and not isinstance(checks, (str, bytes, Mapping)):
        values = list(checks)
        # A bare list of check results is a common JSON fixture shape; it is
        # one report rather than one round per result.
        if values and all(_value(item, "status", None) is not None for item in values) and not any(
            any(_value(item, key, None) is not None for key in ("results", "items", "checks", "rounds"))
            for item in values
        ):
            return [(None, {"results": values})]
        return [(_round_number(item), item) for item in values]
    return [(_round_number(checks), checks)]


def _deduplicate_rounds(reports: list[tuple[int | None, object]]) -> list[tuple[int | None, object]]:
    """Keep the last report for a repeated round number.

    Append-only run artifacts can contain a retry or a repeated check record.
    Treating that record as an additional experimental round would bias both
    the aggregate rate and the stability estimate.  The last record is the
    final state for that round and is therefore the deterministic choice.
    """

    if not reports:
        return []
    positions: dict[int, int] = {}
    result: list[tuple[int | None, object]] = []
    for round_number, report in reports:
        if round_number is not None and round_number in positions:
            result[positions[round_number]] = (round_number, report)
        else:
            if round_number is not None:
                positions[round_number] = len(result)
            result.append((round_number, report))
    # Round order is part of the stability definition.  Artifact discovery
    # may return files lexicographically rather than numerically (e.g. 10
    # before 2), so numbered rounds are ordered explicitly.
    if all(number is not None for number, _ in result):
        result.sort(key=lambda pair: pair[0] or 0)
    return result


def _kind(item: object) -> str:
    kind = _value(item, "kind", "")
    if kind:
        cleaned = _clean_kind(kind)
        if cleaned in _FORBIDDEN_KINDS or "forbidden" in cleaned or "prohibited" in cleaned or "禁用" in cleaned:
            return "forbidden"
        if cleaned in _FACT_KINDS or "fact" in cleaned or "factual" in cleaned or "越界" in cleaned or "事实" in cleaned:
            return "fact_overreach"
        if cleaned in _FIELD_KINDS or "field" in cleaned or "字段" in cleaned:
            return "field"
        return cleaned
    # ReconciledResult does not currently carry kind.  Fixture records often
    # encode it in the rule id, so use conservative textual fallbacks.
    identifier = str(_value(item, "id", "")).lower()
    description = str(_value(item, "description", "")).lower()
    label = f"{identifier} {description}"
    if any(term in label for term in ("forbidden", "prohibited", "禁用")):
        return "forbidden"
    if any(term in label for term in ("fact", "factual", "越界", "事实")):
        return "fact_overreach"
    if any(term in label for term in ("field", "字段")):
        return "field"
    return ""


def _check_metrics(items: Iterable[object]) -> dict[str, float | int | None]:
    items = list(items)
    known = [item for item in items if _status(_value(item, "status")) in {_PASS, _FAIL}]
    passed = sum(_status(_value(item, "status")) == _PASS for item in known)
    forbidden = [item for item in items if _kind(item) in _FORBIDDEN_KINDS]
    forbidden_known = [item for item in forbidden if _status(_value(item, "status")) in {_PASS, _FAIL}]
    facts = [item for item in items if _kind(item) in _FACT_KINDS]
    facts_known = [item for item in facts if _status(_value(item, "status")) in {_PASS, _FAIL}]
    fields = [item for item in items if _kind(item) in _FIELD_KINDS]
    fields_known = [item for item in fields if _status(_value(item, "status")) in {_PASS, _FAIL}]
    return {
        "hard_rule_adherence_rate": _rate(passed, len(known)),
        "forbidden_error_rate": _rate(sum(_status(_value(item, "status")) == _FAIL for item in forbidden_known), len(forbidden_known)),
        "fact_overreach_rate": _rate(sum(_status(_value(item, "status")) == _FAIL for item in facts_known), len(facts_known)),
        "key_field_missing_rate": _rate(sum(_status(_value(item, "status")) == _FAIL for item in fields_known), len(fields_known)),
        "check_count": len(known),
        "passed_check_count": passed,
    }


def _metadata_values(value: object) -> dict[str, Any]:
    """Collect common cost/timing fields from nested run records."""

    result: dict[str, Any] = {}
    if isinstance(value, Mapping):
        for key, item in value.items():
            result[str(key).lower()] = item
        for key in ("request_parameters", "metadata", "usage", "response", "metrics", "cost"):
            nested = value.get(key)
            if isinstance(nested, Mapping):
                result.update(_metadata_values(nested))
    else:
        for key in (
            "rework_count", "rework", "retry_count", "token_count", "tokens", "total_tokens",
            "response_time_ms", "elapsed_ms", "latency_ms", "response_time", "check_time_ms",
            "check_elapsed_ms", "check_duration_ms", "check_time",
        ):
            item = getattr(value, key, None)
            if item is not None:
                result[key] = item
        for key in ("request_parameters", "usage", "metadata", "metrics"):
            nested = getattr(value, key, None)
            if isinstance(nested, Mapping):
                result.update(_metadata_values(nested))
    return result


def _first_number(records: Iterable[Mapping[str, Any]], keys: Sequence[str]) -> float | None:
    for record in records:
        for key in keys:
            value = _number(record.get(key))
            if value is not None:
                return value
    return None


def _token_value(values: Mapping[str, Any]) -> float | None:
    explicit = _first_number([values], ("token_count", "total_tokens", "tokens"))
    if explicit is not None:
        return explicit
    # OpenAI-compatible responses normally expose total_tokens, while a few
    # gateways only return prompt/completion (or input/output) components.
    prompt = _first_number([values], ("prompt_tokens", "input_tokens"))
    completion = _first_number([values], ("completion_tokens", "output_tokens"))
    if prompt is not None or completion is not None:
        return (prompt or 0.0) + (completion or 0.0)
    return None


@dataclass(frozen=True, slots=True)
class RoundMetrics:
    """Metrics calculated for one unique round of a sample."""

    round_number: int | None
    hard_rule_adherence_rate: float | None
    forbidden_error_rate: float | None = None
    fact_overreach_rate: float | None = None
    key_field_missing_rate: float | None = None
    check_count: int = 0
    passed_check_count: int = 0

    @property
    def hard_rule_rate(self) -> float | None:
        return self.hard_rule_adherence_rate

    @property
    def rule_adherence_rate(self) -> float | None:
        return self.hard_rule_adherence_rate

    @property
    def hard_rule_compliance_rate(self) -> float | None:
        return self.hard_rule_adherence_rate

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class SampleMetrics:
    """Independent primary and auxiliary metrics for one run/sample."""

    task_id: str
    model_id: str
    condition_id: str
    round_number: int | None
    hard_rule_adherence_rate: float | None
    common_total_score: float | None
    multi_round_stability: float | None
    forbidden_error_rate: float | None = None
    fact_overreach_rate: float | None = None
    key_field_missing_rate: float | None = None
    rework_count: float | None = None
    token_count: float | None = None
    response_time_ms: float | None = None
    check_time_ms: float | None = None
    rounds: tuple[RoundMetrics, ...] = field(default_factory=tuple)
    duplicate_round_numbers: tuple[int, ...] = field(default_factory=tuple)
    rating_count: int = 0

    @property
    def hard_rule_rate(self) -> float | None:
        return self.hard_rule_adherence_rate

    @property
    def rule_adherence_rate(self) -> float | None:
        return self.hard_rule_adherence_rate

    @property
    def hard_rule_compliance_rate(self) -> float | None:
        return self.hard_rule_adherence_rate

    @property
    def quality_score(self) -> float | None:
        return self.common_total_score

    @property
    def common_score(self) -> float | None:
        return self.common_total_score

    @property
    def human_quality_score(self) -> float | None:
        return self.common_total_score

    @property
    def stability(self) -> float | None:
        return self.multi_round_stability

    @property
    def stability_change(self) -> float | None:
        return self.multi_round_stability

    @property
    def multi_round_stability_rate(self) -> float | None:
        return self.multi_round_stability

    @property
    def tokens(self) -> float | None:
        return self.token_count

    @property
    def total_tokens(self) -> float | None:
        return self.token_count

    @property
    def response_time(self) -> float | None:
        return self.response_time_ms

    @property
    def latency_ms(self) -> float | None:
        return self.response_time_ms

    @property
    def check_time(self) -> float | None:
        return self.check_time_ms

    @property
    def check_duration_ms(self) -> float | None:
        return self.check_time_ms

    @property
    def stability_drop(self) -> float | None:
        if self.multi_round_stability is None:
            return None
        return max(0.0, -self.multi_round_stability)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["rounds"] = [item.to_dict() for item in self.rounds]
        return payload

    def to_row(self) -> dict[str, Any]:
        """Return a flat row suitable for a DataFrame or CSV export."""

        payload = self.to_dict()
        payload.pop("rounds", None)
        payload["duplicate_round_numbers"] = list(self.duplicate_round_numbers)
        return payload

    def round_rows(self) -> list[dict[str, Any]]:
        """Return one flat row per round while retaining run identifiers."""

        rows: list[dict[str, Any]] = []
        for item in self.rounds:
            row = {
                "task_id": self.task_id,
                "model_id": self.model_id,
                "condition_id": self.condition_id,
                "round_number": item.round_number,
                "hard_rule_adherence_rate": item.hard_rule_adherence_rate,
                "forbidden_error_rate": item.forbidden_error_rate,
                "fact_overreach_rate": item.fact_overreach_rate,
                "key_field_missing_rate": item.key_field_missing_rate,
                "check_count": item.check_count,
                "passed_check_count": item.passed_check_count,
            }
            rows.append(row)
        return rows

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]


def _ratings_score(ratings: Iterable[object]) -> tuple[float | None, int]:
    records = list(ratings)
    # A final rating is the post-reference score.  Use it when present; this
    # avoids counting the blind initial score twice.  With only initial scores
    # (e.g. a partial fixture), retaining those scores is more informative.
    final = [item for item in records if str(_value(item, "phase", _value(item, "stage", ""))).lower() == "final"]
    selected = final or records
    scores: list[float] = []
    for item in selected:
        score = _number(_value(item, "common_score", _value(item, "total_score", _value(item, "score"))))
        if score is not None and 1 <= score <= 4:
            scores.append(score)
    return (round(sum(scores) / len(scores), 2) if scores else None, len(scores))


def compute_sample_metrics(run_manifest: object, checks: object, ratings: list[object] | None = None) -> SampleMetrics:
    """Compute primary and auxiliary metrics for one task/run.

    ``checks`` may be a :class:`ReconciledReport`, a list of reports, or a
    mapping containing ``rounds``.  Unknown/undetermined checks are excluded
    from rate denominators and produce ``None`` when no determinate item is
    available.  Repeated round numbers retain the last report.
    """

    manifest_values = _metadata_values(run_manifest)
    task_id = str(_value(run_manifest, "task_id", _value(run_manifest, "sample_id", "")) or "")
    model_id = str(_value(run_manifest, "model_id", "") or "")
    condition_id = str(_value(run_manifest, "condition_id", "") or "")

    raw_reports = _round_reports(checks)
    seen_numbers = [number for number, _ in raw_reports if number is not None]
    duplicate_numbers = tuple(sorted({number for number in seen_numbers if seen_numbers.count(number) > 1}))
    reports = _deduplicate_rounds(raw_reports)
    round_metrics: list[RoundMetrics] = []
    all_items: list[object] = []
    for number, report in reports:
        values = _check_metrics(_items(report))
        all_items.extend(_items(report))
        round_metrics.append(RoundMetrics(number, values["hard_rule_adherence_rate"], values["forbidden_error_rate"], values["fact_overreach_rate"], values["key_field_missing_rate"], int(values["check_count"] or 0), int(values["passed_check_count"] or 0)))
    aggregate = _check_metrics(all_items)

    explicit_checks = _metadata_values(checks)
    # Explicit rates from exported records take precedence over inferred rates.
    for key in ("hard_rule_adherence_rate", "forbidden_error_rate", "fact_overreach_rate", "key_field_missing_rate"):
        value = _number(explicit_checks.get(key))
        if value is not None:
            aggregate[key] = value

    rates = [item.hard_rule_adherence_rate for item in round_metrics if item.hard_rule_adherence_rate is not None]
    stability = rates[-1] - rates[0] if len(rates) >= 2 else None
    common_score, rating_count = _ratings_score(ratings or [])

    # Cost fields can be supplied at sample level or per report.  Usage and
    # elapsed values from distinct rounds are additive; explicit sample-level
    # values win when present.
    report_values = [_metadata_values(report) for _, report in reports]
    token_count = _token_value(manifest_values)
    if token_count is None:
        token_count = _token_value(explicit_checks)
    if token_count is None:
        token_values = [_token_value(values) for values in report_values]
        token_count = sum(item for item in token_values if item is not None) or None
    response_ms = _first_number([manifest_values, explicit_checks], ("response_time_ms", "elapsed_ms", "latency_ms", "response_time"))
    if response_ms is None:
        response_values = [_first_number([values], ("response_time_ms", "elapsed_ms", "latency_ms", "response_time")) for values in report_values]
        response_ms = sum(item for item in response_values if item is not None) or None
    check_ms = _first_number([manifest_values, explicit_checks], ("check_time_ms", "check_elapsed_ms", "check_duration_ms", "check_time"))
    if check_ms is None:
        check_values = [_first_number([values], ("check_time_ms", "check_elapsed_ms", "check_duration_ms", "check_time")) for values in report_values]
        check_ms = sum(item for item in check_values if item is not None) or None
    rework = _first_number([manifest_values, explicit_checks], ("rework_count", "rework", "retry_count"))

    round_number = round_metrics[0].round_number if len(round_metrics) == 1 else None
    return SampleMetrics(
        task_id=task_id,
        model_id=model_id,
        condition_id=condition_id,
        round_number=round_number,
        hard_rule_adherence_rate=aggregate["hard_rule_adherence_rate"],
        common_total_score=common_score,
        multi_round_stability=stability,
        forbidden_error_rate=aggregate["forbidden_error_rate"],
        fact_overreach_rate=aggregate["fact_overreach_rate"],
        key_field_missing_rate=aggregate["key_field_missing_rate"],
        rework_count=rework,
        token_count=token_count,
        response_time_ms=response_ms,
        check_time_ms=check_ms,
        rounds=tuple(round_metrics),
        duplicate_round_numbers=duplicate_numbers,
        rating_count=rating_count,
    )


SampleMetric = SampleMetrics

__all__ = ["RoundMetrics", "SampleMetrics", "SampleMetric", "compute_sample_metrics"]
