from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageGrab

from app.core.paths import screenshots_dir
from app.models import WindowInfo


class ScreenshotCollector:
    def capture(self, window: WindowInfo) -> tuple[Path, Image.Image]:
        day_dir = screenshots_dir() / datetime.now().strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        filename = datetime.now().strftime("%H-%M-%S-%f") + ".jpg"
        path = day_dir / filename

        bbox = window.bbox
        try:
            image = ImageGrab.grab(bbox=bbox, all_screens=True) if bbox else ImageGrab.grab(all_screens=True)
        except Exception:
            image = ImageGrab.grab(all_screens=True)

        if image.mode != "RGB":
            image = image.convert("RGB")
        image.save(path, format="JPEG", quality=78, optimize=True)
        return path, image
