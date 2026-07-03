from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.models import AnalysisResult, WindowInfo, WorkEvent


class ActivityAnalyzer(ABC):
    name = "base"

    @abstractmethod
    def analyze(self, screenshot_path: Path, window: WindowInfo) -> AnalysisResult:
        raise NotImplementedError


class ReportSummarizer(ABC):
    name = "base"

    @abstractmethod
    def summarize(self, events: list[WorkEvent], report_type: str) -> str:
        raise NotImplementedError
