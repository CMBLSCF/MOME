from __future__ import annotations

from datetime import datetime, time, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.services.export_service import export_markdown


class SummaryPage(QWidget):
    request_summary = Signal(object, object, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        today = QDate.currentDate()
        self.start_date = QDateEdit(today)
        self.start_date.setCalendarPopup(True)
        self.end_date = QDateEdit(today)
        self.end_date.setCalendarPopup(True)
        self.report_type = QComboBox()
        self.report_type.addItems(["工作日报", "工作周报", "阶段工作总结"])
        self.report_type.currentTextChanged.connect(self._apply_type_range)

        generate_btn = QPushButton("生成总结")
        generate_btn.clicked.connect(self.generate)
        export_btn = QPushButton("导出 Markdown")
        export_btn.clicked.connect(self.export)
        copy_btn = QPushButton("复制全文")
        copy_btn.clicked.connect(self.copy_text)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("开始日期"))
        controls.addWidget(self.start_date)
        controls.addWidget(QLabel("结束日期"))
        controls.addWidget(self.end_date)
        controls.addWidget(QLabel("类型"))
        controls.addWidget(self.report_type)
        controls.addStretch()
        controls.addWidget(generate_btn)
        controls.addWidget(export_btn)
        controls.addWidget(copy_btn)

        self.status_label = QLabel("从数据库中的结构化工作事件生成报告，不会重新读取全部截图。")
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("生成的日报或周报会显示在这里，你可以继续修改。")

        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self.status_label)
        layout.addWidget(self.editor)

    def _apply_type_range(self, text: str) -> None:
        if text == "工作日报":
            self.start_date.setDate(self.end_date.date())
        elif text == "工作周报":
            self.start_date.setDate(self.end_date.date().addDays(-6))

    def generate(self) -> None:
        start_q = self.start_date.date()
        end_q = self.end_date.date()
        start = datetime.combine(start_q.toPython(), time.min)
        end = datetime.combine(end_q.toPython(), time.min) + timedelta(days=1)
        if end <= start:
            QMessageBox.warning(self, "日期错误", "结束日期不能早于开始日期。")
            return
        self.status_label.setText("正在生成总结……")
        self.request_summary.emit(start, end, self.report_type.currentText())

    def set_result(self, result: tuple[str, str]) -> None:
        content, provider = result
        self.editor.setPlainText(content)
        self.status_label.setText(f"生成完成，使用分析器：{provider}")

    def set_error(self, message: str) -> None:
        self.status_label.setText("生成失败")
        QMessageBox.critical(self, "生成失败", message[-1200:])

    def export(self) -> None:
        content = self.editor.toPlainText().strip()
        if not content:
            QMessageBox.information(self, "提示", "请先生成或填写总结内容。")
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "导出工作总结",
            f"{self.report_type.currentText()}_{datetime.now():%Y%m%d}.md",
            "Markdown (*.md);;Text (*.txt)",
        )
        if not filename:
            return
        path = export_markdown(content, self.report_type.currentText(), Path(filename))
        self.status_label.setText(f"已导出：{path}")

    def copy_text(self) -> None:
        self.editor.selectAll()
        self.editor.copy()
        cursor = self.editor.textCursor()
        cursor.clearSelection()
        self.editor.setTextCursor(cursor)
        self.status_label.setText("已复制到剪贴板")
