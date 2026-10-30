"""Offline checks for experiment inputs and saved run artifacts.

The verifier deliberately operates on files only.  It never imports the model
client and therefore cannot make a model request while checking a study.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import ConfigurationError, load_experiment_config, load_task
from .difficulty import score_task_difficulty

__all__ = [
    "ReproducibilityError",
    "VerificationReport",
    "sha256_file",
    "verify_artifact_integrity",
    "verify_experiment_inputs",
    "verify_matrix_completeness",
]


class ReproducibilityError(ValueError):
    """Raised when a formal experiment cannot be verified offline."""

    def __init__(self, message: str, issues: tuple[str, ...] = ()) -> None:
        self.issues = issues or (message,)
        super().__init__(message)


@dataclass(frozen=True)
class VerificationReport(Mapping[str, object]):
    """Summary returned by a successful verification."""

    scope: str
    checked_files: int = 0
    checked_runs: int = 0
    checked_rounds: int = 0
    config_sha256: str | None = None
    issues: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.issues

    def __bool__(self) -> bool:
        return self.ok

    def __iter__(self) -> Iterator[str]:
        return iter(self.to_dict())

    def __len__(self) -> int:
        return len(self.to_dict())

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def to_dict(self) -> dict[str, object]:
        return {
            "scope": self.scope,
            "ok": self.ok,
            "checked_files": self.checked_files,
            "checked_runs": self.checked_runs,
            "checked_rounds": self.checked_rounds,
            "config_sha256": self.config_sha256,
            "issues": list(self.issues),
            "warnings": list(self.warnings),
        }


_EXPECTED_CATEGORIES = {"basic": 10, "stress": 10}
_EXPECTED_REPETITIONS = {"simple": 3, "general": 5, "difficult": 7}
_SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "access_token",
    "authorization",
    "secret",
    "password",
    "private_key",
}
_HASH_KEYS = ("config_sha256", "config_hash", "config_hash_sha256")
_SECRET_PATTERNS = (
    re.compile(r"(?i)\bsk-[a-z0-9][a-z0-9_-]{3,}"),
    re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]{8,}"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|secret|password)\b\s*[:=]\s*[\"']?"
        r"([a-z0-9._~+/=-]{6,})"
    ),
    re.compile(r"(?i)\b(?:siliconflow|openai)_api_key\s*=\s*[^\s,;}\"]+"),
)


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest of a file's exact bytes."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> tuple[object | None, str | None]:
    if path.is_dir():
        path = path / "index.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except OSError as exc:
        return None, f"cannot read {path}: {exc}"
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"invalid JSON in {path}: {exc}"


def _record_values(payload: object, source: Path) -> tuple[list[dict[str, Any]], list[str]]:
    if isinstance(payload, list):
        records = [dict(item) for item in payload if isinstance(item, Mapping)]
        return records, [] if len(records) == len(payload) else [f"{source}: every manifest item must be an object"]
    if isinstance(payload, Mapping):
        for key in ("records", "manifest", "runs"):
            nested = payload.get(key)
            if isinstance(nested, list):
                records = [dict(item) for item in nested if isinstance(item, Mapping)]
                issues = [] if len(records) == len(nested) else [f"{source}: every manifest item must be an object"]
                return records, issues
        return [dict(payload)], []
    return [], [f"{source}: manifest must contain an object, array, or JSONL records"]


def _read_manifest(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Read JSON, JSONL, or the append-only SQLite manifest format."""

    path = Path(path)
    if path.is_dir():
        sqlite_path = path / "manifest.sqlite3"
        json_path = path / "manifest.json"
        path = sqlite_path if sqlite_path.exists() else json_path
    if not path.exists():
        return [], [f"manifest does not exist: {path}"]
    if path.suffix == ".sqlite3":
        try:
            with sqlite3.connect(path) as connection:
                rows = connection.execute("SELECT record_json FROM manifest_records ORDER BY id").fetchall()
            records: list[dict[str, Any]] = []
            issues: list[str] = []
            for index, (raw,) in enumerate(rows, start=1):
                try:
                    value = json.loads(str(raw))
                except json.JSONDecodeError as exc:
                    issues.append(f"{path}: invalid record {index}: {exc}")
                    continue
                parsed, parsed_issues = _record_values(value, path)
                records.extend(parsed)
                issues.extend(parsed_issues)
            return records, issues
        except (OSError, sqlite3.DatabaseError) as exc:
            return [], [f"cannot read SQLite manifest {path}: {exc}"]

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [], [f"cannot read manifest {path}: {exc}"]
    if not text.strip():
        return [], [f"manifest is empty: {path}"]
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        records: list[dict[str, Any]] = []
        issues: list[str] = []
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                issues.append(f"{path}:{line_number}: invalid JSONL record: {exc}")
                continue
            parsed, parsed_issues = _record_values(value, path)
            records.extend(parsed)
            issues.extend(parsed_issues)
        return records, issues
    return _record_values(payload, path)


