from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from app.analyzers.base import ActivityAnalyzer, ReportSummarizer
from app.core.prompt_store import PromptStore
from app.models import AnalysisResult, WindowInfo, WorkEvent


class OpenAICompatibleClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        provider_name: str,
        timeout_seconds: int = 90,
    ) -> None:
        if not api_key:
            raise ValueError(f"缺少 {provider_name} API 密钥")
        if not model.strip():
            raise ValueError("模型名称不能为空")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("缺少 openai 依赖，请重新运行安装脚本。") from exc

        kwargs: dict[str, Any] = {
            "api_key": api_key,
            "timeout": max(10, min(600, int(timeout_seconds))),
        }
        if base_url.strip():
            kwargs["base_url"] = base_url.strip()
        self.client = OpenAI(**kwargs)
        self.model = model.strip()
        self.provider_name = provider_name

    def chat(self, messages: list[dict[str, Any]], *, temperature: float = 0.1) -> str:
        request: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": max(0.0, min(2.0, float(temperature))),
        }
        try:
            response = self.client.chat.completions.create(**request)
        except Exception as exc:
            # Some compatible/reasoning endpoints reject temperature.
            if "temperature" not in str(exc).lower():
                raise
            request.pop("temperature", None)
            response = self.client.chat.completions.create(**request)
        if not response.choices:
            raise ValueError("模型没有返回任何候选结果")
        content = response.choices[0].message.content
        return self._content_to_text(content).strip()

    def test_connection(self) -> str:
        text = self.chat(
            [{"role": "user", "content": "请只回复：连接成功"}],
            temperature=0,
        )
        return text or "连接成功"

    def test_vision(self) -> str:
        image = Image.new("RGB", (96, 64), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((10, 10, 42, 42), fill="black")
        draw.text((50, 22), "OK", fill="black")
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=85)
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        text = self.chat(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "这是图片输入连通性测试。请只回复：图片连接成功"},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                        },
                    ],
                }
            ],
            temperature=0,
        )
        return text or "图片连接成功"

    @staticmethod
    def _content_to_text(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            pieces: list[str] = []
            for item in content:
                if isinstance(item, dict):
                    value = item.get("text") or item.get("content")
                else:
                    value = getattr(item, "text", None) or getattr(item, "content", None)
                if value:
                    pieces.append(str(value))
            return "\n".join(pieces)
        return str(content or "")


class CompatibleActivityAnalyzer(ActivityAnalyzer):
    name = "openai_compatible"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        provider_name: str,
        timeout_seconds: int = 90,
        *,
        include_image: bool = True,
        prompt_store: PromptStore | None = None,
    ) -> None:
        self.model = model.strip()
        self.provider_name = provider_name
        self.include_image = bool(include_image)
        self.prompt_store = prompt_store or PromptStore()
        self.remote = OpenAICompatibleClient(
            api_key=api_key,
            model=model,
            base_url=base_url,
            provider_name=provider_name,
            timeout_seconds=timeout_seconds,
        )

    def analyze(self, screenshot_path: Path, window: WindowInfo) -> AnalysisResult:
        metadata = (
            f"应用：{window.application}\n"
            f"进程：{window.process_name}\n"
            f"窗口标题：{window.title}"
        )
        user_content: str | list[dict[str, Any]]
        if self.include_image:
            encoded = base64.b64encode(screenshot_path.read_bytes()).decode("ascii")
            user_content = [
                {"type": "text", "text": metadata},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                },
            ]
        else:
            user_content = (
                f"以下仅包含活动窗口元数据，没有上传截图。请仅据此判断：\n{metadata}"
            )

        text = self.remote.chat(
            [
                {"role": "system", "content": self.prompt_store.activity_prompt()},
                {"role": "user", "content": user_content},
            ],
            temperature=0.1,
        )
        payload = self._parse_json(text)
        return AnalysisResult(
            project=str(payload.get("project") or "未分类")[:100],
            project_type=str(payload.get("project_type") or "未识别")[:60],
            activity_type=str(payload.get("activity_type") or "其他")[:30],
            task=str(payload.get("task") or "无法确定")[:300],
            action=str(payload.get("action") or "")[:500],
            result=str(payload.get("result") or "")[:500],
            blocker=str(payload.get("blocker") or "")[:500],
            confidence=max(0.0, min(1.0, float(payload.get("confidence", 0.3)))),
            sensitive=bool(payload.get("sensitive", False)),
            evidence=[
                str(item)[:300]
                for item in payload.get("evidence", [])
                if str(item).strip()
            ][:10],
        )

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any]:
        cleaned = text.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", cleaned, flags=re.S)
            if not match:
                raise ValueError("模型未返回有效 JSON")
            payload = json.loads(match.group(0))
        if not isinstance(payload, dict):
            raise ValueError("模型返回结果不是 JSON 对象")
        return payload


class CompatibleReportSummarizer(ReportSummarizer):
    name = "openai_compatible"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        provider_name: str,
        timeout_seconds: int = 90,
        *,
        prompt_store: PromptStore | None = None,
    ) -> None:
        self.model = model.strip()
        self.provider_name = provider_name
        self.prompt_store = prompt_store or PromptStore()
        self.remote = OpenAICompatibleClient(
            api_key=api_key,
            model=model,
            base_url=base_url,
            provider_name=provider_name,
            timeout_seconds=timeout_seconds,
        )

    def summarize(self, events: list[WorkEvent], report_type: str) -> str:
        data = [
            {
                "start": event.start_time.isoformat(timespec="minutes"),
                "end": event.end_time.isoformat(timespec="minutes"),
                "project": event.project,
                "project_type": event.project_type,
                "activity_type": event.activity_type,
                "task": event.task,
                "action": event.action,
                "result": event.result,
                "blocker": event.blocker,
                "confidence": event.confidence,
            }
            for event in events
        ]
        system_prompt, report_format = self.prompt_store.report_prompts(report_type)
        user_prompt = (
            f"报告类型：{report_type}\n\n"
            f"必须遵循的输出格式：\n{report_format}\n\n"
            f"结构化工作事件：\n{json.dumps(data, ensure_ascii=False)}"
        )
        return self.remote.chat(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
        )
