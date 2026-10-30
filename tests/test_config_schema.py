import json
from pathlib import Path

import pytest

from adaptive_constraints.config import ConfigurationError, load_experiment_config, load_task


def _experiment_config() -> dict:
    return {
        "schema_version": "1.0",
        "conditions": ["C1", "C2", "C3", "C4"],
        "models": [
            {
                "id": "model_a",
                "name": "test-model-a",
                "platform": "deepseek",
                "temperature": 0.7,
                "max_output_tokens": 1200,
                "seeds": [101, 102, 103],
            },
        ],
        "judge_model": {
            "id": "judge",
            "name": "test-judge",
            "platform": "deepseek",
            "temperature": 0.0,
            "max_output_tokens": 800,
            "seeds": [301],
        },
        "rounds": {"basic": 3, "stress": 9},
        "repetitions": {"simple": 3, "general": 5, "difficult": 7},
    }


def _task_config() -> dict:
    return {
        "schema_version": "1.0",
        "id": "B01",
        "category": "basic",
        "title": "标题改写",
        "source": {"kind": "self_authored", "reference": "匿名材料"},
        "input_material": "一段匿名的研究说明。",
        "long_term_rules": ["使用正式、清晰的中文"],
        "current_task": "改写标题并保留原意。",
        "editable_bounds": ["允许调整措辞，不增加新事实。"],
        "must_include": ["标题"],
        "forbidden": ["编造数据"],
        "reference_draft": "一种更清晰的标题",
        "checks": [],
        "difficulty": {
            "material_length": 1,
            "constraint_count": 1,
            "step_count": 1,
            "pressure_count": 0,
            "level": "simple",
        },
        "rounds": [
            {"number": 1, "kind": "initial", "instruction": "完成初始任务。"},
            {"number": 2, "kind": "revision", "instruction": "进行一次修改。"},
            {"number": 3, "kind": "check", "instruction": "检查并修订。"},
        ],
        "repetitions": 3,
    }


def _write_json(path: Path, value: dict) -> Path:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def test_loads_valid_experiment_config_and_task(tmp_path: Path) -> None:
    experiment = _write_json(tmp_path / "experiment.json", _experiment_config())
    task = _write_json(tmp_path / "task.json", _task_config())

    loaded_experiment = load_experiment_config(experiment)
    loaded_task = load_task(task)

    assert loaded_experiment.conditions == ("C1", "C2", "C3", "C4")
    assert loaded_experiment.models[0].seeds == (101, 102, 103)
    assert loaded_task.id == "B01"
    assert loaded_task.round_count == 3


def test_rejects_missing_models(tmp_path: Path) -> None:
    config = _experiment_config()
    config["models"] = []

    with pytest.raises(ConfigurationError, match="exactly one tested model"):
        load_experiment_config(_write_json(tmp_path / "experiment.json", config))


def test_rejects_two_tested_models(tmp_path: Path) -> None:
    config = _experiment_config()
    config["models"].append(
        {
            "id": "model_extra",
            "name": "test-model-extra",
            "platform": "deepseek",
            "temperature": 0.7,
            "max_output_tokens": 1200,
            "seeds": [201, 202, 203],
        }
    )

    with pytest.raises(ConfigurationError, match="exactly one tested model"):
        load_experiment_config(_write_json(tmp_path / "experiment.json", config))


def test_rejects_empty_seed_list(tmp_path: Path) -> None:
    config = _experiment_config()
    config["models"][0]["seeds"] = []

    with pytest.raises(ConfigurationError, match="seeds"):
        load_experiment_config(_write_json(tmp_path / "experiment.json", config))


def test_rejects_invalid_workflow_id(tmp_path: Path) -> None:
    config = _experiment_config()
    config["conditions"] = ["C1", "C2", "C3", "C5"]

    with pytest.raises(ConfigurationError, match="workflow condition"):
        load_experiment_config(_write_json(tmp_path / "experiment.json", config))


def test_rejects_invalid_task_round_count(tmp_path: Path) -> None:
    task = _task_config()
    task["rounds"] = task["rounds"][:2]

    with pytest.raises(ConfigurationError, match="exactly 3 rounds"):
        load_task(_write_json(tmp_path / "task.json", task))
