from __future__ import annotations

import logging
from datetime import datetime

from app.analyzers.factory import create_report_summarizer
from app.analyzers.local import LocalReportSummarizer
from app.core.config import ConfigStore
from app.db.database import Database

logger = logging.getLogger(__name__)


class SummaryService:
    def __init__(self, db: Database, config_store: ConfigStore) -> None:
        self.db = db
        self.config_store = config_store

    def generate(self, start: datetime, end: datetime, report_type: str) -> tuple[str, str]:
        events = self.db.list_events(start, end)
        config = self.config_store.load()
        summarizer = create_report_summarizer(config)
        try:
            content = summarizer.summarize(events, report_type)
            provider = summarizer.name
        except Exception:
            logger.exception("Report summarization failed; falling back to local")
            content = LocalReportSummarizer().summarize(events, report_type)
            provider = "local-fallback"
        self.db.save_summary(start, end, report_type, content, provider)
        return content, provider
