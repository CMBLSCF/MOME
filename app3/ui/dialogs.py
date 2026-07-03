from __future__ import annotations

from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)

from app.models import WorkEvent

ACTIVITY_TYPES = [
    "代码开发", "实验运行", "文档编写", "资料阅读", "数据分析",
    "会议沟通", "邮件处理", "项目管理", "问题排查", "其他",
]


class EventDialog(QDialog):
    def __init__(self, parent=None, event: WorkEvent | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑工作记录" if event else "添加工作记录")
        self.resize(560, 500)

        self.start_edit = QDateTimeEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.end_edit = QDateTimeEdit()
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        now = QDateTime.currentDateTime()
        self.start_edit.setDateTime(now.addSecs(-3600))
        self.end_edit.setDateTime(now)

        self.project_edit = QLineEdit()
        self.project_type_edit = QLineEdit()
        self.project_type_edit.setPlaceholderText("可由 AI 自动识别，也可手动修正")
        self.type_combo = QComboBox()
        self.type_combo.addItems(ACTIVITY_TYPES)
        self.task_edit = QLineEdit()
        self.action_edit = QPlainTextEdit()
        self.result_edit = QPlainTextEdit()
        self.blocker_edit = QPlainTextEdit()

        form = QFormLayout()
        form.addRow("开始时间", self.start_edit)
        form.addRow("结束时间", self.end_edit)
        form.addRow("所属项目", self.project_edit)
        form.addRow("项目类型", self.project_type_edit)
        form.addRow("工作类型", self.type_combo)
        form.addRow("任务内容", self.task_edit)
        form.addRow("执行动作", self.action_edit)
        form.addRow("工作结果", self.result_edit)
        form.addRow("问题/阻塞", self.blocker_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        if event:
            self.start_edit.setDateTime(QDateTime(event.start_time))
            self.end_edit.setDateTime(QDateTime(event.end_time))
            self.project_edit.setText(event.project)
            self.project_type_edit.setText(event.project_type)
            index = self.type_combo.findText(event.activity_type)
            if index < 0:
                self.type_combo.addItem(event.activity_type)
                index = self.type_combo.count() - 1
            self.type_combo.setCurrentIndex(index)
            self.task_edit.setText(event.task)
            self.action_edit.setPlainText(event.action)
            self.result_edit.setPlainText(event.result)
            self.blocker_edit.setPlainText(event.blocker)

    def values(self) -> dict[str, object]:
        return {
            "start_time": self.start_edit.dateTime().toPython(),
            "end_time": self.end_edit.dateTime().toPython(),
            "project": self.project_edit.text(),
            "project_type": self.project_type_edit.text(),
            "activity_type": self.type_combo.currentText(),
            "task": self.task_edit.text(),
            "action": self.action_edit.toPlainText(),
            "result": self.result_edit.toPlainText(),
            "blocker": self.blocker_edit.toPlainText(),
        }
