from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "WorkLogAgent"


def data_dir() -> Path:
    override = os.getenv("WORKLOG_DATA_DIR")
    if override:
        root = Path(override).expanduser().resolve()
    elif os.name == "nt":
        root = Path(os.getenv("LOCALAPPDATA", Path.home())) / APP_NAME
    else:
        root = Path.home() / ".worklog_agent"
    root.mkdir(parents=True, exist_ok=True)
    return root


def screenshots_dir() -> Path:
    path = data_dir() / "screenshots"
    path.mkdir(parents=True, exist_ok=True)
    return path


def exports_dir() -> Path:
    path = data_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_dir() / "worklog.db"


def settings_path() -> Path:
    return data_dir() / "settings.json"


def prompts_path() -> Path:
    return data_dir() / "prompts.json"


def log_path() -> Path:
    return data_dir() / "worklog_agent.log"
