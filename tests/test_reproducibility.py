from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from adaptive_constraints.reproducibility import (
    ReproducibilityError,
    verify_artifact_integrity,
    verify_experiment_inputs,
    verify_matrix_completeness,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs" / "experiment.json"
TASK_INDEX = ROOT / "data" / "tasks" / "index.json"
TIMESTAMP = "2026-10-25T00:00:00+00:00"
_CONFIG_MODEL = json.loads(CONFIG.read_text(encoding="utf-8"))["models"][0]
MODEL_ID = str(_CONFIG_MODEL["id"])
MODEL_NAME = str(_CONFIG_MODEL["name"])
MODEL_PLATFORM = str(_CONFIG_MODEL["platform"])


def _config_hash(path: Path = CONFIG) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest_record(config_hash: str | None = None, **overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "run_id": "B01-C4-model_a-r1-test",
        "task_id": "B01",
        "condition_id": "C4",
        "model_id": MODEL_ID,
        "config_id": MODEL_ID,
        "model": MODEL_NAME,
        "platform": MODEL_PLATFORM,
        "repetition": 1,
        "difficulty": "simple",
        "round_count": 3,
        "status": "completed",
        "config_sha256": config_hash,
        "request_parameters": {
            "temperature": 0.7,
            "max_output_tokens": 8192,
            "seed": 101,
        },
    }
    record.update(overrides)
    return record


def _write_manifest(path: Path, record: dict[str, object]) -> Path:
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _write_run(run_root: Path, *, response_rounds: tuple[int, ...] = (1, 2, 3), response_text: str = "完成") -> Path:
    run_dir = run_root / "B01-C4-model_a-r1-test"
    run_dir.mkdir(parents=True)
    record = _manifest_record(_config_hash())
    (run_dir / "manifest.json").write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    for number in range(1, 4):
        request = {
            "run_id": record["run_id"],
            "round": number,
            "config_id": MODEL_ID,
            "model_id": MODEL_ID,
            "model": MODEL_NAME,
            "platform": MODEL_PLATFORM,
            "temperature": 0.7,
            "max_output_tokens": 8192,
            "seed": 101,
            "timestamp": TIMESTAMP,
            "messages": [],
            "config_sha256": _config_hash(),
        }
        (run_dir / f"round-{number:02d}.request.json").write_text(json.dumps(request), encoding="utf-8")
        if number in response_rounds:
            response = {
                "run_id": record["run_id"],
                "round": number,
                "config_id": MODEL_ID,
                "model_id": MODEL_ID,
                "model": MODEL_NAME,
                "platform": MODEL_PLATFORM,
                "temperature": 0.7,
                "max_output_tokens": 8192,
                "seed": 101,
                "timestamp": TIMESTAMP,
                "text": response_text,
                "error": None,
                "config_sha256": _config_hash(),
            }
            (run_dir / f"round-{number:02d}.response.json").write_text(json.dumps(response), encoding="utf-8")
    return run_dir


def test_valid_inputs_and_artifacts_are_verified_without_model_calls(tmp_path: Path) -> None:
    run_root = tmp_path / "runs"
    run_dir = _write_run(run_root)
    input_report = verify_experiment_inputs(CONFIG, TASK_INDEX, run_dir)
    assert input_report.ok
    artifact_report = verify_artifact_integrity(run_root)
    assert artifact_report.ok
    assert artifact_report.checked_rounds == 3


def test_missing_response_is_rejected(tmp_path: Path) -> None:
    run_root = tmp_path / "runs"
    _write_run(run_root, response_rounds=(1, 3))
    with pytest.raises(ReproducibilityError, match="missing response"):
        verify_artifact_integrity(run_root)


def test_wrong_task_count_is_rejected(tmp_path: Path) -> None:
    index = json.loads(TASK_INDEX.read_text(encoding="utf-8"))
    index["task_count"] = 19
    index_path = tmp_path / "index.json"
    index_path.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    manifest = _write_manifest(tmp_path / "manifest.json", _manifest_record(_config_hash()))
    with pytest.raises(ReproducibilityError, match="task_count must be 20"):
        verify_experiment_inputs(CONFIG, index_path, manifest)


def test_api_key_leakage_is_rejected(tmp_path: Path) -> None:
    run_root = tmp_path / "runs"
    _write_run(run_root, response_text="Authorization: Bearer " + "sk-" + "test-key-1234")
    with pytest.raises(ReproducibilityError, match="secret"):
        verify_artifact_integrity(run_root)


def test_config_hash_mismatch_is_rejected(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path / "manifest.json", _manifest_record("0" * 64))
    with pytest.raises(ReproducibilityError, match="config hash mismatch"):
        verify_experiment_inputs(CONFIG, TASK_INDEX, manifest)


def test_missing_run_directory_is_rejected(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path / "manifest.json", _manifest_record(_config_hash()))
    with pytest.raises(ReproducibilityError, match="run directory is missing"):
        verify_experiment_inputs(CONFIG, TASK_INDEX, manifest)


def test_corrupted_run_directory_is_rejected(tmp_path: Path) -> None:
    run_root = tmp_path / "runs"
    run_dir = _write_run(run_root)
    (run_dir / "round-02.response.json").write_text("{not-json", encoding="utf-8")
    with pytest.raises(ReproducibilityError, match="invalid JSON"):
        verify_artifact_integrity(run_root)


def test_matrix_completeness_rejects_missing_cells(tmp_path: Path) -> None:
    run_root = tmp_path / "runs"
    run_root.mkdir()
    _write_manifest(run_root / "manifest.json", _manifest_record(_config_hash()))
    with pytest.raises(ReproducibilityError, match="missing 455 matrix cells"):
        verify_matrix_completeness(run_root, CONFIG, TASK_INDEX)


def test_matrix_completeness_rejects_duplicate_cells(tmp_path: Path) -> None:
    run_root = tmp_path / "runs"
    run_root.mkdir()
    first = _manifest_record(_config_hash())
    second = dict(first, run_id="B01-C4-model_a-r1-duplicate")
    (run_root / "manifest.json").write_text(
        json.dumps(first, ensure_ascii=False) + "\n" + json.dumps(second, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ReproducibilityError, match="duplicate matrix cell"):
        verify_matrix_completeness(run_root, CONFIG, TASK_INDEX)
