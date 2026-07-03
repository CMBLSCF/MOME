from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from app.core.paths import prompts_path


DEFAULT_PROMPTS: dict[str, Any] = {
    "_editing_notes": [
        "本文件使用 JSON 格式，不能写 // 注释，字符串中的英文双引号需要写成 \\\"。",
        "修改并保存后，下一次截图分析或报告生成会立即读取，无需重启程序。",
        "activity_system_prompt 必须要求模型只返回 JSON，并保留 project、project_type、activity_type、task、action、result、blocker、confidence、sensitive、evidence 字段。",
        "project_type 由模型根据上下文自由概括，不需要也不应维护固定项目类型列表；无法判断时输出“未识别”。",
        "daily_report_format、weekly_report_format、stage_report_format 可自由修改 Markdown 标题和章节；建议保留 {report_type} 占位符。",
        "不要要求模型猜测未在工作记录中出现的成果、完成状态、指标、负责人或截止日期。",
    ],
    "activity_system_prompt": """你是个人工作日志提取助手。根据应用名称、进程名称、窗口标题以及可选的屏幕截图，提取用户当前明确正在进行的工作。

识别规则：
1. 只能使用输入中能够确认的信息，不得虚构项目、任务、成果、指标或完成状态。
2. project 表示能够识别出的具体项目、课题、客户事项、代码仓库、课程或文档主题；无法确认时填写“未分类”。
3. project_type 表示该项目的上层性质或类别。请根据实际上下文自由、简洁地概括，不要从预设枚举中选择，也不要为了分类而猜测；无法确认时填写“未识别”。
4. activity_type 只能从：代码开发、实验运行、文档编写、资料阅读、数据分析、会议沟通、邮件处理、项目管理、问题排查、其他 中选择。
5. task 描述当前具体任务；action 描述正在执行的动作；result 只填写已经明确出现的结果；blocker 只填写明确的问题或阻塞。
6. 发现密码、支付、身份信息、私人聊天等敏感内容时，将 sensitive 设为 true。
7. confidence 为 0 到 1 的数字；evidence 为支持判断的简短字符串数组。
8. 只输出一个合法 JSON 对象，不要输出 Markdown、解释、前后缀或代码围栏。

必须返回这些字段：
project, project_type, activity_type, task, action, result, blocker, confidence, sensitive, evidence。""",
    "report_common_system_prompt": """你是严谨的中文工作汇报助手。请依据输入的结构化工作事件生成可直接修改和汇报的 Markdown 报告。

共同规则：
1. 只使用工作事件中能够确认的信息，不得虚构成果、指标、完成状态、原因、负责人、截止日期或下一步承诺。
2. 不要把“打开某软件”“停留在某窗口”直接写成工作成果，应提炼其对应的真实任务；证据不足时使用谨慎表述。
3. 合并重复、连续或语义相同的记录，避免按截图逐条罗列。
4. 优先按项目类型和具体项目组织内容；project_type 为“未识别”时可忽略该标签。
5. 明确区分已完成、正在推进、问题风险和计划建议。没有依据的栏目写“暂无明确记录”，不要自行补造。
6. 语言专业、具体、克制，避免空话、套话和重复内容。
7. 严格遵循用户提示中给出的输出格式，只输出最终 Markdown 报告。""",
    "daily_report_prompt": """这是工作日报。重点反映所选单日内的实际工作：
1. 聚焦当天完成和推进的具体事项，不展开冗长项目背景。
2. 区分“今日已完成”“今日推进中”和“问题/阻塞”。
3. 相同任务的多条记录应合并为一条，并保留可确认的结果。
4. 下一步只写由未完成事项或明确阻塞自然推导出的下一工作日建议；没有依据时写“暂无明确记录”。
5. 总体保持简洁，适合当天向上级汇报。""",
    "daily_report_format": """# {report_type}

## 一、今日工作概览

## 二、今日完成事项

## 三、今日推进中事项

## 四、问题与阻塞

## 五、下一工作日建议

## 六、待补充确认信息""",
    "weekly_report_prompt": """这是工作周报。重点反映所选一周内的累计进展：
1. 不要按星期一到星期日机械罗列，应按项目类型和项目合并归纳。
2. 合并一周内重复出现的任务，说明累计推进情况和已经确认的阶段成果。
3. 突出本周的关键变化、完成节点、持续问题与风险。
4. 对尚未完成的事项保持真实状态，不得因为持续多日出现就写成已完成。
5. 下周计划只依据未完成任务、问题和已有工作方向提出；没有依据时写“暂无明确记录”。""",
    "weekly_report_format": """# {report_type}

## 一、本周工作概览

## 二、分项目工作进展

## 三、本周关键成果与节点

## 四、问题、风险与阻塞

## 五、下周工作建议

## 六、待补充确认信息""",
    "stage_report_prompt": """这是阶段工作总结。重点反映用户所选时间范围内的阶段性推进：
1. 围绕阶段目标、主要工作线和累计成果组织内容，不要简单拼接日报或周报。
2. 归纳关键里程碑、重要决策、解决的问题和可确认的阶段成果。
3. 可以概括阶段内的推进脉络，但不得编造原始计划、目标完成率或量化指标。
4. 明确仍在推进、尚未完成和存在风险的事项。
5. 下一阶段建议应从现有记录自然推导；没有依据时写“暂无明确记录”。""",
    "stage_report_format": """# {report_type}

## 一、阶段工作概览

## 二、主要工作线与累计进展

## 三、阶段成果与关键里程碑

## 四、主要问题、风险与遗留事项

## 五、下一阶段工作建议

## 六、待补充确认信息""",
}


