from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(slots=True)
class WindowInfo:
    handle: int
    application: str
    process_name: str
    title: str
    left: int = 0
    top: int = 0
    right: int = 0
    bottom: int = 0

    @property
    def bbox(self) -> tuple[int, int, int, int] | None:
        if self.right > self.left and self.bottom > self.top:
            return self.left, self.top, self.right, self.bottom
        return None


@dataclass(slots=True)
class AnalysisResult:
    project: str = "未分类"
    project_type: str = "未识别"
    activity_type: str = "其他"
    task: str = "无法确定"
    action: str = ""
    result: str = ""
    blocker: str = ""
    confidence: float = 0.3
    sensitive: bool = False
    evidence: list[str] = field(default_factory=list)


@dataclass(slots=True)
class WorkEvent:
    id: int | None
    start_time: datetime
    end_time: datetime
    application: str
    process_name: str
    window_title: str
    project: str
    activity_type: str
    task: str
    project_type: str = "未识别"
    action: str = ""
    result: str = ""
    blocker: str = ""
    screenshot_path: str = ""
    image_hash: str = ""
    confidence: float = 0.0
    sensitive: bool = False
    source: str = "automatic"
    analyzer: str = "unknown"
    analysis_error: str = ""
    evidence: list[str] = field(default_factory=list)
    user_corrected: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(slots=True)
class CaptureResult:
    status: str
    message: str
    event_id: int | None = None
