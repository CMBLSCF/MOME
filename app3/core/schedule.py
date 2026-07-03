from __future__ import annotations

from datetime import datetime, time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.core.config import AppConfig


WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def normalize_hhmm(value: object, default: str) -> str:
    """Return a validated HH:MM string, falling back to *default* on bad input."""
    text = str(value or "").strip()
    try:
        parsed = datetime.strptime(text, "%H:%M").time()
    except ValueError:
        parsed = datetime.strptime(default, "%H:%M").time()
    return f"{parsed.hour:02d}:{parsed.minute:02d}"


def parse_hhmm(value: str) -> time:
    return datetime.strptime(value, "%H:%M").time()


def is_within_capture_schedule(config: "AppConfig", now: datetime | None = None) -> bool:
    """Whether automatic capture is allowed at *now*.

    For an overnight window such as 22:00-06:00, the selected weekday means
    the day on which the shift starts. Manual captures intentionally bypass
    this function.
    """
    if not config.schedule_enabled:
        return True

    weekdays = {int(day) for day in config.schedule_weekdays if 0 <= int(day) <= 6}
    if not weekdays:
        return False

    current = now or datetime.now()
    current_time = current.time().replace(second=0, microsecond=0)
    start = parse_hhmm(config.schedule_start_time)
    end = parse_hhmm(config.schedule_end_time)
    weekday = current.weekday()

    # Equal times mean the selected weekday is enabled for the full day.
    if start == end:
        return weekday in weekdays

    if start < end:
        return weekday in weekdays and start <= current_time < end

    # Overnight schedule: after the start on the selected day, or before the
    # end on the day immediately following a selected day.
    previous_weekday = (weekday - 1) % 7
    return (weekday in weekdays and current_time >= start) or (
        previous_weekday in weekdays and current_time < end
    )


def capture_schedule_description(config: "AppConfig") -> str:
    if not config.schedule_enabled:
        return "自动记录时间：全天"

    weekdays = sorted({int(day) for day in config.schedule_weekdays if 0 <= int(day) <= 6})
    days_text = "、".join(WEEKDAY_LABELS[day] for day in weekdays) or "未选择日期"
    start = config.schedule_start_time
    end = config.schedule_end_time
    if start == end:
        time_text = "全天"
    elif parse_hhmm(start) > parse_hhmm(end):
        time_text = f"{start}–次日 {end}"
    else:
        time_text = f"{start}–{end}"
    return f"自动记录时间：{days_text} {time_text}"
