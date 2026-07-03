from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class IdleState:
    """Snapshot of the current user's input-idle state."""

    seconds: float
    supported: bool
    error: str = ""


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def _elapsed_from_32bit_ticks(current_tick: int, last_input_tick: int) -> int:
    """Return elapsed milliseconds while handling the DWORD tick counter wrap."""

    return ((int(current_tick) & 0xFFFFFFFF) - (int(last_input_tick) & 0xFFFFFFFF)) & 0xFFFFFFFF


def _elapsed_from_64bit_tick(current_tick: int, last_input_tick: int) -> int:
    """Expand LASTINPUTINFO's 32-bit tick into the current 64-bit tick epoch."""

    current = int(current_tick)
    last_low = int(last_input_tick) & 0xFFFFFFFF
    last = (current & ~0xFFFFFFFF) | last_low
    if last > current:
        last -= 1 << 32
    return max(0, current - last)


def get_idle_state() -> IdleState:
    """Read Windows input-idle time without signed GetTickCount overflow.

    LASTINPUTINFO.dwTime is a 32-bit tick count. ctypes otherwise assumes a
    signed C int return type for GetTickCount/GetTickCount64, which can make the
    value negative on long-running computers and incorrectly report zero idle
    time. Explicit return types and wrap-safe arithmetic prevent that failure.
    """

    if os.name != "nt":
        return IdleState(0.0, False, "当前系统不支持 Windows 空闲时间检测")

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        get_last_input = user32.GetLastInputInfo
        get_last_input.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
        get_last_input.restype = wintypes.BOOL

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not get_last_input(ctypes.byref(info)):
            error_code = ctypes.get_last_error()
            return IdleState(0.0, False, f"GetLastInputInfo 失败（错误码 {error_code}）")

        get_tick_count64 = getattr(kernel32, "GetTickCount64", None)
        if get_tick_count64 is not None:
            get_tick_count64.argtypes = []
            get_tick_count64.restype = ctypes.c_ulonglong
            elapsed_ms = _elapsed_from_64bit_tick(get_tick_count64(), info.dwTime)
        else:
            # Very old Windows fallback. Explicit DWORD avoids ctypes' signed-int default.
            get_tick_count = kernel32.GetTickCount
            get_tick_count.argtypes = []
            get_tick_count.restype = wintypes.DWORD
            elapsed_ms = _elapsed_from_32bit_ticks(get_tick_count(), info.dwTime)

        return IdleState(elapsed_ms / 1000.0, True)
    except Exception as exc:  # Automatic capture should fail closed when idle cannot be verified.
        return IdleState(0.0, False, f"空闲时间检测异常：{type(exc).__name__}: {exc}")


def idle_seconds() -> float:
    """Backward-compatible numeric API."""

    return get_idle_state().seconds
