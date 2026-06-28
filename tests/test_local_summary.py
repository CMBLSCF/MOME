from __future__ import annotations

from datetime import datetime, timedelta

from app.analyzers.local import LocalReportSummarizer
from app.models import WorkEvent


def test_local_summary_contains_project_and_result():
    start = datetime(2026, 6, 28, 9, 0)
    event = WorkEvent(
        id=1,
        start_time=start,
        end_time=start + timedelta(hours=1),
        application="VS Code",
        process_name="Code.exe",
        window_title="mssc.py",
        project="OVSS",
        activity_type="代码开发",
        task="修改 MSSC 模块",
        result="通过静态检查",
    )
    text = LocalReportSummarizer().summarize([event], "工作日报")
    assert "OVSS" in text
    assert "修改 MSSC 模块" in text
    assert "通过静态检查" in text
