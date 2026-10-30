from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

_MANIFEST_LOCK = threading.RLock()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_run_id(task_id: str, condition_id: str, model_id: str, repetition: int) -> str:
    stamp = utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{task_id}-{condition_id}-{model_id}-r{repetition}")
    return f"{safe}-{stamp}"


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True, default=str)
        handle.write("\n")


def append_manifest(output_dir: Path, run_dir: Path, record: dict[str, Any]) -> None:
    # Serialize append-only manifest writes.  Per-run artifacts are unique, but
    # the global JSONL and SQLite index are shared by parallel workers.
    with _MANIFEST_LOCK:
        append_jsonl(output_dir / "manifest.json", record)
        append_jsonl(run_dir / "manifest.json", record)
        index_path = output_dir / "manifest.sqlite3"
        with sqlite3.connect(index_path, timeout=30.0) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS manifest_records "
                "(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, status TEXT NOT NULL, "
                "created_at TEXT NOT NULL, record_json TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO manifest_records (run_id, status, created_at, record_json) VALUES (?, ?, ?, ?)",
                (
                    str(record.get("run_id", "")),
                    str(record.get("status", "")),
                    str(record.get("created_at", "")),
                    json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
                ),
            )


def read_manifest(path: Path) -> list[dict[str, Any]]:
    with _MANIFEST_LOCK:
        if not path.exists():
            return []
        records: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                # A worker may have been killed mid-append.  Skip the damaged
                # tail line; the verifier will still report any corrupt run
                # artifact, but resume must not crash on the global index.
                continue
            if isinstance(value, dict):
                records.append(value)
        return records


def latest_run_records(output_dir: Path) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for record in read_manifest(output_dir / "manifest.json"):
        run_id = str(record.get("run_id", ""))
        if run_id:
            result.setdefault(run_id, []).append(record)
    return result


def latest_record(records: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    latest: dict[str, Any] | None = None
    for record in records:
        latest = record
    return latest
