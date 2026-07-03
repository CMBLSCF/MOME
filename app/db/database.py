from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator

from app.core.paths import database_path
from app.models import WorkEvent

SCHEMA_VERSION = 3


class Database:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.migrate()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(self.path, timeout=15)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def migrate(self) -> None:
        with self.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            row = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
            current = int(row["value"]) if row else 0
            if current < 1:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS work_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        start_time TEXT NOT NULL,
                        end_time TEXT NOT NULL,
                        application TEXT NOT NULL DEFAULT '',
                        process_name TEXT NOT NULL DEFAULT '',
                        window_title TEXT NOT NULL DEFAULT '',
                        project TEXT NOT NULL DEFAULT '未分类',
                        project_type TEXT NOT NULL DEFAULT '未识别',
                        activity_type TEXT NOT NULL DEFAULT '其他',
                        task TEXT NOT NULL DEFAULT '无法确定',
                        action TEXT NOT NULL DEFAULT '',
                        result TEXT NOT NULL DEFAULT '',
                        blocker TEXT NOT NULL DEFAULT '',
                        screenshot_path TEXT NOT NULL DEFAULT '',
                        image_hash TEXT NOT NULL DEFAULT '',
                        confidence REAL NOT NULL DEFAULT 0,
                        sensitive INTEGER NOT NULL DEFAULT 0,
                        source TEXT NOT NULL DEFAULT 'automatic',
                        analyzer TEXT NOT NULL DEFAULT 'unknown',
                        analysis_error TEXT NOT NULL DEFAULT '',
                        evidence_json TEXT NOT NULL DEFAULT '[]',
                        user_corrected INTEGER NOT NULL DEFAULT 0,
                        is_deleted INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_work_events_start ON work_events(start_time);
                    CREATE INDEX IF NOT EXISTS idx_work_events_project ON work_events(project);
                    CREATE INDEX IF NOT EXISTS idx_work_events_deleted ON work_events(is_deleted);

                    CREATE TABLE IF NOT EXISTS summaries (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        range_start TEXT NOT NULL,
                        range_end TEXT NOT NULL,
                        report_type TEXT NOT NULL,
                        content TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    """
                )
                current = 1

            if current < 2:
                columns = {row['name'] for row in conn.execute('PRAGMA table_info(work_events)').fetchall()}
                if 'analyzer' not in columns:
                    conn.execute("ALTER TABLE work_events ADD COLUMN analyzer TEXT NOT NULL DEFAULT 'unknown'")
                if 'analysis_error' not in columns:
                    conn.execute("ALTER TABLE work_events ADD COLUMN analysis_error TEXT NOT NULL DEFAULT ''")
                current = 2

            if current < 3:
                columns = {row['name'] for row in conn.execute('PRAGMA table_info(work_events)').fetchall()}
                if 'project_type' not in columns:
                    conn.execute(
                        "ALTER TABLE work_events "
                        "ADD COLUMN project_type TEXT NOT NULL DEFAULT '未识别'"
                    )
                current = 3

            conn.execute(
                "INSERT OR REPLACE INTO schema_meta(key, value) VALUES('schema_version', ?)",
                (str(current),),
            )

    @staticmethod
    def _to_event(row: sqlite3.Row) -> WorkEvent:
        return WorkEvent(
            id=row["id"],
            start_time=datetime.fromisoformat(row["start_time"]),
            end_time=datetime.fromisoformat(row["end_time"]),
            application=row["application"],
            process_name=row["process_name"],
            window_title=row["window_title"],
            project=row["project"],
            project_type=row["project_type"] if "project_type" in row.keys() else "未识别",
            activity_type=row["activity_type"],
            task=row["task"],
            action=row["action"],
            result=row["result"],
            blocker=row["blocker"],
            screenshot_path=row["screenshot_path"],
            image_hash=row["image_hash"],
            confidence=float(row["confidence"]),
            sensitive=bool(row["sensitive"]),
            source=row["source"],
            analyzer=row["analyzer"] if "analyzer" in row.keys() else "unknown",
            analysis_error=row["analysis_error"] if "analysis_error" in row.keys() else "",
            evidence=json.loads(row["evidence_json"] or "[]"),
            user_corrected=bool(row["user_corrected"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def insert_event(self, event: WorkEvent) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO work_events(
                    start_time, end_time, application, process_name, window_title,
                    project, project_type, activity_type, task, action, result, blocker,
                    screenshot_path, image_hash, confidence, sensitive, source, analyzer, analysis_error,
                    evidence_json, user_corrected, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.start_time.isoformat(timespec="seconds"),
                    event.end_time.isoformat(timespec="seconds"),
                    event.application,
                    event.process_name,
                    event.window_title,
                    event.project,
                    event.project_type,
                    event.activity_type,
                    event.task,
                    event.action,
                    event.result,
                    event.blocker,
                    event.screenshot_path,
                    event.image_hash,
                    event.confidence,
                    int(event.sensitive),
                    event.source,
                    event.analyzer,
                    event.analysis_error,
                    json.dumps(event.evidence, ensure_ascii=False),
                    int(event.user_corrected),
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def update_event(self, event_id: int, **fields: object) -> None:
        allowed = {
            "start_time", "end_time", "application", "process_name", "window_title",
            "project", "project_type", "activity_type", "task", "action", "result", "blocker",
            "screenshot_path", "image_hash", "confidence", "sensitive", "source",
            "analyzer", "analysis_error", "evidence_json", "user_corrected", "is_deleted",
        }
        pairs: list[str] = []
        values: list[object] = []
        for key, value in fields.items():
            if key not in allowed:
                continue
            if isinstance(value, datetime):
                value = value.isoformat(timespec="seconds")
            elif key in {"sensitive", "user_corrected", "is_deleted"}:
                value = int(bool(value))
            elif key == "evidence_json" and not isinstance(value, str):
                value = json.dumps(value, ensure_ascii=False)
            pairs.append(f"{key} = ?")
            values.append(value)
        if not pairs:
            return
        pairs.append("updated_at = ?")
        values.append(datetime.now().isoformat(timespec="seconds"))
        values.append(event_id)
        with self.connect() as conn:
            conn.execute(f"UPDATE work_events SET {', '.join(pairs)} WHERE id = ?", values)

    def automatic_screenshot_paths_since(self, started_at: datetime) -> list[str]:
        cutoff = started_at.isoformat(timespec="seconds")
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT screenshot_path
                FROM work_events
                WHERE is_deleted = 0
                  AND source = 'automatic'
                  AND start_time >= ?
                  AND screenshot_path != ''
                """,
                (cutoff,),
            ).fetchall()
        return [str(row["screenshot_path"]) for row in rows if row["screenshot_path"]]

    def reconcile_automatic_idle_period(self, idle_started_at: datetime) -> int:
        """Remove automatic observations made after input stopped.

        The idle threshold is intentionally retrospective: after five minutes
        without input, those five minutes are treated as non-working time.
        Manual records are never changed.
        """

        cutoff = idle_started_at.isoformat(timespec="seconds")
        updated_at = datetime.now().isoformat(timespec="seconds")
        with self.connect() as conn:
            truncated = conn.execute(
                """
                UPDATE work_events
                SET end_time = ?, updated_at = ?
                WHERE is_deleted = 0
                  AND source = 'automatic'
                  AND start_time < ?
                  AND end_time > ?
                """,
                (cutoff, updated_at, cutoff, cutoff),
            ).rowcount
            removed = conn.execute(
                """
                UPDATE work_events
                SET is_deleted = 1, updated_at = ?
                WHERE is_deleted = 0
                  AND source = 'automatic'
                  AND start_time >= ?
                """,
                (updated_at, cutoff),
            ).rowcount
        return int(truncated or 0) + int(removed or 0)

    def soft_delete_event(self, event_id: int) -> None:
        self.update_event(event_id, is_deleted=True)

    def get_event(self, event_id: int) -> WorkEvent | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM work_events WHERE id=? AND is_deleted=0", (event_id,)
            ).fetchone()
        return self._to_event(row) if row else None

    def latest_event(self) -> WorkEvent | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM work_events WHERE is_deleted=0 ORDER BY end_time DESC, id DESC LIMIT 1"
            ).fetchone()
        return self._to_event(row) if row else None

    def list_events(self, start: datetime, end: datetime) -> list[WorkEvent]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM work_events
                WHERE is_deleted=0 AND start_time < ? AND end_time >= ?
                ORDER BY start_time ASC, id ASC
                """,
                (end.isoformat(timespec="seconds"), start.isoformat(timespec="seconds")),
            ).fetchall()
        return [self._to_event(row) for row in rows]

    def list_events_for_date(self, target: date) -> list[WorkEvent]:
        start = datetime.combine(target, datetime.min.time())
        return self.list_events(start, start + timedelta(days=1))

    def save_summary(
        self,
        range_start: datetime,
        range_end: datetime,
        report_type: str,
        content: str,
        provider: str,
    ) -> int:
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO summaries(range_start, range_end, report_type, content, provider, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    range_start.isoformat(timespec="seconds"),
                    range_end.isoformat(timespec="seconds"),
                    report_type,
                    content,
                    provider,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            return int(cursor.lastrowid)
