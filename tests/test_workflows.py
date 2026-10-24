from adaptive_constraints.domain import TaskSpec
from adaptive_constraints.workflows import compile_messages


def _task(category: str, count: int) -> TaskSpec:
    return TaskSpec(
        schema_version="1.0",
        id=f"{category.upper()}01",
        category=category,
        title="春季实验标题改写",
        source={"kind": "self_authored", "reference": "匿名实验材料 v1"},
        input_material="材料事实：实验在春季进行；样本数量为 12。",
        long_term_rules=("使用正式、清晰的中文。", "不增加材料外事实。"),
        current_task="改写标题，保留实验季节和样本数量，不改变原意。",
        editable_bounds=("允许调整标题措辞。", "不得改变事实或增加段落。"),
        must_include=("实验季节", "样本数量"),
        forbidden=("编造数据", "使用夸张语气"),
        reference_draft="春季实验样本观察",
        checks=(
            {
                "id": "contains-season",
                "kind": "contains",
                "description": "保留实验季节",
                "value": "春季",
            },
            {
                "id": "contains-count",
                "kind": "contains",
                "description": "保留样本数量",
                "value": "12",
            },
        ),
        difficulty={
            "material_length": 2,
            "constraint_count": 4,
            "step_count": 1,
            "pressure_count": 0 if category == "basic" else 2,
            "level": "simple" if category == "basic" else "difficult",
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


def _snapshot(task: TaskSpec, condition: str, round_number: int) -> list[dict[str, str]]:
    return [dict(message) for message in compile_messages(task, condition, round_number, [])]


_BASIC_FACTS_SNAPSHOT = """[任务事实与输出边界]
任务标识：BASIC01
任务标题：春季实验标题改写
材料来源：self_authored / 匿名实验材料 v1
输入材料：
材料事实：实验在春季进行；样本数量为 12。
当前任务：
改写标题，保留实验季节和样本数量，不改变原意。
输出限制：
可调整范围：
- 允许调整标题措辞。
- 不得改变事实或增加段落。
必须包含：
- 实验季节
- 样本数量
禁止事项：
- 编造数据
- 使用夸张语气
检查项：
- contains-season（contains）：保留实验季节；值=春季
- contains-count（contains）：保留样本数量；值=12"""

_STRESS_FACTS_SNAPSHOT = _BASIC_FACTS_SNAPSHOT.replace("BASIC01", "STRESS01")
_BASIC_FACT_VALUES = (
    "BASIC01",
    "春季实验标题改写",
    "self_authored",
    "匿名实验材料 v1",
    "材料事实：实验在春季进行；样本数量为 12。",
    "改写标题，保留实验季节和样本数量，不改变原意。",
    "允许调整标题措辞。",
    "不得改变事实或增加段落。",
    "实验季节",
    "样本数量",
    "编造数据",
    "使用夸张语气",
)


def _facts_snapshot(category: str) -> str:
    return _BASIC_FACTS_SNAPSHOT if category == "basic" else _STRESS_FACTS_SNAPSHOT


def test_basic_snapshot_keeps_facts_task_and_limits_identical() -> None:
    task = _task("basic", 3)
    messages = {
        condition: _snapshot(task, condition, 1)
        for condition in ("C1", "C2", "C3", "C4")
    }

    for condition, condition_messages in messages.items():
        text = "\n".join(message["content"] for message in condition_messages)
        if condition == "C4":
            for value in _BASIC_FACT_VALUES:
                assert value in text
        else:
            assert _facts_snapshot("basic") in text
        assert task.input_material in text
        assert task.current_task in text
        for limit in (*task.editable_bounds, *task.must_include, *task.forbidden):
            assert limit in text

    assert len({message["content"] for message in messages["C1"]}) == len(messages["C1"])
    assert messages["C1"] != messages["C3"]
    assert messages["C3"] != messages["C4"]


def test_stress_snapshot_is_deterministic_and_c2_grows_only_by_fixed_script() -> None:
    task = _task("stress", 9)
    first = compile_messages(task, "C2", 7, [])
    second = compile_messages(task, "C2", 7, [])

    assert first == second
    text = "\n".join(message.content for message in first)
    assert _STRESS_FACTS_SNAPSHOT in text
    assert task.input_material in text
    assert task.current_task in text
    assert "固定脚本阶段 第 1 轮" in text
    assert "执行固定脚本第 1 轮。" in text
    assert "固定脚本阶段 第 6 轮" in text
    for limit in (*task.editable_bounds, *task.must_include, *task.forbidden):
        assert limit in text


def test_structured_snapshot_declares_separate_specification_fields() -> None:
    task = _task("basic", 3)
    text = "\n".join(message.content for message in compile_messages(task, "C4", 1, []))

    for field in (
        '"long_term_rules"',
        '"exceptions"',
        '"examples"',
        '"current_task"',
        '"editable_bounds"',
        '"checks"',
        '"change_log"',
    ):
        assert field in text


def test_fact_snapshot_is_identical_across_conditions() -> None:
    task = _task("stress", 9)
    expected_values = tuple(
        value.replace("BASIC01", "STRESS01") for value in _BASIC_FACT_VALUES
    )
    for condition in ("C1", "C2", "C3", "C4"):
        text = "\n".join(
            message.content for message in compile_messages(task, condition, 1, [])
        )
        for value in expected_values:
            assert value in text


def test_history_is_preserved_by_every_multi_round_condition() -> None:
    task = _task("basic", 3)
    history = [{"role": "assistant", "content": "上一轮固定脚本输出。"}]

    for condition in ("C1", "C2", "C3", "C4"):
        text = "\n".join(
            message.content for message in compile_messages(task, condition, 2, history)
        )
        assert history[0]["content"] in text
