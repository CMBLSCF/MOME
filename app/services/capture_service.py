from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path

import imagehash

from app.analyzers.factory import create_activity_analyzer
from app.analyzers.local import LocalActivityAnalyzer
from app.analyzers.providers import provider_label
from app.collectors.active_window import ActiveWindowCollector
from app.collectors.idle import IdleState, get_idle_state
from app.collectors.screenshot import ScreenshotCollector
from app.core.config import AppConfig, ConfigStore
from app.core.paths import screenshots_dir
from app.core.schedule import is_within_capture_schedule
from app.db.database import Database
from app.models import CaptureResult, WorkEvent
from app.privacy import exclusion_reason

logger = logging.getLogger(__name__)


class CaptureService:
    def __init__(self, db: Database, config_store: ConfigStore) -> None:
        self.db = db
        self.config_store = config_store
        self.window_collector = ActiveWindowCollector()
        self.screenshot_collector = ScreenshotCollector()
        self._paused = False
        self._lock = threading.Lock()
        self._idle_lock = threading.Lock()
        self._last_window_signature = ""
        self._last_window_changed_at = datetime.now()

    @property
    def paused(self) -> bool:
        return self._paused

    def set_paused(self, value: bool) -> None:
        self._paused = bool(value)

    def toggle_paused(self) -> bool:
        self._paused = not self._paused
        return self._paused

    def get_idle_state(self) -> IdleState:
        return get_idle_state()

    def reconcile_idle_period(
        self,
        idle_state: IdleState,
        now: datetime | None = None,
    ) -> int:
        """Remove automatic records produced since the latest user input."""

        if not idle_state.supported:
            return 0
        current = now or datetime.now()
        idle_started_at = (
            current - timedelta(seconds=max(0.0, idle_state.seconds))
        ).replace(microsecond=0)
        # Run this reconciliation on every idle-state check. A capture worker may
        # have started just before the threshold and finish after the first cleanup.
        with self._idle_lock:
            screenshot_paths = self.db.automatic_screenshot_paths_since(idle_started_at)
            affected = self.db.reconcile_automatic_idle_period(idle_started_at)
            root = screenshots_dir().resolve()
            for raw_path in screenshot_paths:
                try:
                    path = Path(raw_path).expanduser().resolve()
                    if path.is_relative_to(root):
                        path.unlink(missing_ok=True)
                except (OSError, RuntimeError, ValueError):
                    logger.warning("Could not remove idle screenshot: %s", raw_path)
            return affected

    def clear_idle_period(self) -> None:
        # Kept as a small compatibility hook for the UI. No persistent idle
        # marker is needed because reconciliation is intentionally idempotent.
        return None

    def _automatic_idle_block(self, config: AppConfig) -> CaptureResult | None:
        idle_state = self.get_idle_state()
        if not idle_state.supported:
            logger.warning("Idle detection unavailable: %s", idle_state.error)
            return CaptureResult(
                "idle_unavailable",
                "无法确认电脑是否空闲，为避免误记录，自动采集已暂停",
            )
        if idle_state.seconds >= config.idle_threshold_minutes * 60:
            self.reconcile_idle_period(idle_state)
            return CaptureResult(
                "idle",
                f"已连续 {int(idle_state.seconds // 60)} 分钟无操作，自动记录已暂停",
            )
        return None

    def capture_once(self, manual: bool = False) -> CaptureResult:
        if not self._lock.acquire(blocking=False):
            return CaptureResult("busy", "已有采集任务正在运行")
        screenshot_path: Path | None = None
        try:
            config = self.config_store.load()
            if self._paused and not manual:
                return CaptureResult("paused", "记录已暂停")
            if not manual and not is_within_capture_schedule(config):
                return CaptureResult("outside_schedule", "当前不在设定的自动记录时间内")
            if not manual:
                idle_block = self._automatic_idle_block(config)
                if idle_block:
                    return idle_block

            window = self.window_collector.get()
            reason = exclusion_reason(window, config)
            if reason:
                return CaptureResult("excluded", reason)

            signature = f"{window.handle}|{window.process_name}|{window.title}"
            now = datetime.now()
            if signature != self._last_window_signature:
                self._last_window_signature = signature
                self._last_window_changed_at = now
                if not manual and config.min_window_stable_seconds > 0:
                    return CaptureResult("unstable", "活动窗口刚发生变化，等待稳定后再记录")
            elif (
                not manual
                and (now - self._last_window_changed_at).total_seconds()
                < config.min_window_stable_seconds
            ):
                return CaptureResult("unstable", "活动窗口尚未稳定")

            screenshot_path, image = self.screenshot_collector.capture(window)
            current_hash = str(imagehash.phash(image))
            latest = self.db.latest_event()

            if not manual:
                idle_block = self._automatic_idle_block(config)
                if idle_block:
                    screenshot_path.unlink(missing_ok=True)
                    return idle_block

            if (
                not manual
                and latest
                and self._can_extend_by_similarity(latest, current_hash, window.process_name, now, config)
            ):
                self.db.update_event(latest.id or 0, end_time=now)
                screenshot_path.unlink(missing_ok=True)
                return CaptureResult("extended", "画面变化很小，已延长上一条工作记录", latest.id)

            analyzer_name = "本地规则"
            analysis_error = ""
            try:
                analyzer = create_activity_analyzer(config)
                analysis = analyzer.analyze(screenshot_path, window)
                if analyzer.name == "openai_compatible":
                    analyzer_name = f"{provider_label(config.llm_provider)} / {config.llm_model}"
                else:
                    analyzer_name = "本地规则"
            except Exception as exc:
                logger.exception("LLM analysis failed; falling back to local analyzer")
                analysis_error = f"{type(exc).__name__}: {exc}"[:1000]
                analysis = LocalActivityAnalyzer(config).analyze(screenshot_path, window)
                analysis.evidence.append(f"云端分析失败，已回退本地规则：{analysis_error}")
                analysis.confidence = min(analysis.confidence, 0.45)
                analyzer_name = "本地规则（云端失败回退）"

            if not manual:
                idle_block = self._automatic_idle_block(config)
                if idle_block:
                    screenshot_path.unlink(missing_ok=True)
                    return idle_block

            stored_path = str(screenshot_path)
            if analysis.sensitive or not config.save_screenshots:
                screenshot_path.unlink(missing_ok=True)
                stored_path = ""

            # A new observation marks the end of the preceding recent activity.
            if latest and latest.id and now - latest.end_time <= timedelta(
                minutes=max(2, config.capture_interval_minutes * 2)
            ):
                self.db.update_event(latest.id, end_time=now)

            event = WorkEvent(
                id=None,
                start_time=now,
                end_time=now,
                application=window.application,
                process_name=window.process_name,
                window_title=window.title,
                project=analysis.project,
                project_type=analysis.project_type,
                activity_type=analysis.activity_type,
                task=analysis.task,
                action=analysis.action,
                result=analysis.result,
                blocker=analysis.blocker,
                screenshot_path=stored_path,
                image_hash=current_hash,
                confidence=analysis.confidence,
                sensitive=analysis.sensitive,
                source="manual_capture" if manual else "automatic",
                analyzer=analyzer_name,
                analysis_error=analysis_error,
                evidence=analysis.evidence,
            )
            event_id = self.db.insert_event(event)
            if analysis_error:
                message = f"已记录，但云端分析失败并回退本地规则：{analysis_error[:180]}"
            else:
                message = f"已生成新的工作记录（分析方式：{analyzer_name}）"
            return CaptureResult("created", message, event_id)
        except Exception as exc:
            logger.exception("Capture failed")
            if screenshot_path and screenshot_path.exists():
                try:
                    screenshot_path.unlink()
                except OSError:
                    pass
            return CaptureResult("error", f"采集失败：{exc}")
        finally:
            self._lock.release()

    @staticmethod
    def _can_extend_by_similarity(
        latest: WorkEvent,
        current_hash: str,
        process_name: str,
        now: datetime,
        config: AppConfig,
    ) -> bool:
        if not latest.image_hash or latest.process_name.lower() != process_name.lower():
            return False
        if now - latest.end_time > timedelta(minutes=max(config.auto_merge_minutes, 1)):
            return False
        try:
            distance = imagehash.hex_to_hash(latest.image_hash) - imagehash.hex_to_hash(current_hash)
        except (ValueError, TypeError):
            return False
        return distance <= config.image_hash_threshold
