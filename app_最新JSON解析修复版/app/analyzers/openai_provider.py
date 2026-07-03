"""向后兼容模块。

0.2.0 起统一通过 OpenAI 兼容 Chat Completions 接口接入不同厂商。
旧代码若仍导入 OpenAIActivityAnalyzer / OpenAIReportSummarizer，可继续工作。
"""

from __future__ import annotations

from app.analyzers.compatible_provider import (
    CompatibleActivityAnalyzer,
    CompatibleReportSummarizer,
)


class OpenAIActivityAnalyzer(CompatibleActivityAnalyzer):
    def __init__(self, api_key: str, model: str) -> None:
        super().__init__(api_key, model, "https://api.openai.com/v1", "OpenAI")


class OpenAIReportSummarizer(CompatibleReportSummarizer):
    def __init__(self, api_key: str, model: str) -> None:
        super().__init__(api_key, model, "https://api.openai.com/v1", "OpenAI")
