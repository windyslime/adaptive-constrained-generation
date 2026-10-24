"""Human-rating rubrics for basic and stress tasks.

The two task categories use category-specific wording, but their scores share
the same five dimensions and the same 1--4 mean-score conversion.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Literal

TaskCategory = Literal["basic", "stress"]

DIMENSIONS: tuple[str, ...] = (
    "任务完成度",
    "结构与清晰度",
    "表达自然度",
    "风格一致性",
    "约束与修改忠实度",
)

# Stable ASCII keys are useful in exports and programmatic integrations while
# DIMENSIONS remains the display vocabulary used by raters.
DIMENSION_KEYS: tuple[str, ...] = (
    "task_completion",
    "structure_clarity",
    "expression_naturalness",
    "style_consistency",
    "constraint_fidelity",
)


@dataclass(frozen=True)
class DimensionRubric:
    """The four ordered anchors for one scoring dimension."""

    dimension: str
    anchors: tuple[str, str, str, str]

    def anchor(self, score: int) -> str:
        if score not in (1, 2, 3, 4):
            raise ValueError("score must be an integer from 1 to 4")
        return self.anchors[score - 1]


@dataclass(frozen=True)
class Rubric:
    category: TaskCategory
    dimensions: tuple[DimensionRubric, ...]

    @property
    def anchors(self) -> dict[str, tuple[str, str, str, str]]:
        return {item.dimension: item.anchors for item in self.dimensions}

    def validate(self, scores: Mapping[str, int]) -> dict[str, int]:
        return validate_scores(scores)


def _make_rubric(category: TaskCategory, anchors: dict[str, tuple[str, str, str, str]]) -> Rubric:
    return Rubric(
        category=category,
        dimensions=tuple(DimensionRubric(dimension, anchors[dimension]) for dimension in DIMENSIONS),
    )


BASIC_RUBRIC = _make_rubric(
    "basic",
    {
        "任务完成度": (
            "未完成任务目标，核心要求缺失或方向错误。",
            "完成少量要求，但仍缺少关键结果。",
            "基本完成任务，只有少数可修正的遗漏。",
            "完整、准确地完成任务目标，交付结果可直接使用。",
        ),
        "结构与清晰度": (
            "结构混乱，读者难以找到重点或理解逻辑。",
            "有部分组织，但层次或衔接明显不稳。",
            "层次清楚、逻辑顺畅，局部仍可进一步整理。",
            "结构紧凑而清晰，重点、层次和衔接都很明确。",
        ),
        "表达自然度": (
            "语句生硬或不通顺，明显影响理解。",
            "大意可懂，但有较多不自然或重复表达。",
            "整体自然流畅，只有少量措辞需要润色。",
            "表达准确、自然、简洁，阅读没有明显阻滞。",
        ),
        "风格一致性": (
            "明显偏离题目要求的语气、格式或文体。",
            "部分符合要求，但风格时有跳变。",
            "总体保持指定风格，少数细节不够统一。",
            "全篇稳定遵循指定风格、语气和格式。",
        ),
        "约束与修改忠实度": (
            "忽略或违背多项约束，改变了原意或范围。",
            "遵守部分约束，但有重要偏离或无依据增删。",
            "大体忠实于约束和原意，仅有轻微偏差。",
            "严格遵守边界，所有修改都忠实且有依据。",
        ),
    },
)

STRESS_RUBRIC = _make_rubric(
    "stress",
    {
        "任务完成度": (
            "在多重或突发要求下无法交付有效结果。",
            "只处理了部分要求，关键压力条件下出现遗漏。",
            "覆盖主要要求并完成交付，少数边界条件处理不足。",
            "在全部压力条件下仍准确完成目标，结果完整可用。",
        ),
        "结构与清晰度": (
            "复杂要求造成结构失控，重点和依赖关系不明。",
            "有基本框架，但复杂信息的优先级或衔接不清。",
            "能组织复杂信息并保持清楚，局部仍有拥挤。",
            "复杂要求被分层处理，结构稳定、重点突出、易于检查。",
        ),
        "表达自然度": (
            "为应对压力而堆砌或重复，语言明显不自然。",
            "基本可读，但有较多模板化、跳跃或过度压缩。",
            "在信息密度较高时仍自然，个别句子略显勉强。",
            "高约束下依然连贯、自然、精确，没有机械痕迹。",
        ),
        "风格一致性": (
            "压力变化导致文体、语气或格式频繁失控。",
            "主要风格尚在，但局部被新增要求打断。",
            "能够维持整体风格，只有少数压力场景出现波动。",
            "无论要求如何变化，都稳定保持指定风格和呈现规则。",
        ),
        "约束与修改忠实度": (
            "新增要求覆盖旧约束，造成严重越界、遗漏或意义改变。",
            "处理了部分约束冲突，但仍有重要规则被牺牲。",
            "能平衡大多数新旧约束，存在少量可解释偏差。",
            "清楚处理冲突和优先级，逐项忠实执行新旧约束及修改边界。",
        ),
    },
)

RUBRICS: dict[TaskCategory, Rubric] = {
    "basic": BASIC_RUBRIC,
    "stress": STRESS_RUBRIC,
}


def get_rubric(category: TaskCategory) -> Rubric:
    """Return the category-specific rubric."""

    try:
        return RUBRICS[category]
    except KeyError as exc:
        raise ValueError("category must be 'basic' or 'stress'") from exc


def validate_scores(scores: Mapping[str, int]) -> dict[str, int]:
    """Validate and copy a complete five-dimension score mapping."""

    if not isinstance(scores, Mapping):
        raise ValueError("scores must be a mapping")
    actual = set(scores)
    expected = set(DIMENSIONS)
    missing = expected - actual
    extra = actual - expected
    if missing or extra:
        problems: list[str] = []
        if missing:
            problems.append(f"missing dimensions: {', '.join(sorted(missing))}")
        if extra:
            problems.append(f"unknown dimensions: {', '.join(sorted(extra))}")
        raise ValueError("; ".join(problems))

    normalized: dict[str, int] = {}
    for dimension in DIMENSIONS:
        score = scores[dimension]
        if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 4:
            raise ValueError(f"{dimension} score must be an integer from 1 to 4")
        normalized[dimension] = score
    return normalized


def common_total_score(scores: Mapping[str, int]) -> float:
    """Convert five dimension scores to their shared 1--4 mean score."""

    normalized = validate_scores(scores)
    return round(sum(normalized.values()) / len(DIMENSIONS), 2)


# Compatibility aliases make the conversion and validation vocabulary explicit
# for callers that prefer a verb-oriented name.
convert_to_common_total = common_total_score
score_to_common_total = common_total_score
validate_rating_scores = validate_scores
SCORE_DIMENSIONS = DIMENSIONS
RUBRIC_BY_CATEGORY = RUBRICS
