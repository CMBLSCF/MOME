from __future__ import annotations

from app.analyzers.base import ActivityAnalyzer, ReportSummarizer
from app.analyzers.local import LocalActivityAnalyzer, LocalReportSummarizer
from app.analyzers.providers import provider_label
from app.core.config import AppConfig
from app.core.credentials import get_api_key


def _remote_settings(config: AppConfig) -> tuple[str, str, str, str, int] | None:
    if config.llm_provider == "local":
        return None
    api_key = get_api_key(config.llm_provider)
    if not api_key or not config.llm_model:
        return None
    return (
        api_key,
        config.llm_model,
        config.llm_base_url,
        provider_label(config.llm_provider),
        config.llm_timeout_seconds,
    )


def create_activity_analyzer(config: AppConfig) -> ActivityAnalyzer:
    settings = _remote_settings(config)
    if settings:
        from app.analyzers.compatible_provider import CompatibleActivityAnalyzer

        return CompatibleActivityAnalyzer(
            *settings,
            include_image=(
                config.cloud_image_upload_enabled
                and config.llm_supports_vision
            ),
        )
    return LocalActivityAnalyzer(config)


def create_report_summarizer(config: AppConfig) -> ReportSummarizer:
    settings = _remote_settings(config)
    if settings:
        from app.analyzers.compatible_provider import CompatibleReportSummarizer

        return CompatibleReportSummarizer(*settings)
    return LocalReportSummarizer()
