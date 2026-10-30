from __future__ import annotations

import json
from pathlib import Path

import pytest

from adaptive_constraints.config import ConfigurationError
from adaptive_constraints.validate_corpus import validate_corpus, validate_task


ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "tasks"


def test_corpus_has_expected_quantity_categories_and_unique_ids() -> None:
    tasks = validate_corpus()

    assert len(tasks) == 20
    assert sum(task.category == "basic" for task in tasks) == 10
    assert sum(task.category == "stress" for task in tasks) == 10
    assert len({task.id for task in tasks}) == 20


def test_rounds_and_repetitions_follow_study_contract() -> None:
    tasks = validate_corpus()

    for task in tasks:
        assert task.round_count == (3 if task.category == "basic" else 9)
        assert task.repetitions == {"simple": 3, "general": 5, "difficult": 7}[task.difficulty.level]


def test_missing_required_field_is_rejected(tmp_path: Path) -> None:
    source = CORPUS / "basic" / "B01.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    del payload["title"]
    broken = tmp_path / "missing-title.json"
    broken.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ConfigurationError, match="title"):
        validate_task(broken)


def test_invalid_round_count_is_rejected(tmp_path: Path) -> None:
    source = CORPUS / "basic" / "B01.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["rounds"] = payload["rounds"][:2]
    broken = tmp_path / "wrong-round-count.json"
    broken.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ConfigurationError, match="exactly 3 rounds"):
        validate_task(broken)


def test_template_placeholder_is_rejected(tmp_path: Path) -> None:
    source = CORPUS / "basic" / "B01.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["must_include"] = ["必须保留1：保持信息准确且表述可核对。"]
    broken = tmp_path / "placeholder.json"
    broken.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ConfigurationError, match="template placeholder"):
        validate_task(broken)


def test_term_check_without_value_is_rejected(tmp_path: Path) -> None:
    source = CORPUS / "basic" / "B01.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    for check in payload["checks"]:
        if check["kind"] == "contains":
            check["value"] = None
    broken = tmp_path / "missing-check-value.json"
    broken.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ConfigurationError, match="requires an explicit value"):
        validate_task(broken)
