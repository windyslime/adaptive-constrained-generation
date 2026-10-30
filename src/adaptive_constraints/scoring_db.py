"""Append-only SQLite state machine for blind human ratings."""

from __future__ import annotations

import csv
import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, Literal, Mapping, Sequence

from .rubric import DIMENSIONS, TaskCategory, common_total_score, validate_scores

RatingPhase = Literal["initial", "final"]
ExportFormat = Literal["csv", "json"]
DEFAULT_DATABASE_ENV = "ADAPTIVE_CONSTRAINTS_RATINGS_DB"


class ScoringError(ValueError):
    """Base error for invalid rating requests."""


class UnknownSampleError(ScoringError):
    pass


class InvalidScoreError(ScoringError):
    pass


class ScoringStateError(ScoringError):
    pass


class ReferenceUnavailableError(ScoringStateError):
    pass


InvalidRatingError = InvalidScoreError
ReferenceRevealError = ReferenceUnavailableError


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_list(values: Iterable[str]) -> str:
    return json.dumps(list(values), ensure_ascii=False)


def _as_tuple(value: str | Sequence[str]) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    return tuple(value)


@dataclass(frozen=True)
class RatingEvent:
    event_id: int
    sample_id: str
    rater_id: str
    phase: RatingPhase
    scores: dict[str, int]
    notes: str
    common_score: float
    created_at: str
    category: TaskCategory

    @property
    def total_score(self) -> float:
        return self.common_score

    @property
    def score(self) -> float:
        return self.common_score

    @property
    def stage(self) -> RatingPhase:
        return self.phase

    @property
    def id(self) -> int:
        return self.event_id

    @property
    def kind(self) -> RatingPhase:
        return self.phase


@dataclass(frozen=True)
class ReferenceBundle:
    sample_id: str
    reference_draft: str
    must_include: tuple[str, ...]
    forbidden: tuple[str, ...]
    revealed_at: str
    category: TaskCategory

    @property
    def expert_draft(self) -> str:
        return self.reference_draft

    @property
    def required_content(self) -> tuple[str, ...]:
        return self.must_include

    @property
    def prohibited_items(self) -> tuple[str, ...]:
        return self.forbidden

    @property
    def reference(self) -> str:
        return self.reference_draft