class PromptStore:
    """Load editable prompts from the user's application data directory."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or prompts_path()

    def ensure_file(self) -> Path:
        if not self.path.exists():
            self._write(DEFAULT_PROMPTS)
        return self.path

    def load(self) -> dict[str, Any]:
        self.ensure_file()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"提示词文件 JSON 格式错误：第 {exc.lineno} 行，第 {exc.colno} 列：{exc.msg}"
            ) from exc
        except OSError as exc:
            raise ValueError(f"无法读取提示词文件：{exc}") from exc

        if not isinstance(raw, dict):
            raise ValueError("提示词文件最外层必须是 JSON 对象。")

        merged = deepcopy(DEFAULT_PROMPTS)
        merged.update(raw)

        # Compatibility with the first prompt patch, which used two shared keys.
        if "report_common_system_prompt" not in raw and isinstance(
            raw.get("report_system_prompt"), str
        ):
            merged["report_common_system_prompt"] = raw["report_system_prompt"]
        if isinstance(raw.get("report_format"), str):
            for key in (
                "daily_report_format",
                "weekly_report_format",
                "stage_report_format",
            ):
                if key not in raw:
                    merged[key] = raw["report_format"]

        required = (
            "activity_system_prompt",
            "report_common_system_prompt",
            "daily_report_prompt",
            "daily_report_format",
            "weekly_report_prompt",
            "weekly_report_format",
            "stage_report_prompt",
            "stage_report_format",
        )
        for key in required:
            value = merged.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"提示词字段 {key} 必须是非空字符串。")

        # Add newly introduced default keys while preserving all user edits.
        if any(key not in raw for key in DEFAULT_PROMPTS):
            saved = dict(raw)
            for key, value in DEFAULT_PROMPTS.items():
                saved.setdefault(key, value)
            if "report_common_system_prompt" not in raw and isinstance(
                raw.get("report_system_prompt"), str
            ):
                saved["report_common_system_prompt"] = raw["report_system_prompt"]
            if isinstance(raw.get("report_format"), str):
                for key in (
                    "daily_report_format",
                    "weekly_report_format",
                    "stage_report_format",
                ):
                    if key not in raw:
                        saved[key] = raw["report_format"]
            self._write(saved)

        return merged

    def activity_prompt(self) -> str:
        return str(self.load()["activity_system_prompt"]).strip()

    def report_prompts(self, report_type: str) -> tuple[str, str]:
        prompts = self.load()
        if "日报" in report_type:
            detail_key = "daily_report_prompt"
            format_key = "daily_report_format"
        elif "周报" in report_type:
            detail_key = "weekly_report_prompt"
            format_key = "weekly_report_format"
        else:
            detail_key = "stage_report_prompt"
            format_key = "stage_report_format"

        system_prompt = (
            f"{str(prompts['report_common_system_prompt']).strip()}\n\n"
            f"{str(prompts[detail_key]).strip()}"
        )
        report_format = str(prompts[format_key]).replace("{report_type}", report_type)
        return system_prompt, report_format.strip()

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp.replace(self.path)
