from __future__ import annotations

import time

from app.core.paths import screenshots_dir


def cleanup_old_screenshots(retention_days: int) -> int:
    if retention_days < 0:
        return 0
    root = screenshots_dir()
    cutoff = time.time() - retention_days * 86400
    removed = 0
    for path in root.rglob("*.jpg"):
        try:
            if retention_days == 0 or path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
                removed += 1
        except OSError:
            continue
    for directory in sorted((p for p in root.rglob("*") if p.is_dir()), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass
    return removed
