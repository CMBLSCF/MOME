from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

from PIL import Image

# The execution sandbox does not install the application's optional runtime
# dependency. A tiny stub is enough for testing the idle gate before hashing.
if "imagehash" not in sys.modules:
    sys.modules["imagehash"] = types.SimpleNamespace(
        phash=lambda image: "0000000000000000",
        hex_to_hash=lambda value: value,
    )

from app.collectors.idle import IdleState
from app.core.config import AppConfig
from app.models import WindowInfo
from app.services.capture_service import CaptureService


class FakeConfigStore:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def load(self) -> AppConfig:
        return self.config


class FakeDatabase:
    def __init__(self) -> None:
        self.reconcile_calls = 0
        self.insert_calls = 0

    def automatic_screenshot_paths_since(self, started_at):
        return []

    def reconcile_automatic_idle_period(self, started_at):
        self.reconcile_calls += 1
        return 0

    def latest_event(self):
        return None

    def insert_event(self, event):
        self.insert_calls += 1
        return 1


class FakeWindowCollector:
    def get(self) -> WindowInfo:
        return WindowInfo(1, "Editor", "editor.exe", "demo")


class FakeScreenshotCollector:
    def __init__(self, path: Path) -> None:
        self.path = path

    def capture(self, window):
        image = Image.new("RGB", (8, 8))
        image.save(self.path, format="JPEG")
        return self.path, image


class CaptureIdleGateTests(unittest.TestCase):
    def test_exact_threshold_blocks_before_capture(self) -> None:
        db = FakeDatabase()
        config = AppConfig(idle_threshold_minutes=5, schedule_enabled=False)
        service = CaptureService(db, FakeConfigStore(config))
        service.get_idle_state = lambda: IdleState(300.0, True)  # type: ignore[method-assign]

        result = service.capture_once(manual=False)

        self.assertEqual(result.status, "idle")
        self.assertEqual(db.reconcile_calls, 1)
        self.assertEqual(db.insert_calls, 0)

    def test_idle_rechecked_after_screenshot_to_close_worker_race(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_data_dir = os.environ.get("WORKLOG_DATA_DIR")
            os.environ["WORKLOG_DATA_DIR"] = tmp
            try:
                root = Path(tmp) / "screenshots"
                root.mkdir(parents=True, exist_ok=True)
                screenshot_path = root / "race.jpg"
                db = FakeDatabase()
                config = AppConfig(
                    idle_threshold_minutes=5,
                    min_window_stable_seconds=0,
                    schedule_enabled=False,
                )
                service = CaptureService(db, FakeConfigStore(config))
                service.window_collector = FakeWindowCollector()
                service.screenshot_collector = FakeScreenshotCollector(screenshot_path)
                states = iter((IdleState(299.0, True), IdleState(300.0, True)))
                service.get_idle_state = lambda: next(states)  # type: ignore[method-assign]

                result = service.capture_once(manual=False)

                self.assertEqual(result.status, "idle")
                self.assertFalse(screenshot_path.exists())
                self.assertEqual(db.insert_calls, 0)
            finally:
                if old_data_dir is None:
                    os.environ.pop("WORKLOG_DATA_DIR", None)
                else:
                    os.environ["WORKLOG_DATA_DIR"] = old_data_dir

    def test_unavailable_idle_detection_fails_closed(self) -> None:
        db = FakeDatabase()
        config = AppConfig(idle_threshold_minutes=5, schedule_enabled=False)
        service = CaptureService(db, FakeConfigStore(config))
        service.get_idle_state = lambda: IdleState(0.0, False, "api failed")  # type: ignore[method-assign]

        result = service.capture_once(manual=False)

        self.assertEqual(result.status, "idle_unavailable")
        self.assertEqual(db.insert_calls, 0)


if __name__ == "__main__":
    unittest.main()