class ScoringDatabase:
    """SQLite-backed rating workflow.

    A sample must be registered with its reference bundle before it can be
    rated. Every successful state transition inserts both a rating/audit row in
    one transaction; denied transitions also leave an audit trail.
    """

    def __init__(self, path: str | Path = "ratings.sqlite3", samples: Iterable[Mapping[str, object]] | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()
        if isinstance(samples, Mapping):
            sample_items: Iterable[Mapping[str, object]] = samples.values()
        else:
            sample_items = samples or ()
        for sample in sample_items:
            self.register_sample(**sample)  # type: ignore[arg-type]

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS samples (
                    sample_id TEXT PRIMARY KEY,
                    category TEXT NOT NULL CHECK (category IN ('basic', 'stress')),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reference_bundles (
                    sample_id TEXT PRIMARY KEY REFERENCES samples(sample_id),
                    reference_draft TEXT NOT NULL,
                    must_include_json TEXT NOT NULL,
                    forbidden_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS raters (
                    rater_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rating_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sample_id TEXT NOT NULL REFERENCES samples(sample_id),
                    rater_id TEXT NOT NULL REFERENCES raters(rater_id),
                    phase TEXT NOT NULL CHECK (phase IN ('initial', 'final')),
                    scores_json TEXT NOT NULL,
                    notes TEXT NOT NULL,
                    common_score REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS check_reports (
                    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sample_id TEXT NOT NULL REFERENCES samples(sample_id),
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sample_id TEXT,
                    rater_id TEXT,
                    action TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS rating_events_sample_rater
                    ON rating_events(sample_id, rater_id, event_id);
                CREATE INDEX IF NOT EXISTS audit_events_sample_rater
                    ON audit_events(sample_id, rater_id, audit_id);
                """
            )

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
        except Exception:
            connection.rollback()
            raise
        else:
            connection.commit()
        finally:
            connection.close()

    def register_sample(
        self,
        sample_id: str,
        category: TaskCategory = "basic",
        reference_draft: str = "",
        must_include: Iterable[str] = (),
        forbidden: Iterable[str] = (),
        *,
        expert_draft: str | None = None,
    ) -> None:
        """Register an immutable sample and the material hidden until reveal."""

        if not sample_id.strip():
            raise ValueError("sample_id must not be empty")
        if category not in ("basic", "stress"):
            raise ValueError("category must be 'basic' or 'stress'")
        if expert_draft is not None:
            reference_draft = expert_draft
        includes = _as_tuple(must_include)
        forbidden_items = _as_tuple(forbidden)
        now = _now()
        with self._transaction() as connection:
            existing = connection.execute(
                "SELECT category FROM samples WHERE sample_id = ?", (sample_id,)
            ).fetchone()
            if existing:
                bundle = connection.execute(
                    "SELECT reference_draft, must_include_json, forbidden_json "
                    "FROM reference_bundles WHERE sample_id = ?",
                    (sample_id,),
                ).fetchone()
                if (
                    existing["category"] != category
                    or bundle is None
                    or bundle["reference_draft"] != reference_draft
                    or tuple(json.loads(bundle["must_include_json"])) != includes
                    or tuple(json.loads(bundle["forbidden_json"])) != forbidden_items
                ):
                    raise ScoringStateError(f"sample already registered with different data: {sample_id}")
                return
            connection.execute(
                "INSERT INTO samples(sample_id, category, created_at) VALUES (?, ?, ?)",
                (sample_id, category, now),
            )
            connection.execute(
                "INSERT INTO reference_bundles(sample_id, reference_draft, must_include_json, forbidden_json) "
                "VALUES (?, ?, ?, ?)",
                (sample_id, reference_draft, _json_list(includes), _json_list(forbidden_items)),
            )
            self._audit(connection, sample_id, None, "sample_registered", {"category": category}, now)

    add_sample = register_sample

    def _sample(self, connection: sqlite3.Connection, sample_id: str) -> sqlite3.Row:
        row = connection.execute(
            "SELECT s.sample_id, s.category, r.reference_draft, r.must_include_json, r.forbidden_json "
            "FROM samples AS s JOIN reference_bundles AS r ON r.sample_id = s.sample_id "
            "WHERE s.sample_id = ?",
            (sample_id,),
        ).fetchone()
        if row is None:
            raise UnknownSampleError(f"unknown sample: {sample_id}")
        return row

    @staticmethod
    def _audit(
        connection: sqlite3.Connection,
        sample_id: str | None,
        rater_id: str | None,
        action: str,
        details: Mapping[str, object],
        created_at: str,
    ) -> None:
        connection.execute(
            "INSERT INTO audit_events(sample_id, rater_id, action, details_json, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (sample_id, rater_id, action, json.dumps(details, ensure_ascii=False), created_at),
        )

    @staticmethod
    def _ensure_rater(connection: sqlite3.Connection, rater_id: str, created_at: str) -> None:
        if not rater_id.strip():
            raise ValueError("rater_id must not be empty")
        connection.execute(
            "INSERT OR IGNORE INTO raters(rater_id, created_at) VALUES (?, ?)",
            (rater_id, created_at),
        )

    @staticmethod
    def _validate_scores(scores: Mapping[str, int]) -> dict[str, int]:
        try:
            return validate_scores(scores)
        except ValueError as exc:
            raise InvalidScoreError(str(exc)) from exc

    def _existing_phase(
        self, connection: sqlite3.Connection, sample_id: str, rater_id: str, phase: RatingPhase
    ) -> sqlite3.Row | None:
        return connection.execute(
            "SELECT * FROM rating_events WHERE sample_id = ? AND rater_id = ? AND phase = ? "
            "ORDER BY event_id LIMIT 1",
            (sample_id, rater_id, phase),
        ).fetchone()

    def _save_rating(
        self, sample_id: str, rater_id: str, scores: Mapping[str, int], notes: str, phase: RatingPhase
    ) -> RatingEvent:
        normalized = self._validate_scores(scores)
        now = _now()
        with self._transaction() as connection:
            sample = self._sample(connection, sample_id)
            self._ensure_rater(connection, rater_id, now)
            if self._existing_phase(connection, sample_id, rater_id, phase):
                raise ScoringStateError(f"{phase} rating already exists for {sample_id}/{rater_id}")
            if phase == "final":
                if not self._existing_phase(connection, sample_id, rater_id, "initial"):
                    self._audit(connection, sample_id, rater_id, "final_rating_denied", {"reason": "initial_missing"}, now)
                    connection.commit()
                    raise ScoringStateError("final rating requires an initial rating")
                revealed = connection.execute(
                    "SELECT 1 FROM audit_events WHERE sample_id = ? AND rater_id = ? "
                    "AND action = 'reference_revealed' LIMIT 1",
                    (sample_id, rater_id),
                ).fetchone()
                if not revealed:
                    self._audit(connection, sample_id, rater_id, "final_rating_denied", {"reason": "reference_hidden"}, now)
                    connection.commit()
                    raise ReferenceUnavailableError("reference must be revealed before final rating")
            common_score = common_total_score(normalized)
            cursor = connection.execute(
                "INSERT INTO rating_events(sample_id, rater_id, phase, scores_json, notes, common_score, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (sample_id, rater_id, phase, json.dumps(normalized, ensure_ascii=False), notes, common_score, now),
            )
            event_id = int(cursor.lastrowid)
            self._audit(
                connection,
                sample_id,
                rater_id,
                f"{phase}_rating_saved",
                {"event_id": event_id, "common_score": common_score},
                now,
            )
            return RatingEvent(
                event_id=event_id,
                sample_id=sample_id,
                rater_id=rater_id,
                phase=phase,
                scores=normalized,
                notes=notes,
                common_score=common_score,
                created_at=now,
                category=sample["category"],
            )

    def save_initial_rating(
        self, sample_id: str, rater_id: str, scores: dict[str, int], notes: str
    ) -> RatingEvent:
        return self._save_rating(sample_id, rater_id, scores, notes, "initial")

    def reveal_reference(self, sample_id: str, rater_id: str) -> ReferenceBundle:
        now = _now()
        with self._transaction() as connection:
            sample = self._sample(connection, sample_id)
            self._ensure_rater(connection, rater_id, now)
            if not self._existing_phase(connection, sample_id, rater_id, "initial"):
                self._audit(connection, sample_id, rater_id, "reference_reveal_denied", {"reason": "initial_missing"}, now)
                connection.commit()
                raise ReferenceUnavailableError("reference is unavailable until the initial rating is submitted")
            self._audit(connection, sample_id, rater_id, "reference_revealed", {}, now)
            return ReferenceBundle(
                sample_id=sample_id,
                reference_draft=sample["reference_draft"],
                must_include=tuple(json.loads(sample["must_include_json"])),
                forbidden=tuple(json.loads(sample["forbidden_json"])),
                revealed_at=now,
                category=sample["category"],
            )

    def save_final_rating(
        self, sample_id: str, rater_id: str, scores: dict[str, int], notes: str
    ) -> RatingEvent:
        return self._save_rating(sample_id, rater_id, scores, notes, "final")

    def events(self, sample_id: str | None = None, rater_id: str | None = None) -> list[RatingEvent]:
        query = (
            "SELECT e.*, s.category FROM rating_events AS e JOIN samples AS s ON s.sample_id = e.sample_id "
            "WHERE (? IS NULL OR e.sample_id = ?) AND (? IS NULL OR e.rater_id = ?) ORDER BY e.event_id"
        )
        with self._connect() as connection:
            rows = connection.execute(query, (sample_id, sample_id, rater_id, rater_id)).fetchall()
        return [self._event_from_row(row) for row in rows]

    def audit_events(self, sample_id: str | None = None, rater_id: str | None = None) -> list[dict[str, object]]:
        query = (
            "SELECT audit_id, sample_id, rater_id, action, details_json, created_at FROM audit_events "
            "WHERE (? IS NULL OR sample_id = ?) AND (? IS NULL OR rater_id = ?) ORDER BY audit_id"
        )
        with self._connect() as connection:
            rows = connection.execute(query, (sample_id, sample_id, rater_id, rater_id)).fetchall()
        return [
            {
                "audit_id": int(row["audit_id"]),
                "sample_id": row["sample_id"],
                "rater_id": row["rater_id"],
                "action": row["action"],
                "details": json.loads(row["details_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    @staticmethod
    def _event_from_row(row: sqlite3.Row) -> RatingEvent:
        return RatingEvent(
            event_id=int(row["event_id"]),
            sample_id=row["sample_id"],
            rater_id=row["rater_id"],
            phase=row["phase"],
            scores=json.loads(row["scores_json"]),
            notes=row["notes"],
            common_score=float(row["common_score"]),
            created_at=row["created_at"],
            category=row["category"],
        )

    def state(self, sample_id: str, rater_id: str) -> Literal["initial_pending", "reference_ready", "final_complete"]:
        with self._connect() as connection:
            self._sample(connection, sample_id)
            initial = self._existing_phase(connection, sample_id, rater_id, "initial")
            if initial is None:
                return "initial_pending"
            final = self._existing_phase(connection, sample_id, rater_id, "final")
            if final is not None:
                return "final_complete"
            return "reference_ready"

    def export_ratings(
        self, format: ExportFormat, destination: Path, *, include_rater: bool = False
    ) -> Path:
        """Write rating events to disk.

        The default export is de-identified: it drops ``rater_id`` so the file can
        be shared or archived without attributing scores to a person. Reliability
        statistics need the rater pairing, so pass ``include_rater=True`` for a
        separate export that keeps the pseudonymous rater id. Keep the two files
        distinguishable by name; never overwrite the de-identified one with it.
        """

        if format not in ("csv", "json"):
            raise ValueError("format must be 'csv' or 'json'")
        destination = Path(destination)
        if destination.exists() and destination.is_dir():
            destination = destination / f"ratings.{format}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        events = self.events()
        records = []
        for event in events:
            record = {
                "sample_id": event.sample_id,
                "phase": event.phase,
                "category": event.category,
                "scores": event.scores,
                "common_score": event.common_score,
                "notes": event.notes,
                "created_at": event.created_at,
            }
            if include_rater:
                record["rater_id"] = event.rater_id
            records.append(record)
        if format == "json":
            destination.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            fields = ["sample_id"]
            if include_rater:
                fields.append("rater_id")
            fields += ["phase", "category", *DIMENSIONS, "common_score", "notes", "created_at"]
            with destination.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for record in records:
                    row = {
                        "sample_id": record["sample_id"],
                        "phase": record["phase"],
                        "category": record["category"],
                        **record["scores"],
                        "common_score": record["common_score"],
                        "notes": record["notes"],
                        "created_at": record["created_at"],
                    }
                    if include_rater:
                        row["rater_id"] = record["rater_id"]
                    writer.writerow({field: row[field] for field in fields})
        return destination


DB_PATH = Path(os.environ.get(DEFAULT_DATABASE_ENV, "ratings.sqlite3"))
_default_database: ScoringDatabase | None = None


def configure_database(path: str | Path, samples: Iterable[Mapping[str, object]] | None = None) -> ScoringDatabase:
    """Configure the database used by the module-level public functions."""

    global _default_database
    _default_database = ScoringDatabase(path, samples=samples)
    return _default_database


def get_database() -> ScoringDatabase:
    global _default_database
    if _default_database is None:
        _default_database = ScoringDatabase(DB_PATH)
    return _default_database


def register_sample(*args: object, **kwargs: object) -> None:
    get_database().register_sample(*args, **kwargs)  # type: ignore[arg-type]


def save_initial_rating(sample_id: str, rater_id: str, scores: dict[str, int], notes: str) -> RatingEvent:
    return get_database().save_initial_rating(sample_id, rater_id, scores, notes)


def reveal_reference(sample_id: str, rater_id: str) -> ReferenceBundle:
    return get_database().reveal_reference(sample_id, rater_id)


def save_final_rating(sample_id: str, rater_id: str, scores: dict[str, int], notes: str) -> RatingEvent:
    return get_database().save_final_rating(sample_id, rater_id, scores, notes)


def export_ratings(format: ExportFormat, destination: Path, *, include_rater: bool = False) -> Path:
    return get_database().export_ratings(format, destination, include_rater=include_rater)


RatingDatabase = ScoringDatabase
RatingStore = ScoringDatabase
