from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.core.paths import exports_dir


def export_markdown(content: str, report_type: str, target: Path | None = None) -> Path:
    if target is None:
        safe_type = "".join(ch for ch in report_type if ch.isalnum() or ch in "-_中文日报周报总结")
        target = exports_dir() / f"{safe_type or '工作总结'}_{datetime.now():%Y%m%d_%H%M%S}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target