def _latest_records(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for record in records:
        run_id = str(record.get("run_id", "")).strip()
        if run_id:
            latest[run_id] = record
    return latest


def _extract_hash(value: object) -> str | None:
    if isinstance(value, Mapping):
        for key in _HASH_KEYS:
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip().lower()
        for nested_key in ("metadata", "request_parameters", "provenance"):
            nested = value.get(nested_key)
            found = _extract_hash(nested)
            if found:
                return found
    return None


def _is_placeholder(value: object) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    return not text or text in {"[REDACTED]", "<redacted>", "REDACTED"} or text.startswith("REPLACE_WITH_") or text.startswith("${")


def _secret_issues(value: object, location: str) -> list[str]:
    issues: list[str] = []

    def visit(item: object, path: str) -> None:
        if isinstance(item, Mapping):
            for key, child in item.items():
                key_text = str(key)
                normalized = re.sub(r"[^a-z0-9]", "", key_text.lower())
                if normalized in {re.sub(r"[^a-z0-9]", "", item_key) for item_key in _SENSITIVE_KEYS} and not _is_placeholder(child):
                    issues.append(f"{path}.{key_text}: secret-like value is present")
                visit(child, f"{path}.{key_text}")
        elif isinstance(item, (list, tuple)):
            for index, child in enumerate(item):
                visit(child, f"{path}[{index}]")
        elif isinstance(item, str):
            for pattern in _SECRET_PATTERNS:
                if pattern.search(item):
                    issues.append(f"{path}: possible API key or authorization secret")
                    break

    visit(value, location)
    return list(dict.fromkeys(issues))


def _secret_issues_in_file(path: Path) -> list[str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return [f"cannot read artifact {path}: {exc}"]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return []
    issues: list[str] = []
    for pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            issues.append(f"{path}: possible API key or authorization secret")
            break
    return issues


def _finish(
    scope: str,
    issues: list[str],
    *,
    checked_files: int = 0,
    checked_runs: int = 0,
    checked_rounds: int = 0,
    config_sha256: str | None = None,
    warnings: list[str] | None = None,
) -> VerificationReport:
    unique = tuple(dict.fromkeys(issues))
    if unique:
        raise ReproducibilityError("; ".join(unique), unique)
    return VerificationReport(
        scope=scope,
        checked_files=checked_files,
        checked_runs=checked_runs,
        checked_rounds=checked_rounds,
        config_sha256=config_sha256,
        warnings=tuple(dict.fromkeys(warnings or ())),
    )


def _validate_index(index_path: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    payload, read_issue = _read_json(index_path)
    issues = [read_issue] if read_issue else []
    if not isinstance(payload, Mapping):
        return {}, issues + [f"{index_path}: task index must be an object"]
    entries = payload.get("tasks")
    if not isinstance(entries, list):
        return {}, issues + [f"{index_path}: tasks must be a list"]
    if payload.get("task_count") != 20:
        issues.append(f"{index_path}: task_count must be 20")
    if payload.get("category_counts") != _EXPECTED_CATEGORIES:
        issues.append(f"{index_path}: category_counts must be basic=10 and stress=10")
    if len(entries) != 20:
        issues.append(f"{index_path}: expected 20 task entries, found {len(entries)}")

    task_map: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            issues.append(f"{index_path}: each task entry must be an object")
            continue
        task_id = str(entry.get("id", "")).strip()
        if not task_id:
            issues.append(f"{index_path}: task entry is missing id")
            continue
        if task_id in task_map:
            issues.append(f"{index_path}: duplicate task id {task_id}")
        task_map[task_id] = dict(entry)
        category = entry.get("category")
        if category not in _EXPECTED_CATEGORIES:
            issues.append(f"{task_id}: category must be basic or stress")
            continue
        expected_rounds = 3 if category == "basic" else 9
        if entry.get("rounds") != expected_rounds:
            issues.append(f"{task_id}: expected {expected_rounds} rounds")
        difficulty = entry.get("difficulty")
        if difficulty not in _EXPECTED_REPETITIONS:
            issues.append(f"{task_id}: unknown difficulty {difficulty!r}")
        elif entry.get("repetitions") != _EXPECTED_REPETITIONS[difficulty]:
            issues.append(f"{task_id}: repetitions must be {_EXPECTED_REPETITIONS[difficulty]} for {difficulty}")

        task_path_value = entry.get("path")
        if not isinstance(task_path_value, str) or not task_path_value:
            issues.append(f"{task_id}: task path is missing")
            continue
        task_path = index_path.parent / task_path_value
        if not task_path.exists():
            issues.append(f"{task_id}: task file does not exist: {task_path}")
            continue
        try:
            task = load_task(task_path)
            scored = score_task_difficulty(task)
        except (ConfigurationError, OSError, ValueError) as exc:
            issues.append(f"{task_id}: invalid task file {task_path}: {exc}")
            continue
        if task.id != task_id:
            issues.append(f"{task_id}: index id does not match task file id {task.id}")
        if task.category != category:
            issues.append(f"{task_id}: index category does not match task file")
        if task.round_count != expected_rounds:
            issues.append(f"{task_id}: task file has {task.round_count} rounds, expected {expected_rounds}")
        if task.difficulty.level != difficulty or scored.level != difficulty:
            issues.append(f"{task_id}: difficulty metadata does not match computed difficulty")
        if task.repetitions != _EXPECTED_REPETITIONS.get(str(difficulty), -1):
            issues.append(f"{task_id}: task file repetitions do not match difficulty")
    counts = {category: sum(entry.get("category") == category for entry in task_map.values()) for category in _EXPECTED_CATEGORIES}
    if counts != _EXPECTED_CATEGORIES:
        issues.append(f"{index_path}: task categories must contain exactly 10 basic and 10 stress tasks")
    return task_map, issues


def _artifact_paths(run_dir: Path, round_number: int, kind: str) -> list[Path]:
    pattern = re.compile(rf"^round-{round_number:02d}(?:\.attempt-\d+)?\.{kind}\.json$")
    paths = [path for path in run_dir.iterdir() if path.is_file() and pattern.match(path.name)]

    def attempt_rank(path: Path) -> int:
        match = re.search(r"\.attempt-(\d+)\.", path.name)
        return int(match.group(1)) if match else 1

    return sorted(paths, key=attempt_rank)


def _json_artifact(path: Path, issues: list[str]) -> object | None:
    payload, read_issue = _read_json(path)
    if read_issue:
        issues.append(read_issue)
        return None
    return payload


def _verify_one_run(
    run_dir: Path,
    *,
    expected_config_hash: str | None = None,
    expected_record: Mapping[str, Any] | None = None,
) -> tuple[list[str], int, int, str | None, int]:
    issues: list[str] = []
    checked_files = 0
    checked_rounds = 0
    hashes: set[str] = set()
    manifest_path = run_dir / "manifest.json"
    records, manifest_issues = _read_manifest(manifest_path)
    issues.extend(manifest_issues)
    if not records:
        return issues or [f"{run_dir}: missing or empty run manifest"], checked_files, checked_rounds, None, 0
    latest = records[-1]
    run_id = str(latest.get("run_id", run_dir.name)).strip()
    if run_id and run_id != run_dir.name:
        issues.append(f"{run_dir}: manifest run_id {run_id!r} does not match directory name")
    status = latest.get("status")
    if status != "completed":
        issues.append(f"{run_dir}: run status must be completed, got {status!r}")
    if expected_record is not None:
        for key in ("run_id", "task_id", "condition_id", "model_id", "repetition", "difficulty", "round_count"):
            if key in expected_record and latest.get(key) != expected_record.get(key):
                issues.append(f"{run_dir}: run manifest {key} does not match the supplied manifest")
    try:
        round_count = int(latest.get("round_count", 0))
    except (TypeError, ValueError):
        round_count = 0
        issues.append(f"{run_dir}: round_count must be an integer")
    if round_count not in (3, 9):
        issues.append(f"{run_dir}: round_count must be 3 or 9")
    manifest_hash = _extract_hash(latest)
    if manifest_hash:
        hashes.add(manifest_hash)
    else:
        issues.append(f"{run_dir}: run manifest is missing config hash")
    if expected_config_hash and manifest_hash != expected_config_hash:
        issues.append(f"{run_dir}: config hash does not match experiment config")
    model_id = latest.get("model_id")
    parameters = latest.get("request_parameters")
    if not isinstance(model_id, str) or not model_id:
        issues.append(f"{run_dir}: run manifest is missing model_id")
    if not isinstance(parameters, Mapping):
        issues.append(f"{run_dir}: run manifest is missing request_parameters")
        parameters = {}
    expected_artifact_metadata = {
        "model_id": model_id,
        "temperature": parameters.get("temperature"),
        "max_output_tokens": parameters.get("max_output_tokens"),
        "seed": parameters.get("seed"),
    }
    expected_config_id = latest.get("config_id") or model_id
    expected_model_name = latest.get("model") if isinstance(latest.get("model"), str) else None
    for key, value in expected_artifact_metadata.items():
        if value is None:
            issues.append(f"{run_dir}: request_parameters is missing {key}")
    for path in run_dir.rglob("*"):
        if path.is_file():
            checked_files += 1
            issues.extend(_secret_issues_in_file(path))

    for round_number in range(1, round_count + 1):
        checked_rounds += 1
        request_paths = _artifact_paths(run_dir, round_number, "request")
        response_paths = _artifact_paths(run_dir, round_number, "response")
        if not request_paths:
            issues.append(f"{run_dir}: missing request for round {round_number}")
        if not response_paths:
            issues.append(f"{run_dir}: missing response for round {round_number}")
        request = _json_artifact(request_paths[-1], issues) if request_paths else None
        response = _json_artifact(response_paths[-1], issues) if response_paths else None
        for payload in (request, response):
            found_hash = _extract_hash(payload)
            if found_hash:
                hashes.add(found_hash)
        if isinstance(request, Mapping):
            if request.get("run_id") not in (None, run_id):
                issues.append(f"{request_paths[-1]}: run_id does not match manifest")
            if request.get("round") not in (None, round_number):
                issues.append(f"{request_paths[-1]}: round does not match filename")
            if "messages" not in request or not isinstance(request.get("messages"), list):
                issues.append(f"{request_paths[-1]}: request must contain messages")
            for key, value in expected_artifact_metadata.items():
                if request.get(key) != value:
                    issues.append(f"{request_paths[-1]}: {key} does not match manifest")
            if not request.get("config_sha256"):
                issues.append(f"{request_paths[-1]}: request is missing config_sha256")
            elif expected_config_hash and request.get("config_sha256") != expected_config_hash:
                issues.append(f"{request_paths[-1]}: config_sha256 does not match experiment config")
            if request.get("config_id") != expected_config_id:
                issues.append(f"{request_paths[-1]}: config_id does not match manifest")
            if not request.get("timestamp"):
                issues.append(f"{request_paths[-1]}: request is missing timestamp")
            if expected_model_name and request.get("model") != expected_model_name:
                issues.append(f"{request_paths[-1]}: model name does not match manifest")
        if isinstance(response, Mapping):
            if response.get("run_id") not in (None, run_id):
                issues.append(f"{response_paths[-1]}: run_id does not match manifest")
            if response.get("round") not in (None, round_number):
                issues.append(f"{response_paths[-1]}: round does not match filename")
            if response.get("error") is not None or not isinstance(response.get("text"), str):
                issues.append(f"{response_paths[-1]}: completed run response must contain text and no error")
            for key, value in expected_artifact_metadata.items():
                if response.get(key) != value:
                    issues.append(f"{response_paths[-1]}: {key} does not match manifest")
            if not response.get("config_sha256"):
                issues.append(f"{response_paths[-1]}: response is missing config_sha256")
            elif expected_config_hash and response.get("config_sha256") != expected_config_hash:
                issues.append(f"{response_paths[-1]}: config_sha256 does not match experiment config")
            if response.get("config_id") != expected_config_id:
                issues.append(f"{response_paths[-1]}: config_id does not match manifest")
            if not response.get("timestamp"):
                issues.append(f"{response_paths[-1]}: response is missing timestamp")
            if expected_model_name and response.get("model") != expected_model_name:
                issues.append(f"{response_paths[-1]}: model name does not match manifest")
    if len(hashes) > 1:
        issues.append(f"{run_dir}: config hash differs between manifest and artifacts")
    for value in hashes:
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            issues.append(f"{run_dir}: config hash is not a SHA-256 hex digest")
    if not hashes:
        issues.append(f"{run_dir}: no config hash found in manifest or artifacts")
    return issues, checked_files, checked_rounds, next(iter(hashes), None), 1


def _discover_run_dirs(run_root: Path) -> tuple[list[Path], list[str]]:
    root = Path(run_root)
    if not root.exists() or not root.is_dir():
        return [], [f"run root does not exist or is not a directory: {root}"]
    child_dirs = sorted(path for path in root.iterdir() if path.is_dir() and (path / "manifest.json").exists())
    has_round_files = any(root.glob("round-*.json"))
    if (root / "manifest.json").exists() and (has_round_files or not child_dirs):
        return [root], []
    if child_dirs:
        return child_dirs, []
    return [], [f"{root}: no run directories with manifest.json were found"]


def verify_artifact_integrity(run_root: Path) -> VerificationReport:
    """Verify saved run directories without making any model call."""

    run_root = Path(run_root)
    run_dirs, issues = _discover_run_dirs(run_root)
    checked_files = checked_rounds = checked_runs = 0
    hashes: set[str] = set()
    for run_dir in run_dirs:
        run_issues, file_count, round_count, config_hash, run_count = _verify_one_run(run_dir)
        issues.extend(run_issues)
        checked_files += file_count
        checked_rounds += round_count
        checked_runs += run_count
        if config_hash:
            hashes.add(config_hash)
    if len(hashes) > 1:
        issues.append(f"{run_root}: config hashes differ between run directories")
    return _finish(
        "artifacts",
        issues,
        checked_files=checked_files,
        checked_runs=checked_runs,
        checked_rounds=checked_rounds,
        config_sha256=next(iter(hashes), None),
    )


def verify_experiment_inputs(config_path: Path, task_index: Path, manifest_path: Path) -> VerificationReport:
    """Verify the fixed experiment contract and manifest metadata offline."""

    config_path = Path(config_path)
    task_index = Path(task_index)
    manifest_path = Path(manifest_path)
    issues: list[str] = []
    config_hash: str | None = None
    try:
        config = load_experiment_config(config_path)
        config_hash = sha256_file(config_path)
    except (ConfigurationError, OSError, ValueError) as exc:
        config = None
        issues.append(f"invalid experiment config {config_path}: {exc}")
    task_map, index_issues = _validate_index(task_index)
    issues.extend(index_issues)
    records, manifest_issues = _read_manifest(manifest_path)
    issues.extend(manifest_issues)
    latest = _latest_records(records)
    tested_models: dict[str, Any] = {}
    if config is not None:
        tested_models = {model.id: model for model in config.models}
        if len(config.conditions) != 4 or set(config.conditions) != {"C1", "C2", "C3", "C4"}:
            issues.append("experiment config must define exactly workflows C1, C2, C3, and C4")
        if len(config.models) != 1:
            issues.append("experiment config must define exactly one tested model")
        if config.judge_model.id in tested_models:
            issues.append("judge model must be distinct from tested models")
        if config.rounds.basic != 3 or config.rounds.stress != 9:
            issues.append("rounds must be basic=3 and stress=9")
        if config.repetitions.model_dump() != _EXPECTED_REPETITIONS:
            issues.append("repetitions must be simple=3, general=5, difficult=7")

    if not latest:
        issues.append("manifest contains no run records")
    seen_hash = False
    checked_files = 0
    checked_rounds = 0
    for run_id, record in latest.items():
        task_id = str(record.get("task_id", ""))
        task = task_map.get(task_id)
        if task is None:
            issues.append(f"run {run_id}: unknown task {task_id!r}")
            continue
        category = task.get("category")
        expected_rounds = 3 if category == "basic" else 9
        if record.get("round_count") != expected_rounds:
            issues.append(f"run {run_id}: round_count must be {expected_rounds}")
        if record.get("difficulty") != task.get("difficulty"):
            issues.append(f"run {run_id}: difficulty does not match task index")
        try:
            repetition = int(record.get("repetition", 0))
        except (TypeError, ValueError):
            repetition = 0
        expected_repetitions = _EXPECTED_REPETITIONS.get(str(task.get("difficulty")))
        if expected_repetitions is None or not 1 <= repetition <= expected_repetitions:
            issues.append(f"run {run_id}: repetition is outside the task's allowed range")
        if record.get("condition_id") not in {"C1", "C2", "C3", "C4"}:
            issues.append(f"run {run_id}: unknown workflow condition")
        model_id = str(record.get("model_id", ""))
        model = tested_models.get(model_id)
        if model is None:
            issues.append(f"run {run_id}: model must be the configured tested model")
        parameters = record.get("request_parameters")
        if model is not None:
            if not isinstance(parameters, Mapping):
                issues.append(f"run {run_id}: request_parameters are missing")
            else:
                if parameters.get("temperature") != model.temperature:
                    issues.append(f"run {run_id}: temperature does not match config")
                if parameters.get("max_output_tokens") != model.max_output_tokens:
                    issues.append(f"run {run_id}: max_output_tokens does not match config")
                if repetition >= 1 and repetition <= len(model.seeds) and parameters.get("seed") != model.seeds[repetition - 1]:
                    issues.append(f"run {run_id}: seed does not match config")
        actual_hash = _extract_hash(record)
        if actual_hash:
            seen_hash = True
            if config_hash and actual_hash != config_hash:
                issues.append(f"run {run_id}: config hash mismatch")
        elif record.get("status") == "completed":
            issues.append(f"run {run_id}: completed run is missing config hash")
        issues.extend(_secret_issues(record, f"manifest[{run_id}]"))

        manifest_dir = manifest_path.parent
        direct_run = manifest_dir if manifest_dir.name == run_id and (manifest_dir / "round-01.request.json").exists() else None
        run_dir = direct_run or manifest_dir / run_id
        if not run_dir.exists() or not run_dir.is_dir():
            issues.append(f"run {run_id}: run directory is missing: {run_dir}")
        else:
            artifact_issues, file_count, round_count, _hash, _runs = _verify_one_run(
                run_dir,
                expected_config_hash=config_hash,
                expected_record=record,
            )
            issues.extend(artifact_issues)
            checked_files += file_count
            checked_rounds += round_count

    if latest and not seen_hash:
        issues.append("manifest does not contain a config hash")
    return _finish(
        "experiment_inputs",
        issues,
        checked_files=checked_files,
        checked_runs=len(latest),
        checked_rounds=checked_rounds,
        config_sha256=config_hash,
    )


def _expected_matrix(
    config: object,
    task_map: Mapping[str, Mapping[str, Any]],
) -> dict[tuple[str, str, str, int], tuple[str, int]]:
    expected: dict[tuple[str, str, str, int], tuple[str, int]] = {}
    for task_id, entry in task_map.items():
        category = str(entry.get("category", ""))
        repetitions = int(entry.get("repetitions", 0))
        round_count = 3 if category == "basic" else 9
        for condition in config.conditions:  # type: ignore[attr-defined]
            for model in config.models:  # type: ignore[attr-defined]
                for repetition in range(1, repetitions + 1):
                    expected[(task_id, condition, model.id, repetition)] = (model.name, round_count)
    return expected


def verify_matrix_completeness(
    run_root: Path,
    config_path: Path,
    task_index: Path,
) -> VerificationReport:
    """Require exactly one completed run for every planned matrix cell.

    The per-run verifier cannot detect a partially executed matrix because it
    only inspects runs that exist.  Formal analysis must not start from a
    subset, so this check derives the expected task x condition x model x
    repetition grid from the frozen config and index and rejects missing,
    duplicate, failed, or unexpected cells.
    """

    run_root = Path(run_root)
    config_path = Path(config_path)
    config = load_experiment_config(config_path)
    config_hash = sha256_file(config_path)
    task_map, issues = _validate_index(Path(task_index))
    expected = _expected_matrix(config, task_map)
    records, manifest_issues = _read_manifest(run_root)
    issues.extend(manifest_issues)
    latest = _latest_records(records)
    if not latest:
        issues.append(f"{run_root}: manifest contains no run records")

    seen: dict[tuple[str, str, str, int], str] = {}
    checked_rounds = 0
    for run_id, record in latest.items():
        if record.get("status") != "completed":
            issues.append(f"run {run_id}: matrix cell is not completed (status={record.get('status')!r})")
        task_id = str(record.get("task_id", ""))
        condition_id = str(record.get("condition_id", ""))
        model_id = str(record.get("model_id", ""))
        try:
            repetition = int(record.get("repetition", 0))
        except (TypeError, ValueError):
            repetition = 0
        key = (task_id, condition_id, model_id, repetition)
        if key in seen:
            issues.append(f"run {run_id}: duplicate matrix cell of {seen[key]}")
            continue
        seen[key] = run_id
        if key not in expected:
            issues.append(f"run {run_id}: unexpected matrix cell {key}")
            continue
        expected_model_name, expected_rounds = expected[key]
        if record.get("model") not in (None, expected_model_name):
            issues.append(f"run {run_id}: model name does not match config")
        if record.get("round_count") != expected_rounds:
            issues.append(f"run {run_id}: round_count must be {expected_rounds} for {task_id}")
        try:
            checked_rounds += int(record.get("round_count", 0))
        except (TypeError, ValueError):
            pass

    missing = sorted(set(expected) - set(seen))
    if missing:
        preview = ", ".join(str(item) for item in missing[:12])
        issues.append(f"{run_root}: missing {len(missing)} matrix cells; first: {preview}")
    expected_rounds_total = sum(rounds for _name, rounds in expected.values())
    if checked_rounds != expected_rounds_total:
        issues.append(
            f"{run_root}: completed round count {checked_rounds} does not equal expected {expected_rounds_total}"
        )
    return _finish(
        "matrix",
        issues,
        checked_runs=len(latest),
        checked_rounds=checked_rounds,
        config_sha256=config_hash,
        warnings=[f"expected_runs={len(expected)}", f"expected_rounds={expected_rounds_total}"],
    )
