from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.db.database import Database
from app.models import WorkEvent
from app.services.event_service import EventService
from app.ui.dialogs import EventDialog


class TimelinePage(QWidget):
    request_capture = Signal()

    def __init__(self, db: Database, event_service: EventService, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.event_service = event_service
        self._events: list[WorkEvent] = []

        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.dateChanged.connect(self.refresh)

        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.refresh)
        capture_btn = QPushButton("记录当前屏幕")
        capture_btn.clicked.connect(self.request_capture.emit)
        add_btn = QPushButton("手动添加")
        add_btn.clicked.connect(self.add_manual)
        edit_btn = QPushButton("编辑所选")
        edit_btn.clicked.connect(self.edit_selected)
        delete_btn = QPushButton("删除所选")
        delete_btn.clicked.connect(self.delete_selected)
        screenshot_btn = QPushButton("查看截图")
        screenshot_btn.clicked.connect(self.open_screenshot)

        top = QHBoxLayout()
        top.addWidget(QLabel("日期"))
        top.addWidget(self.date_edit)
        top.addWidget(refresh_btn)
        top.addStretch()
        top.addWidget(capture_btn)
        top.addWidget(add_btn)
        top.addWidget(edit_btn)
        top.addWidget(screenshot_btn)
        top.addWidget(delete_btn)

        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(
            [
                "开始", "结束", "应用", "项目", "项目类型",
                "工作类型", "任务", "结果", "分析方式", "置信度",
            ]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.Stretch)
        header.setSectionResizeMode(7, QHeaderView.Stretch)
        self.table.doubleClicked.connect(self.edit_selected)

        self.summary_label = QLabel()
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.summary_label)
        layout.addWidget(self.table)
        self.refresh()

    def selected_event(self) -> WorkEvent | None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._events):
            return None
        return self._events[row]

    def refresh(self, *_args) -> None:
        qdate = self.date_edit.date()
        target = date(qdate.year(), qdate.month(), qdate.day())
        self._events = self.db.list_events_for_date(target)
        self.table.setRowCount(len(self._events))
        for row, event in enumerate(self._events):
            values = [
                event.start_time.strftime("%H:%M"),
                event.end_time.strftime("%H:%M"),
                event.application,
                event.project,
                event.project_type,
                event.activity_type,
                event.task,
                event.result,
                event.analyzer,
                f"{event.confidence:.0%}",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                tooltip = value
                if col == 8 and event.analysis_error:
                    tooltip = f"{value}\n\n失败原因：{event.analysis_error}"
                item.setToolTip(tooltip)
                self.table.setItem(row, col, item)
        self.summary_label.setText(
            f"共 {len(self._events)} 条记录。‘分析方式’会明确显示云端模型、本地规则或失败回退。"
        )

    def add_manual(self) -> None:
        dialog = EventDialog(self)
        if dialog.exec() != QDialogAccepted:
            return
        values = dialog.values()
        self.event_service.add_manual(
            start_time=values["start_time"],
            end_time=values["end_time"],
            project=str(values["project"]),
            project_type=str(values["project_type"]),
            activity_type=str(values["activity_type"]),
            task=str(values["task"]),
            result=str(values["result"]),
            blocker=str(values["blocker"]),
        )
        self.refresh()

    def edit_selected(self, *_args) -> None:
        event = self.selected_event()
        if not event or event.id is None:
            QMessageBox.information(self, "提示", "请先选择一条记录。")
            return
        dialog = EventDialog(self, event)
        if dialog.exec() != QDialogAccepted:
            return
        values = dialog.values()
        self.db.update_event(event.id, start_time=values["start_time"], end_time=values["end_time"])
        self.event_service.update_from_user(
            event.id,
            project=str(values["project"]),
            project_type=str(values["project_type"]),
            activity_type=str(values["activity_type"]),
            task=str(values["task"]),
            action=str(values["action"]),
            result=str(values["result"]),
            blocker=str(values["blocker"]),
        )
        self.refresh()

    def delete_selected(self) -> None:
        event = self.selected_event()
        if not event or event.id is None:
            QMessageBox.information(self, "提示", "请先选择一条记录。")
            return
        answer = QMessageBox.question(self, "确认删除", f"确定删除“{event.task}”吗？")
        if answer == QMessageBox.Yes:
            self.db.soft_delete_event(event.id)
            self.refresh()

    def open_screenshot(self) -> None:
        event = self.selected_event()
        if not event or not event.screenshot_path:
            QMessageBox.information(self, "提示", "所选记录没有保留截图。")
            return
        path = Path(event.screenshot_path)
        if not path.exists():
            QMessageBox.warning(self, "截图不存在", "截图可能已按保留期限自动清理。")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


QDialogAccepted = QDialog.Accepted
