from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from app.analyzers.providers import PROVIDER_PRESETS, get_provider_preset
from app.core.paths import settings_path
from app.core.schedule import normalize_hhmm


@dataclass(slots=True)
class AppConfig:
    capture_interval_minutes: int = 5
    idle_threshold_minutes: int = 10
    min_window_stable_seconds: int = 20
    save_screenshots: bool = True
    screenshot_retention_days: int = 7

    # Automatic capture schedule. Weekdays use datetime.weekday():
    # Monday=0 ... Sunday=6. Manual capture remains available at any time.
    schedule_enabled: bool = False
    schedule_start_time: str = "09:00"
    schedule_end_time: str = "18:00"
    schedule_weekdays: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4])

    # LLM settings. llm_base_url remains editable so future providers and private gateways
    # can be added without changing the application code.
    llm_provider: str = "local"
    llm_model: str = ""
    llm_base_url: str = ""
    llm_supports_vision: bool = False
    llm_timeout_seconds: int = 90
    cloud_image_upload_enabled: bool = False

    auto_merge_minutes: int = 10
    image_hash_threshold: int = 4
    excluded_processes: list[str] = field(
        default_factory=lambda: [
            "1password.exe",
            "keepass.exe",
            "keepassxc.exe",
            "bitwarden.exe",
        ]
    )
    excluded_window_keywords: list[str] = field(
        default_factory=lambda: ["密码", "password", "银行卡", "支付", "private browsing", "incognito"]
    )
    project_rules: list[dict[str, str]] = field(default_factory=list)
    start_minimized: bool = False
    show_notifications: bool = True

    def normalized(self) -> "AppConfig":
        self.capture_interval_minutes = max(1, min(120, int(self.capture_interval_minutes)))
        self.idle_threshold_minutes = max(1, min(240, int(self.idle_threshold_minutes)))
        self.min_window_stable_seconds = max(0, min(300, int(self.min_window_stable_seconds)))
        self.screenshot_retention_days = max(0, min(365, int(self.screenshot_retention_days)))
        self.schedule_enabled = bool(self.schedule_enabled)
        self.schedule_start_time = normalize_hhmm(self.schedule_start_time, "09:00")
        self.schedule_end_time = normalize_hhmm(self.schedule_end_time, "18:00")
        normalized_weekdays: list[int] = []
        for value in self.schedule_weekdays or []:
            try:
                day = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= day <= 6 and day not in normalized_weekdays:
                normalized_weekdays.append(day)
        self.schedule_weekdays = sorted(normalized_weekdays)
        self.auto_merge_minutes = max(0, min(240, int(self.auto_merge_minutes)))
        self.image_hash_threshold = max(0, min(64, int(self.image_hash_threshold)))
        self.llm_timeout_seconds = max(10, min(600, int(self.llm_timeout_seconds)))
        self.llm_provider = self.llm_provider if self.llm_provider in PROVIDER_PRESETS else "local"

        preset = get_provider_preset(self.llm_provider)
        self.llm_base_url = self.llm_base_url.strip() or preset.base_url
        if not self.llm_model.strip() and preset.models:
            self.llm_model = preset.models[0]
        self.llm_model = self.llm_model.strip()
        if self.llm_provider == "local":
            self.llm_supports_vision = False
        if not self.llm_supports_vision:
            self.cloud_image_upload_enabled = False

        self.excluded_processes = [x.strip().lower() for x in self.excluded_processes if x.strip()]
        self.excluded_window_keywords = [x.strip().lower() for x in self.excluded_window_keywords if x.strip()]
        return self


class ConfigStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or settings_path()

    def load(self) -> AppConfig:
        if not self.path.exists():
            config = AppConfig()
            self.save(config)
            return config
        try:
            raw: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return AppConfig()

        # Backward compatibility with 0.1.x settings.
        provider = str(raw.get("llm_provider", "local"))
        if provider == "openai" and "llm_supports_vision" not in raw:
            raw["llm_supports_vision"] = True
        if "llm_base_url" not in raw:
            raw["llm_base_url"] = get_provider_preset(provider).base_url

        allowed = set(AppConfig.__dataclass_fields__)
        config = AppConfig(**{key: value for key, value in raw.items() if key in allowed})
        return config.normalized()

    def save(self, config: AppConfig) -> None:
        config.normalized()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(asdict(config), ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.path)
