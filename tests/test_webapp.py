import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from adaptive_constraints import webapp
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


def _complete_two_raters(client: TestClient) -> None:
    for rater in ("rater-a", "rater-b"):
        initial = client.post(
            f"/rating/fixture-01/initial?rater_id={rater}", data=_form(3), follow_redirects=False
        )
        assert initial.status_code == 303
        assert client.get(f"/rating/fixture-01/reveal?rater_id={rater}").status_code == 200
        final = client.post(
            f"/rating/fixture-01/final?rater_id={rater}", data=_form(4), follow_redirects=False
        )
        assert final.status_code == 303


def test_default_export_stays_deidentified_but_raters_export_enables_kappa(client: TestClient) -> None:
    _complete_two_raters(client)

    deidentified = client.get("/export/csv")
    assert deidentified.status_code == 200
    assert "rater_id" not in deidentified.text.splitlines()[0]
    assert "rater_id" not in deidentified.text

    with_raters = client.get("/export/csv?raters=1")
    assert with_raters.status_code == 200
    header = with_raters.text.splitlines()[0]
    assert header.split(",")[:2] == ["sample_id", "rater_id"]
    assert "rater-a" in with_raters.text and "rater-b" in with_raters.text

    json_with_raters = client.get("/export/json?raters=1")
    assert json_with_raters.status_code == 200
    payload = json.loads(json_with_raters.text)
    assert {item["rater_id"] for item in payload} == {"rater-a", "rater-b"}
    assert len(payload) == 4

    # The two exports must not collide on disk.
    assert 'filename="ratings_with_raters.csv"' in with_raters.headers["content-disposition"]
    assert 'filename="ratings.csv"' in deidentified.headers["content-disposition"]


def test_artifacts_are_parsed_once_and_refresh_on_request(tmp_path: Path) -> None:
    webapp.clear_artifact_cache()
    root = tmp_path / "runs"
    root.mkdir()
    (root / "a.json").write_text(json.dumps({"sample_id": "a"}), encoding="utf-8")

    assert len(webapp._json_documents(root)) == 1
    (root / "b.json").write_text(json.dumps({"sample_id": "b"}), encoding="utf-8")

    # Artifacts are read-only during a session: the cached parse is reused.
    assert len(webapp._json_documents(root)) == 1

    webapp.clear_artifact_cache()
    assert len(webapp._json_documents(root)) == 2


def test_root_redirects_to_the_rating_list(client: TestClient) -> None:
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/rating"

    with_query = client.get("/?rater_id=rater-a&status=pending", follow_redirects=False)
    assert with_query.headers["location"] == "/rating?rater_id=rater-a&status=pending"


def test_empty_database_explains_itself(client: TestClient, tmp_path: Path) -> None:
    empty = tmp_path / "empty.sqlite3"
    client_empty = TestClient(create_app(empty, tmp_path / "runs"))
    page = client_empty.get("/rating")
    assert page.status_code == 200
    assert "还没有注册任何样本" in page.text


def test_preflight_explains_a_missing_artifact_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = tmp_path / "project"
    (project / "results" / "formal" / "runs").mkdir(parents=True)
    monkeypatch.chdir(project)

    errors, notes = webapp.preflight(project / "db.sqlite3", Path("results/runs"))
    assert any("artifact 目录不存在" in error for error in errors)
    assert any("results/formal/runs" in error for error in errors)
    assert any("不存在" in note for note in notes)


def test_preflight_reports_sample_and_artifact_counts(tmp_path: Path) -> None:
    db_path = tmp_path / "ratings.sqlite3"
    artifacts = tmp_path / "runs"
    artifacts.mkdir()
    ScoringDatabase(db_path).register_sample("s1", category="basic", reference_draft="参考")
    (artifacts / "s1.json").write_text(json.dumps({"sample_id": "s1"}), encoding="utf-8")

    errors, notes = webapp.preflight(db_path, artifacts)
    assert errors == []
    assert any("样本：1 个" in note for note in notes)
    assert any("产物：1 个" in note for note in notes)


def test_preflight_flags_an_empty_database(tmp_path: Path) -> None:
    artifacts = tmp_path / "runs"
    artifacts.mkdir()
    (artifacts / "s1.json").write_text(json.dumps({"sample_id": "s1"}), encoding="utf-8")

    errors, notes = webapp.preflight(tmp_path / "new.sqlite3", artifacts)
    assert errors == []
    assert any("列表会是空的" in note for note in notes)


def test_match_index_keeps_path_and_stem_lookups(tmp_path: Path) -> None:
    webapp.clear_artifact_cache()
    root = tmp_path / "runs"
    by_path = root / "task-04" / "sample-x"
    by_path.mkdir(parents=True)
    (by_path / "run.json").write_text(json.dumps({"output_text": "来自目录名"}), encoding="utf-8")
    (root / "stem-sample-y.json").write_text(json.dumps({"output_text": "来自文件名"}), encoding="utf-8")
    (root / "listed.jsonl").write_text(
        json.dumps({"sample_id": "sample-z", "output_text": "来自字段"}), encoding="utf-8"
    )

    index = webapp._document_matches(root)
    assert [path.name for path, _ in index["sample-x"]] == ["run.json"]
    assert [path.name for path, _ in index["stem-sample-y"]] == ["stem-sample-y.json"]
    assert [path.name for path, _ in index["sample-z"]] == ["listed.jsonl"]


def test_index_page_does_not_reparse_artifacts_per_sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    webapp.clear_artifact_cache()
    db_path = tmp_path / "ratings.sqlite3"
    artifacts = tmp_path / "runs"
    artifacts.mkdir()
    database = ScoringDatabase(db_path)
    for index in range(5):
        sample_id = f"sample-{index}"
        database.register_sample(sample_id, category="basic", reference_draft="参考", must_include=("目标",))
        (artifacts / f"{sample_id}.json").write_text(
            json.dumps(
                {
                    "sample_id": sample_id,
                    "task": {"title": f"任务 {index}", "current_task": "改写", "input_material": "材料"},
                    "output_text": "输出",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    parsed: list[Path] = []
    original = webapp._parse_documents

    def counting(root: Path):
        parsed.append(root)
        return original(root)

    monkeypatch.setattr(webapp, "_parse_documents", counting)
    client = TestClient(create_app(db_path, artifacts))
    assert client.get("/rating").status_code == 200
    first = len(parsed)
    assert client.get("/rating").status_code == 200
    for index in range(5):
        assert client.get(f"/rating/sample-{index}").status_code == 200

    # One parse for the first render; every later render reuses it.
    assert first == 1
    assert len(parsed) == first
