import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from adaptive_constraints.rubric import DIMENSIONS
from adaptive_constraints.scoring_db import ScoringDatabase
from adaptive_constraints.webapp import create_app


def _scores(value: int = 3) -> dict[str, int]:
    return {dimension: value for dimension in DIMENSIONS}


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "ratings.sqlite3"
    artifacts = tmp_path / "runs"
    artifacts.mkdir()
    sample_id = "fixture-01"
    ScoringDatabase(db_path).register_sample(
        sample_id,
        category="basic",
        reference_draft="专家参考稿：保留真实参考结果。",
        must_include=("参考必备内容",),
        forbidden=("参考禁止事项",),
    )
    (artifacts / "manifest.json").write_text(
        json.dumps(
            {
                "sample_id": sample_id,
                "task": {
                    "title": "匿名公告任务",
                    "current_task": "请整理公告，保持事实准确。",
                    "input_material": "公开输入材料。",
                    "must_include": ["参考必备内容"],
                    "forbidden": ["参考禁止事项"],
                },
                "condition_id": "C4",
                "model_id": "secret-model-name",
                "output_text": "匿名条件下的候选输出。",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return TestClient(create_app(db_path, artifacts))


def _form(value: int = 3, **extra: str) -> dict[str, str]:
    return {**{dimension: str(value) for dimension in DIMENSIONS}, **extra}


def test_initial_page_hides_reference_material_and_real_condition_names(client: TestClient) -> None:
    response = client.get("/rating/fixture-01?rater_id=rater-a")
    assert response.status_code == 200
    assert "匿名公告任务" in response.text
    assert "匿名条件" in response.text
    assert "secret-model-name" not in response.text
    assert "专家参考稿" not in response.text
    assert "参考必备内容" not in response.text
    assert "参考禁止事项" not in response.text


def test_reveal_is_denied_before_initial_submission(client: TestClient) -> None:
    response = client.get("/rating/fixture-01/reveal?rater_id=rater-a")
    assert response.status_code == 409
    assert "初评分" in response.text


def test_initial_submission_unlocks_reference_and_final_submission(client: TestClient) -> None:
    initial = client.post("/rating/fixture-01/initial?rater_id=rater-a", data=_form(2), follow_redirects=False)
    assert initial.status_code == 303
    assert initial.headers["location"].endswith("/rating/fixture-01/reveal?rater_id=rater-a")

    reveal = client.get("/rating/fixture-01/reveal?rater_id=rater-a")
    assert reveal.status_code == 200
    assert "专家参考稿：保留真实参考结果。" in reveal.text
    assert "参考必备内容" in reveal.text
    assert "参考禁止事项" in reveal.text

    final = client.post("/rating/fixture-01/final?rater_id=rater-a", data=_form(4), follow_redirects=False)
    assert final.status_code == 303
    database = client.app.state.database
    assert [event.phase for event in database.events("fixture-01", "rater-a")] == ["initial", "final"]


def test_invalid_scores_are_rejected(client: TestClient) -> None:
    invalid = _form(5)
    response = client.post("/rating/fixture-01/initial?rater_id=rater-a", data=invalid, follow_redirects=False)
    assert response.status_code == 303
    assert "score" in response.headers["location"] or "分数" in response.headers["location"]
    assert client.app.state.database.events("fixture-01", "rater-a") == []


def test_pending_filter_and_exports_are_available(client: TestClient) -> None:
    index = client.get("/rating?rater_id=rater-a&status=pending")
    assert index.status_code == 200
    assert "fixture-01" in index.text
    csv_response = client.get("/export/csv")
    assert csv_response.status_code == 200
    assert "sample_id" in csv_response.text
    json_response = client.get("/export/json")
    assert json_response.status_code == 200
    assert json.loads(json_response.text) == []
