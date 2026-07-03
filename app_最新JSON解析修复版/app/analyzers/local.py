from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from app.analyzers.base import ActivityAnalyzer, ReportSummarizer
from app.core.config import AppConfig
from app.models import AnalysisResult, WindowInfo, WorkEvent

PROCESS_TYPES = {
    "code.exe": ("代码开发", "正在使用 Visual Studio Code"),
    "devenv.exe": ("代码开发", "正在使用 Visual Studio"),
    "pycharm64.exe": ("代码开发", "正在使用 PyCharm"),
    "idea64.exe": ("代码开发", "正在使用 IntelliJ IDEA"),
    "winword.exe": ("文档编写", "正在编辑 Word 文档"),
    "excel.exe": ("数据分析", "正在处理 Excel 表格"),
    "powerpnt.exe": ("文档编写", "正在制作演示文稿"),
    "outlook.exe": ("邮件处理", "正在处理邮件"),
    "chrome.exe": ("资料阅读", "正在使用浏览器"),
    "msedge.exe": ("资料阅读", "正在使用浏览器"),
    "firefox.exe": ("资料阅读", "正在使用浏览器"),
    "cmd.exe": ("问题排查", "正在使用命令行"),
    "powershell.exe": ("问题排查", "正在使用 PowerShell"),
    "windowsterminal.exe": ("问题排查", "正在使用终端"),
    "wechat.exe": ("会议沟通", "正在进行沟通"),
    "teams.exe": ("会议沟通", "正在使用 Teams"),
    "zoom.exe": ("会议沟通", "正在参加会议"),
}


class LocalActivityAnalyzer(ActivityAnalyzer):
    name = "local"

    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def _project_from_rules(self, window: WindowInfo) -> str:
        haystack = f"{window.process_name} {window.application} {window.title}".lower()
        for rule in self.config.project_rules:
            keyword = str(rule.get("contains", "")).strip().lower()
            project = str(rule.get("project", "")).strip()
            if keyword and project and keyword in haystack:
                return project
        return "未分类"

    def analyze(self, screenshot_path: Path, window: WindowInfo) -> AnalysisResult:
        activity_type, action = PROCESS_TYPES.get(
            window.process_name.lower(), ("其他", f"正在使用 {window.application}")
        )
        title = window.title.strip()
        task = title if title else action
        if len(task) > 120:
            task = task[:117] + "..."
        evidence = [f"活动应用：{window.process_name}"]
        if title:
            evidence.append(f"窗口标题：{title}")
        return AnalysisResult(
            project=self._project_from_rules(window),
            project_type="未识别",
            activity_type=activity_type,
            task=task,
            action=action,
            confidence=0.55 if title else 0.35,
            evidence=evidence,
        )


class LocalReportSummarizer(ReportSummarizer):
    name = "local"

    def summarize(self, events: list[WorkEvent], report_type: str) -> str:
        if not events:
            return "# 工作总结\n\n所选时间范围内没有可用的工作记录。"

        grouped: dict[tuple[str, str], list[WorkEvent]] = defaultdict(list)
        for event in events:
            grouped[(event.project_type or "未识别", event.project or "未分类")].append(event)

        total = sum((event.end_time - event.start_time for event in events), timedelta())
        lines = [f"# {report_type}", "", f"> 记录 {len(events)} 项工作活动，累计约 {self._duration(total)}。", ""]
        lines.append("## 一、工作进展")
        lines.append("")
        for (project_type, project), project_events in grouped.items():
            if project_type and project_type != "未识别":
                lines.append(f"### {project_type}｜{project}")
            else:
                lines.append(f"### {project}")
            seen: set[str] = set()
            for event in project_events:
                item = event.task.strip() or event.action.strip() or "未命名工作"
                if item in seen:
                    continue
                seen.add(item)
                duration = self._duration(event.end_time - event.start_time)
                suffix = f"（约 {duration}）" if duration else ""
                lines.append(f"- {item}{suffix}")
                if event.result.strip():
                    lines.append(f"  - 结果：{event.result.strip()}")
            lines.append("")

        blockers = [e.blocker.strip() for e in events if e.blocker.strip()]
        lines.extend(["## 二、问题与风险", ""])
        if blockers:
            for blocker in dict.fromkeys(blockers):
                lines.append(f"- {blocker}")
        else:
            lines.append("- 当前记录中未发现明确的问题或阻塞项。")

        lines.extend([
            "",
            "## 三、下一步计划",
            "",
            "- 对今日记录进行核对，补充可量化成果和待办事项。",
            "- 继续推进未完成任务，并在完成后记录结果。",
            "",
            "> 说明：本报告由本地规则根据应用、窗口标题和用户修订内容生成。",
        ])
        return "\n".join(lines)

    @staticmethod
    def _duration(value: timedelta) -> str:
        minutes = max(0, round(value.total_seconds() / 60))
        hours, remain = divmod(minutes, 60)
        if hours and remain:
            return f"{hours} 小时 {remain} 分钟"
        if hours:
            return f"{hours} 小时"
        return f"{remain} 分钟"
