from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

import psutil

from app.models import WindowInfo


class ActiveWindowCollector:
    def __init__(self) -> None:
        if os.name == "nt":
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

    def get(self) -> WindowInfo:
        if os.name != "nt":
            return WindowInfo(0, "Unknown", "unknown", "当前平台暂不支持活动窗口识别")

        user32 = ctypes.windll.user32
        hwnd = int(user32.GetForegroundWindow())
        if not hwnd:
            return WindowInfo(0, "Unknown", "unknown", "")

        length = user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process_name = "unknown"
        application = "Unknown"
        try:
            process = psutil.Process(pid.value)
            process_name = process.name()
            application = process_name.rsplit(".", 1)[0]
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

        rect = wintypes.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
        else:
            left = top = right = bottom = 0

        return WindowInfo(
            handle=hwnd,
            application=application,
            process_name=process_name,
            title=title,
            left=left,
            top=top,
            right=right,
            bottom=bottom,
        )
