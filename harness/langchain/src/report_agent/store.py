from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .models import Defect, DefectOutcome, RegressionVerdict, ReviewItem, RunResult, utcnow_iso

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    report_id TEXT NOT NULL,
    report_type TEXT NOT NULL,
    input_mode TEXT NOT NULL,
    llm_mode TEXT NOT NULL,
    summary TEXT,
    counts_json TEXT NOT NULL,
    outcomes_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ticket_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    defect_index INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    report_id TEXT NOT NULL,
    action TEXT NOT NULL,
    plane_issue_id TEXT,
    plane_issue_identifier TEXT,
    plane_issue_url TEXT,
    title TEXT NOT NULL,
    priority TEXT,
    severity TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ticket_links_fingerprint ON ticket_links(fingerprint);

CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    defect_index INTEGER NOT NULL,
    plane_issue_id TEXT NOT NULL,
    plane_issue_identifier TEXT,
    plane_issue_url TEXT,
    title TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    decided_at TEXT,
    reviewer TEXT,
    note TEXT
);
CREATE INDEX IF NOT EXISTS idx_reviews_status ON reviews(status);

CREATE TABLE IF NOT EXISTS run_details (
    run_id TEXT PRIMARY KEY,
    defects_json TEXT NOT NULL,
    verdict_json TEXT,
    source TEXT
);
"""


class Store:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(runs)")}
            if "plane_backend" in columns:
                conn.execute("ALTER TABLE runs DROP COLUMN plane_backend")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- runs & links ----

    def save_run(self, result: RunResult) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (id, created_at, report_id, report_type, input_mode, llm_mode, summary, counts_json, outcomes_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.run_id,
                    result.created_at,
                    result.report_id,
                    result.report_type,
                    result.input_mode,
                    result.llm_mode,
                    result.summary,
                    json.dumps(result.counts, ensure_ascii=False),
                    json.dumps([outcome.model_dump() for outcome in result.outcomes], ensure_ascii=False),
                ),
            )
            for outcome in result.outcomes:
                if not outcome.plane_issue_id:
                    continue
                conn.execute(
                    """
                    INSERT INTO ticket_links (run_id, defect_index, fingerprint, report_id, action, plane_issue_id, plane_issue_identifier, plane_issue_url, title, priority, severity, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        result.run_id,
                        outcome.index,
                        outcome.fingerprint,
                        result.report_id,
                        outcome.action,
                        outcome.plane_issue_id,
                        outcome.plane_issue_identifier,
                        outcome.plane_issue_url,
                        outcome.title,
                        outcome.priority,
                        outcome.severity,
                        result.created_at,
                    ),
                )

    @staticmethod
    def _row_to_run(row: sqlite3.Row) -> RunResult:
        return RunResult(
            run_id=row["id"],
            report_id=row["report_id"],
            report_type=row["report_type"],
            input_mode=row["input_mode"],
            llm_mode=row["llm_mode"],
            summary=row["summary"],
            counts=json.loads(row["counts_json"]),
            outcomes=[DefectOutcome.model_validate(item) for item in json.loads(row["outcomes_json"])],
            created_at=row["created_at"],
        )

    def get_run(self, run_id: str) -> RunResult | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return self._row_to_run(row) if row else None

    def list_runs(self, limit: int = 50) -> list[RunResult]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row_to_run(row) for row in rows]

    def find_latest_link(self, fingerprint: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM ticket_links
                WHERE fingerprint = ? AND plane_issue_id IS NOT NULL
                ORDER BY id DESC LIMIT 1
                """,
                (fingerprint,),
            ).fetchone()
        return dict(row) if row else None

    def find_report_link(self, report_id: str, fingerprint: str) -> dict | None:
        """Link recorded for this report + fingerprint (idempotency without plane-side markers)."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM ticket_links
                WHERE report_id = ? AND fingerprint = ? AND plane_issue_id IS NOT NULL
                ORDER BY id DESC LIMIT 1
                """,
                (report_id, fingerprint),
            ).fetchone()
        return dict(row) if row else None

    # ---- run details (report rendering) ----

    def save_run_details(
        self,
        run_id: str,
        *,
        defects: list[Defect],
        verdict: RegressionVerdict | None = None,
        source: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO run_details (run_id, defects_json, verdict_json, source)
                VALUES (?, ?, ?, ?)
                """,
                (
                    run_id,
                    json.dumps([defect.model_dump() for defect in defects], ensure_ascii=False),
                    json.dumps(verdict.model_dump(), ensure_ascii=False) if verdict is not None else None,
                    source,
                ),
            )

    def get_run_details(self, run_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM run_details WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return {
            "defects": [Defect.model_validate(item) for item in json.loads(row["defects_json"])],
            "verdict": (
                RegressionVerdict.model_validate(json.loads(row["verdict_json"]))
                if row["verdict_json"]
                else None
            ),
            "source": row["source"],
        }

    # ---- reviews ----

    def create_review(self, item: ReviewItem) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO reviews (id, run_id, defect_index, plane_issue_id, plane_issue_identifier, plane_issue_url, title, snapshot_json, status, created_at, updated_at, decided_at, reviewer, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    item.run_id,
                    item.defect_index,
                    item.plane_issue_id,
                    item.plane_issue_identifier,
                    item.plane_issue_url,
                    item.title,
                    json.dumps(item.snapshot, ensure_ascii=False),
                    item.status,
                    item.created_at,
                    item.updated_at,
                    item.decided_at,
                    item.reviewer,
                    item.note,
                ),
            )

    @staticmethod
    def _row_to_review(row: sqlite3.Row) -> ReviewItem:
        return ReviewItem(
            id=row["id"],
            run_id=row["run_id"],
            defect_index=row["defect_index"],
            plane_issue_id=row["plane_issue_id"],
            plane_issue_identifier=row["plane_issue_identifier"],
            plane_issue_url=row["plane_issue_url"],
            title=row["title"],
            snapshot=json.loads(row["snapshot_json"]),
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            decided_at=row["decided_at"],
            reviewer=row["reviewer"],
            note=row["note"],
        )

    def get_review(self, review_id: str) -> ReviewItem | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        return self._row_to_review(row) if row else None

    def list_reviews(self, status: str | None = None, limit: int = 100) -> list[ReviewItem]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM reviews WHERE status = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM reviews ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)
                ).fetchall()
        return [self._row_to_review(row) for row in rows]

    def list_reviews_for_run(self, run_id: str) -> list[ReviewItem]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reviews WHERE run_id = ? ORDER BY defect_index", (run_id,)
            ).fetchall()
        return [self._row_to_review(row) for row in rows]

    def update_review(
        self,
        review_id: str,
        *,
        status: str | None = None,
        decided_at: str | None = None,
        reviewer: str | None = None,
        note: str | None = None,
        title: str | None = None,
        snapshot: dict | None = None,
    ) -> ReviewItem | None:
        sets: list[str] = ["updated_at = ?"]
        values: list[object] = [utcnow_iso()]
        if status is not None:
            sets.append("status = ?")
            values.append(status)
        if decided_at is not None:
            sets.append("decided_at = ?")
            values.append(decided_at)
        if reviewer is not None:
            sets.append("reviewer = ?")
            values.append(reviewer)
        if note is not None:
            sets.append("note = ?")
            values.append(note)
        if title is not None:
            sets.append("title = ?")
            values.append(title)
        if snapshot is not None:
            sets.append("snapshot_json = ?")
            values.append(json.dumps(snapshot, ensure_ascii=False))
        values.append(review_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE reviews SET {', '.join(sets)} WHERE id = ?", values)
        return self.get_review(review_id)
