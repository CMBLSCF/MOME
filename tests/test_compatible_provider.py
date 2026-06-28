from __future__ import annotations

from app.analyzers.compatible_provider import CompatibleActivityAnalyzer


def test_parse_json_accepts_markdown_fence():
    payload = CompatibleActivityAnalyzer._parse_json(
        '```json\n{"project":"项目A","confidence":0.8}\n```'
    )
    assert payload["project"] == "项目A"
    assert payload["confidence"] == 0.8


def test_parse_json_extracts_object_from_extra_text():
    payload = CompatibleActivityAnalyzer._parse_json(
        '分析结果如下：{"task":"编写代码","evidence":[]}。'
    )
    assert payload["task"] == "编写代码"
