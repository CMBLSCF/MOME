from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from app.collectors.idle import _elapsed_from_32bit_ticks, _elapsed_from_64bit_tick
from app.db.database import Database
from app.models import WorkEvent


def make_event(start: datetime, end: datetime, source: str = "automatic") -> WorkEvent:
    return WorkEvent(
        id=None,
        start_time=start,
        end_time=end,
        application="Editor",
        process_name="editor.exe",
        window_title="test",
        project="demo",
        project_type="软件开发",
        activity_type="编码",
        task="test",
        source=source,
    )


class IdleTickMathTests(unittest.TestCase):
    def test_32bit_tick_wrap(self) -> None:
        # Last input was 32 ms before the DWORD counter wrapped.
        self.assertEqual(_elapsed_from_32bit_ticks(0x00000010, 0xFFFFFFF0), 32)

    def test_64bit_epoch_expansion(self) -> None:
        current = (3 << 32) + 0x10
        self.assertEqual(_elapsed_from_64bit_tick(current, 0xFFFFFFF0), 32)

    def test_long_running_machine_does_not_become_negative(self) -> None:
        current = (8 << 32) + 900_000
        last = 300_000
        self.assertEqual(_elapsed_from_64bit_tick(current, last), 600_000)


class IdleReconciliationTests(unittest.TestCase):
    def test_automatic_idle_records_are_removed_or_truncated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "worklog.db")
            cutoff = datetime(2026, 7, 4, 12, 0, 0)

            spanning_id = db.insert_event(
                make_event(cutoff - timedelta(minutes=5), cutoff + timedelta(minutes=5))
            )
            idle_auto_id = db.insert_event(
                make_event(cutoff + timedelta(minutes=1), cutoff + timedelta(minutes=1))
            )
            manual_id = db.insert_event(
                make_event(
                    cutoff + timedelta(minutes=2),
                    cutoff + timedelta(minutes=2),
                    source="manual_capture",
                )
            )
            old_id = db.insert_event(
                make_event(cutoff - timedelta(hours=1), cutoff - timedelta(minutes=30))
            )

            affected = db.reconcile_automatic_idle_period(cutoff)

            self.assertEqual(affected, 2)
            spanning = db.get_event(spanning_id)
            self.assertIsNotNone(spanning)
            self.assertEqual(spanning.end_time, cutoff)
            self.assertIsNone(db.get_event(idle_auto_id))
            self.assertIsNotNone(db.get_event(manual_id))
            self.assertIsNotNone(db.get_event(old_id))

    def test_reconciliation_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "worklog.db")
            cutoff = datetime(2026, 7, 4, 12, 0, 0)
            db.insert_event(make_event(cutoff + timedelta(seconds=1), cutoff + timedelta(seconds=1)))
            self.assertEqual(db.reconcile_automatic_idle_period(cutoff), 1)
            self.assertEqual(db.reconcile_automatic_idle_period(cutoff), 0)


if __name__ == "__main__":
    unittest.main()
