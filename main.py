from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from app.core.logging_config import setup_logging
from app.ui.main_window import MainWindow


def main() -> int:
    setup_logging()
    app = QApplication(sys.argv)
    app.setApplicationName("WorkLog Agent")
    app.setOrganizationName("WorkLogAgent")
    app.setQuitOnLastWindowClosed(False)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None, "系统托盘不可用", "当前系统无法使用系统托盘，程序将保持主窗口运行。")
        app.setQuitOnLastWindowClosed(True)

    window = MainWindow()
    if not window.config_store.load().start_minimized:
        window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
