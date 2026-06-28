from __future__ import annotations

from app.core.config import AppConfig
from app.models import WindowInfo


def exclusion_reason(window: WindowInfo, config: AppConfig) -> str | None:
    process = window.process_name.lower().strip()
    title = window.title.lower().strip()

    if process in set(config.excluded_processes):
        return f"应用 {window.process_name} 位于隐私黑名单"

    for keyword in config.excluded_window_keywords:
        if keyword and keyword in title:
            return f"窗口标题包含隐私关键词：{keyword}"

    if not title and window.handle == 0:
        return "未检测到有效活动窗口"

    return None
