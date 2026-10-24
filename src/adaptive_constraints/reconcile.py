from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from .checks import CheckReport, CheckResult, CheckStatus
from .judge import ModelCheckReport

ReconciledStatus = Literal["passed", "failed", "undetermined", "needs_human_review"]


@dataclass(frozen=True, slots=True)
class ReconciledResult:
    id: str
    status: ReconciledStatus
    deterministic_status: CheckStatus
    model_status: CheckStatus
    evidence: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "deterministic_status": self.deterministic_status,
            "model_status": self.model_status,
            "evidence": list(self.evidence),
        }


@dataclass(frozen=True, slots=True)
class ReconciledReport:
    task_id: str
    status: ReconciledStatus
    results: tuple[ReconciledResult, ...]
    needs_human_review: bool

    @property
    def items(self) -> tuple[ReconciledResult, ...]:
        return self.results

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "needs_human_review": self.needs_human_review,
            "results": [result.to_dict() for result in self.results],
        }


def _overall(statuses: list[ReconciledStatus]) -> ReconciledStatus:
    if "needs_human_review" in statuses:
        return "needs_human_review"
    if "failed" in statuses:
        return "failed"
    if "undetermined" in statuses:
        return "undetermined"
    return "passed"


def reconcile_checks(deterministic: CheckReport, model: ModelCheckReport) -> ReconciledReport:
    """Conservatively merge deterministic and semantic judgments."""

    if deterministic.task_id != model.task_id:
        raise ValueError("deterministic and model reports must belong to the same task")
    review_all = model.needs_human_review
    results: list[ReconciledResult] = []
    for item in deterministic.results:
        conflict = item.status != model.status and item.status != "undetermined" and model.status != "undetermined"
        status: ReconciledStatus
        if review_all or conflict or item.status == "undetermined":
            status = "needs_human_review"
        else:
            status = item.status
        evidence = (*item.evidence, *model.evidence)
        results.append(ReconciledResult(item.id, status, item.status, model.status, evidence))
    statuses = [result.status for result in results]
    report_status = _overall(statuses)
    needs_review = review_all or report_status == "needs_human_review"
    if needs_review:
        report_status = "needs_human_review"
    return ReconciledReport(deterministic.task_id, report_status, tuple(results), needs_review)
