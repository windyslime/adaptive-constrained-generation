import csv
import json
from pathlib import Path

import pytest

from adaptive_constraints.rubric import BASIC_RUBRIC, DIMENSIONS, STRESS_RUBRIC, common_total_score
from adaptive_constraints.scoring_db import (
    InvalidScoreError,
    ReferenceUnavailableError,
    ScoringDatabase,
    ScoringStateError,
)


def _scores(value: int = 3) -> dict[str, int]:
    return {dimension: value for dimension in DIMENSIONS}


@pytest.fixture
def database(tmp_path: Path) -> ScoringDatabase:
    database = ScoringDatabase(tmp_path / "ratings.sqlite3")
    database.register_sample(
        "sample-1",
        category="basic",
        reference_draft="专家参考稿",
        must_include=("目标", "结论"),
        forbidden=("编造",),
    )
    return database


def test_rubric_has_distinct_category_anchors_and_common_score() -> None:
    assert STRESS_RUBRIC.category == "stress"
    assert BASIC_RUBRIC.anchors["任务完成度"] != STRESS_RUBRIC.anchors["任务完成度"]
    assert all(len(item.anchors) == 4 for item in BASIC_RUBRIC.dimensions)
    assert all(len(item.anchors) == 4 for item in STRESS_RUBRIC.dimensions)
    assert common_total_score(_scores(1)) == 1.0
    assert common_total_score(_scores(4)) == 4.0


def test_invalid_scores_are_rejected(database: ScoringDatabase) -> None:
    invalid = _scores()
    invalid[DIMENSIONS[0]] = 5
    with pytest.raises(InvalidScoreError):
        database.save_initial_rating("sample-1", "rater-a", invalid, "")

    incomplete = _scores()
    incomplete.pop(DIMENSIONS[-1])
    with pytest.raises(InvalidScoreError):
        database.save_initial_rating("sample-1", "rater-a", incomplete, "")


def test_reference_cannot_be_revealed_before_initial_rating(database: ScoringDatabase) -> None:
    with pytest.raises(ReferenceUnavailableError):
        database.reveal_reference("sample-1", "rater-a")
    assert database.audit_events("sample-1", "rater-a")[-1]["action"] == "reference_reveal_denied"


def test_initial_rating_unlocks_reference_without_exposing_it_beforehand(database: ScoringDatabase) -> None:
    initial = database.save_initial_rating("sample-1", "rater-a", _scores(), "初看")
    assert initial.phase == "initial"
    bundle = database.reveal_reference("sample-1", "rater-a")
    assert bundle.reference_draft == "专家参考稿"
    assert bundle.must_include == ("目标", "结论")
    assert bundle.forbidden == ("编造",)


def test_final_rating_requires_reveal_and_preserves_both_events(database: ScoringDatabase) -> None:
    database.save_initial_rating("sample-1", "rater-a", _scores(2), "初评")
    with pytest.raises(ReferenceUnavailableError):
        database.save_final_rating("sample-1", "rater-a", _scores(4), "未揭示")
    database.reveal_reference("sample-1", "rater-a")
    final = database.save_final_rating("sample-1", "rater-a", _scores(4), "复评")

    assert final.phase == "final"
    assert [event.phase for event in database.events("sample-1", "rater-a")] == ["initial", "final"]
    assert database.state("sample-1", "rater-a") == "final_complete"
    with pytest.raises(ScoringStateError):
        database.save_initial_rating("sample-1", "rater-a", _scores(1), "覆盖")


def test_raters_have_independent_state(database: ScoringDatabase) -> None:
    database.save_initial_rating("sample-1", "rater-a", _scores(), "A")
    assert database.state("sample-1", "rater-a") == "reference_ready"
    assert database.state("sample-1", "rater-b") == "initial_pending"
    with pytest.raises(ReferenceUnavailableError):
        database.reveal_reference("sample-1", "rater-b")


def test_export_writes_deidentified_csv_and_json(database: ScoringDatabase, tmp_path: Path) -> None:
    database.save_initial_rating("sample-1", "rater-a", _scores(2), "初评")
    database.reveal_reference("sample-1", "rater-a")
    database.save_final_rating("sample-1", "rater-a", _scores(3), "复评")

    csv_path = database.export_ratings("csv", tmp_path / "ratings.csv")
    with csv_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2
    assert rows[0]["sample_id"] == "sample-1"
    assert rows[0]["phase"] == "initial"
    assert "rater_id" not in rows[0]

    json_path = database.export_ratings("json", tmp_path / "ratings.json")
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert [item["phase"] for item in payload] == ["initial", "final"]
    assert all("rater_id" not in item for item in payload)


def test_export_with_raters_keeps_the_pairing_needed_for_kappa(
    database: ScoringDatabase, tmp_path: Path
) -> None:
    for rater in ("rater-a", "rater-b"):
        database.save_initial_rating("sample-1", rater, _scores(2), f"{rater} 初评")
        database.reveal_reference("sample-1", rater)
        database.save_final_rating("sample-1", rater, _scores(3), f"{rater} 复评")

    csv_path = database.export_ratings("csv", tmp_path / "by_rater.csv", include_rater=True)
    with csv_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert list(rows[0])[0] == "sample_id"
    assert list(rows[0])[1] == "rater_id"
    assert {row["rater_id"] for row in rows} == {"rater-a", "rater-b"}
    assert len({(row["sample_id"], row["rater_id"], row["phase"]) for row in rows}) == 4
    assert all(row["common_score"] for row in rows)

    json_path = database.export_ratings("json", tmp_path / "by_rater.json", include_rater=True)
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert {item["rater_id"] for item in payload} == {"rater-a", "rater-b"}
    assert all(isinstance(item["scores"], dict) for item in payload)


def test_deidentified_export_is_unaffected_by_the_rater_switch(
    database: ScoringDatabase, tmp_path: Path
) -> None:
    database.save_initial_rating("sample-1", "rater-a", _scores(2), "初评")
    database.reveal_reference("sample-1", "rater-a")
    database.save_final_rating("sample-1", "rater-a", _scores(3), "复评")

    plain = database.export_ratings("csv", tmp_path / "plain.csv")
    explicit = database.export_ratings("csv", tmp_path / "explicit.csv", include_rater=False)
    assert plain.read_text(encoding="utf-8") == explicit.read_text(encoding="utf-8")
    assert "rater_id" not in plain.read_text(encoding="utf-8")
