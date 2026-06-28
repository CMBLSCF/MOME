from __future__ import annotations

from datetime import datetime, timedelta

from app.db.database import Database
from app.models import WorkEvent


def test_insert_list_update_delete(tmp_path):
    db = Database(tmp_path / "test.db")
    now = datetime(2026, 6, 28, 9, 0)
    event_id = db.insert_event(
        WorkEvent(
            id=None,
            start_time=now,
            end_time=now + timedelta(minutes=30),
            application="VS Code",
            process_name="Code.exe",
            window_title="demo.py",
            project="测试项目",
            activity_type="代码开发",
            task="实现功能",
            analyzer="阿里云百炼 / 千问 Qwen / qwen3.7-plus",
        )
    )
    rows = db.list_events(now - timedelta(minutes=1), now + timedelta(hours=1))
    assert len(rows) == 1
    assert rows[0].id == event_id
    assert rows[0].analyzer.endswith("qwen3.7-plus")

    db.update_event(event_id, result="完成")
    assert db.get_event(event_id).result == "完成"

    db.soft_delete_event(event_id)
    assert db.get_event(event_id) is None
