from adaptive_constraints.domain import TaskSpec
from adaptive_constraints.rounds import get_round_plan


def _task(category: str, count: int) -> TaskSpec:
    return TaskSpec(
        schema_version="1.0",
        id=f"{category.upper()}01",
        category=category,
        title="标题改写",
        source={"kind": "self_authored", "reference": "匿名材料"},
        input_material="材料事实：实验在春季进行。",
        long_term_rules=("使用正式、清晰的中文。", "不增加材料外事实。"),
        current_task="改写标题并保留原意。",
        editable_bounds=("允许调整措辞。",),
        must_include=("标题",),
        forbidden=("编造数据",),
        reference_draft="春季实验观察",
        checks=(),
        difficulty={
            "material_length": 1,
            "constraint_count": 2,
            "step_count": 1,
            "pressure_count": 0 if category == "basic" else 1,
            "level": "simple" if category == "basic" else "general",
        },
        rounds=tuple(
            {
                "number": number,
                "kind": "initial" if number == 1 else "revision" if number < count else "check",
                "instruction": f"执行固定脚本第 {number} 轮。",
            }
            for number in range(1, count + 1)
        ),
        repetitions=3,
    )


def test_basic_task_has_fixed_three_rounds_and_is_repeatable() -> None:
    task = _task("basic", 3)

    first = get_round_plan(task)
    second = get_round_plan(task)

    assert len(first) == 3
    assert tuple(item.number for item in first) == (1, 2, 3)
    assert first == second


def test_stress_task_has_fixed_nine_rounds_and_is_repeatable() -> None:
    task = _task("stress", 9)

    first = get_round_plan(task)
    second = get_round_plan(task)

    assert len(first) == 9
    assert tuple(item.number for item in first) == tuple(range(1, 10))
    assert first == second


def test_round_plan_does_not_expose_mutable_task_rounds() -> None:
    task = _task("basic", 3)
    plan = get_round_plan(task)
    plan[0].instruction = "被调用方修改"

    assert get_round_plan(task)[0].instruction == "执行固定脚本第 1 轮。"
