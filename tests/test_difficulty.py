from __future__ import annotations

from adaptive_constraints.difficulty import DifficultyResult, score_task_difficulty


def _task(
    *, material_length: int, constraints: int, steps: int, pressure: int
) -> dict[str, object]:
    rules = ["约束"] * constraints
    first = max(1, constraints // 4)
    second = max(1, constraints // 4)
    third = max(1, constraints // 4)
    fourth = max(1, constraints - first - second - third)
    current_task = "\n".join(f"{index}. 完成第{index}步。" for index in range(1, steps + 1))
    checks = [
        {"id": f"p{index}", "kind": "field", "description": f"压力条件：条件{index}"}
        for index in range(1, pressure + 1)
    ]
    return {
        "input_material": "材" * material_length,
        "long_term_rules": rules[:first],
        "editable_bounds": rules[first : first + second],
        "must_include": rules[first + second : first + second + third],
        "forbidden": rules[first + second + third : first + second + third + fourth],
        "current_task": current_task,
        "checks": checks,
    }


def test_returns_all_quantified_dimensions() -> None:
    result = score_task_difficulty(_task(material_length=181, constraints=7, steps=3, pressure=1))

    assert isinstance(result, DifficultyResult)
    assert result.material_length == 181
    assert result.constraint_count == 7
    assert result.step_count == 3
    assert result.pressure_count == 1
    assert result.score == 8
    assert result.level == "general"


def test_level_boundaries_are_stable() -> None:
    simple = score_task_difficulty(_task(material_length=180, constraints=6, steps=2, pressure=0))
    general = score_task_difficulty(_task(material_length=181, constraints=7, steps=3, pressure=0))
    difficult = score_task_difficulty(_task(material_length=421, constraints=11, steps=6, pressure=3))

    assert (simple.score, simple.level) == (4, "simple")
    assert (general.score, general.level) == (7, "general")
    assert (difficult.score, difficult.level) == (12, "difficult")


def test_task_spec_is_accepted() -> None:
    from adaptive_constraints.domain import TaskSpec

    payload = {
        "schema_version": "1.0",
        "id": "B99",
        "category": "basic",
        "title": "测试",
        "source": {"kind": "self_authored", "reference": "匿名"},
        "input_material": "短材料",
        "long_term_rules": ["保持准确"],
        "current_task": "1. 完成编辑。",
        "editable_bounds": ["不增加事实"],
        "must_include": ["标题"],
        "forbidden": ["个人信息"],
        "reference_draft": "参考稿",
        "checks": [],
        "difficulty": {
            "material_length": 3,
            "constraint_count": 4,
            "step_count": 1,
            "pressure_count": 0,
            "level": "simple",
        },
        "rounds": [
            {"number": 1, "kind": "initial", "instruction": "1. 完成编辑。"},
            {"number": 2, "kind": "revision", "instruction": "2. 修订文本。"},
            {"number": 3, "kind": "check", "instruction": "3. 检查文本。"},
        ],
        "repetitions": 3,
    }
    result = score_task_difficulty(TaskSpec.model_validate(payload))

    assert result.level == "simple"
