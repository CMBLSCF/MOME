from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStatusBar,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.analyzers.providers import provider_label
from app.collectors.retention import cleanup_old_screenshots
from app.core.config import ConfigStore
from app.core.schedule import capture_schedule_description, is_within_capture_schedule
from app.db.database import Database
from app.services.capture_service import CaptureService
from app.services.event_service import EventService
from app.services.summary_service import SummaryService
from app.ui.settings_page import SettingsPage
from app.ui.summary_page import SummaryPage
from app.ui.timeline_page import TimelinePage
from app.ui.workers import FunctionWorker
from app.version import __version__

logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"WorkLog Agent {__version__}")
        self.resize(1180, 760)
        self._allow_close = False
        self._last_schedule_active: bool | None = None
        self._last_idle_active: bool | None = None
        self.thread_pool = QThreadPool.globalInstance()
        self._workers: set[FunctionWorker] = set()

        self.config_store = ConfigStore()
        self.db = Database()
        self.capture_service = CaptureService(self.db, self.config_store)
        self.event_service = EventService(self.db)
        self.summary_service = SummaryService(self.db, self.config_store)

        self.status_label = QLabel("正在记录")
        self.pause_button = QPushButton("暂停记录")
        self.pause_button.clicked.connect(self.toggle_pause)
        capture_button = QPushButton("立即记录")
        capture_button.clicked.connect(lambda: self.start_capture(manual=True))
        header_layout = QHBoxLayout()
        header_layout.addWidget(QLabel("状态："))
        header_layout.addWidget(self.status_label)
        header_layout.addStretch()
        header_layout.addWidget(capture_button)
        header_layout.addWidget(self.pause_button)
        header = QWidget()
        header.setLayout(header_layout)

        self.tabs = QTabWidget()
        self.timeline_page = TimelinePage(self.db, self.event_service)
        self.summary_page = SummaryPage()
        self.settings_page = SettingsPage(self.config_store)
        self.tabs.addTab(self.timeline_page, "今日工作")
        self.tabs.addTab(self.summary_page, "总结中心")
        self.tabs.addTab(self.settings_page, "设置")

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.addWidget(header)
        layout.addWidget(self.tabs)
        self.setCentralWidget(container)
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("数据保存在本机用户目录。")

        self.timeline_page.request_capture.connect(lambda: self.start_capture(manual=True))
        self.summary_page.request_summary.connect(self.start_summary)
        self.settings_page.settings_saved.connect(self.apply_settings)

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(lambda: self.start_capture(manual=False))

        self.schedule_timer = QTimer(self)
        self.schedule_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.schedule_timer.setInterval(10_000)
        self.schedule_timer.timeout.connect(lambda: self.refresh_recording_state(trigger_capture=True))

        self.tray_icon = self._create_tray()
        self.apply_settings()
        self.schedule_timer.start()
        self.tray_icon.show()
        self._apply_style()

        config = self.config_store.load()
        if config.start_minimized:
            QTimer.singleShot(0, self.hide)
        QTimer.singleShot(20_000, lambda: self.start_capture(manual=False))
        self.start_cleanup()

    def _create_tray(self) -> QSystemTrayIcon:
        icon = QIcon(self._make_icon())
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("WorkLog Agent")
        menu = QMenu()
        show_action = QAction("显示主窗口", self)
        show_action.triggered.connect(self.show_normal)
        self.tray_pause_action = QAction("暂停记录", self)
        self.tray_pause_action.triggered.connect(self.toggle_pause)
        capture_action = QAction("立即记录", self)
        capture_action.triggered.connect(lambda: self.start_capture(manual=True))
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit_app)
        menu.addAction(show_action)
        menu.addAction(self.tray_pause_action)
        menu.addAction(capture_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self.show_normal() if reason == QSystemTrayIcon.DoubleClick else None)
        return tray

    @staticmethod
    def _make_icon() -> QPixmap:
        pixmap = QPixmap(64, 64)
        pixmap.fill(QColor("#2563eb"))
        painter = QPainter(pixmap)
        painter.setPen(QColor("white"))
        font = painter.font()
        font.setBold(True)
        font.setPointSize(28)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignCenter, "W")
        painter.end()
        return pixmap

    def apply_settings(self) -> None:
        config = self.config_store.load()
        self.timer.setInterval(config.capture_interval_minutes * 60 * 1000)
        if config.llm_provider == "local":
            mode = "本地规则"
        elif config.cloud_image_upload_enabled and config.llm_supports_vision:
            mode = f"{provider_label(config.llm_provider)} / {config.llm_model}（截图+总结）"
        else:
            mode = f"本地规则分析截图；{provider_label(config.llm_provider)} / {config.llm_model} 仅用于总结"
        self.refresh_recording_state(trigger_capture=False)
        self.statusBar().showMessage(
            f"{capture_schedule_description(config)}；采集间隔 {config.capture_interval_minutes} 分钟；"
            f"当前生效：{mode}"
        )

    def refresh_recording_state(self, trigger_capture: bool = False) -> None:
        config = self.config_store.load()
        schedule_active = is_within_capture_schedule(config, datetime.now())
        previous_schedule_active = self._last_schedule_active
        self._last_schedule_active = schedule_active

        if self.capture_service.paused:
            self.timer.stop()
            self.status_label.setText("已手动暂停")
            self.pause_button.setText("继续记录")
            self.tray_pause_action.setText("继续记录")
            return

        self.pause_button.setText("暂停记录")
        self.tray_pause_action.setText("暂停记录")
        if not schedule_active:
            self.timer.stop()
            self.status_label.setText("非记录时段")
            self._last_idle_active = None
            if trigger_capture and previous_schedule_active is True:
                self.statusBar().showMessage("已离开设定的记录时间，自动记录已关闭。", 8000)
            return

        idle_state = self.capture_service.get_idle_state()
        if not idle_state.supported:
            self.timer.stop()
            self.status_label.setText("空闲检测异常，已安全暂停")
            self._last_idle_active = None
            if trigger_capture:
                self.statusBar().showMessage(
                    f"无法读取电脑空闲时间，已停止自动记录：{idle_state.error}",
                    8000,
                )
            return

        idle_active = idle_state.seconds >= config.idle_threshold_minutes * 60
        previous_idle_active = self._last_idle_active
        self._last_idle_active = idle_active
        if idle_active:
            self.timer.stop()
            affected = self.capture_service.reconcile_idle_period(idle_state)
            idle_minutes = max(config.idle_threshold_minutes, int(idle_state.seconds // 60))
            self.status_label.setText(f"空闲暂停（{idle_minutes} 分钟无操作）")
            if affected:
                self.timeline_page.refresh()
            if trigger_capture and previous_idle_active is not True:
                self.statusBar().showMessage(
                    "达到空闲暂停阈值，已停止采集，并清理本次空闲期间产生的自动记录。",
                    8000,
                )
            return

        self.capture_service.clear_idle_period()
        if not self.timer.isActive():
            self.timer.start()
        self.status_label.setText("正在记录")

        if trigger_capture and previous_idle_active is True:
            self.statusBar().showMessage("检测到电脑操作，自动记录已恢复。", 8000)
        elif trigger_capture and previous_schedule_active is False:
            self.statusBar().showMessage("已进入设定的记录时间，自动记录已开启。", 8000)
            self.start_capture(manual=False)

    def toggle_pause(self) -> None:
        paused = self.capture_service.toggle_paused()
        if paused:
            self.refresh_recording_state(trigger_capture=False)
            self.statusBar().showMessage("已手动暂停自动记录。", 8000)
        else:
            self.refresh_recording_state(trigger_capture=False)
            config = self.config_store.load()
            if is_within_capture_schedule(config):
                self.statusBar().showMessage("已继续自动记录。", 8000)
            else:
                self.statusBar().showMessage("已取消手动暂停；到达设定时间后将自动开始记录。", 8000)

    def start_capture(self, manual: bool) -> None:
        if not manual:
            config = self.config_store.load()
            if self.capture_service.paused or not is_within_capture_schedule(config):
                self.refresh_recording_state(trigger_capture=False)
                return
        self.statusBar().showMessage("正在采集并分析当前工作……")
        worker = FunctionWorker(self.capture_service.capture_once, manual)
        worker.signals.result.connect(self.on_capture_result)
        worker.signals.error.connect(lambda err: self.statusBar().showMessage("采集线程异常"))
        self._start_worker(worker)

    def on_capture_result(self, result) -> None:
        self.statusBar().showMessage(result.message, 8000)
        if result.status in {"idle", "idle_unavailable"}:
            self.refresh_recording_state(trigger_capture=False)
            self.timeline_page.refresh()
        if result.status in {"created", "extended"}:
            self.timeline_page.refresh()
            config = self.config_store.load()
            if config.show_notifications and result.status == "created":
                self.tray_icon.showMessage("WorkLog Agent", result.message, QSystemTrayIcon.Information, 2500)

    def start_summary(self, start, end, report_type: str) -> None:
        worker = FunctionWorker(self.summary_service.generate, start, end, report_type)
        worker.signals.result.connect(self.summary_page.set_result)
        worker.signals.error.connect(self.summary_page.set_error)
        self._start_worker(worker)

    def start_cleanup(self) -> None:
        retention = self.config_store.load().screenshot_retention_days
        worker = FunctionWorker(cleanup_old_screenshots, retention)
        self._start_worker(worker)

    def _start_worker(self, worker: FunctionWorker) -> None:
        self._workers.add(worker)
        worker.signals.finished.connect(lambda w=worker: self._workers.discard(w))
        self.thread_pool.start(worker)

    def show_normal(self) -> None:
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        if self._allow_close:
            event.accept()
        else:
            event.ignore()
            self.hide()
            if self.config_store.load().show_notifications:
                self.tray_icon.showMessage(
                    "WorkLog Agent",
                    "程序仍在系统托盘中运行。",
                    QSystemTrayIcon.Information,
                    2000,
                )

    def quit_app(self) -> None:
        self._allow_close = True
        self.tray_icon.hide()
        QApplication.quit()

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget { background: #f7f8fb; color: #18212f; font-size: 13px; }
            QTabWidget::pane { border: 1px solid #dce2ea; background: white; border-radius: 8px; }
            QTabBar::tab { padding: 10px 18px; background: #e9edf3; margin-right: 2px; }
            QTabBar::tab:selected { background: white; color: #2563eb; font-weight: 600; }
            QPushButton { background: #2563eb; color: white; border: none; border-radius: 5px; padding: 7px 13px; }
            QPushButton:hover { background: #1d4ed8; }
            QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDateEdit, QDateTimeEdit {
                background: white; border: 1px solid #ccd4df; border-radius: 4px; padding: 5px;
            }
            QTableWidget { background: white; alternate-background-color: #f7f9fc; gridline-color: #e6eaf0; }
            QHeaderView::section { background: #eef2f7; padding: 7px; border: none; border-right: 1px solid #dfe5ec; }
            QGroupBox { border: 1px solid #dce2ea; border-radius: 7px; margin-top: 10px; padding: 10px; background: white; }
            QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px; font-weight: 600; }
            """
        )
