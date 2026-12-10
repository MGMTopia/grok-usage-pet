"""Place Tk windows inside the nearest display's usable work area."""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class WorkArea:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def position(self, x: int, y: int, width: int, height: int) -> tuple[int, int]:
        return max(self.left, min(x, self.right - width)), max(self.top, min(y, self.bottom - height))

    def fit(self, x: int, y: int, width: int, height: int) -> tuple[int, int, int, int]:
        width, height = min(width, self.width), min(height, self.height)
        return width, height, *self.position(x, y, width, height)


def _windows_work_area(x: int, y: int) -> WorkArea | None:
    import ctypes
    from ctypes import wintypes

    class MonitorInfo(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("monitor", wintypes.RECT),
            ("work", wintypes.RECT),
            ("flags", wintypes.DWORD),
        ]

    user = ctypes.WinDLL("user32", use_last_error=True)
    monitor_from_point = user.MonitorFromPoint
    monitor_from_point.argtypes = (wintypes.POINT, wintypes.DWORD)
    monitor_from_point.restype = wintypes.HANDLE
    get_monitor_info = user.GetMonitorInfoW
    get_monitor_info.argtypes = (wintypes.HANDLE, ctypes.POINTER(MonitorInfo))
    get_monitor_info.restype = wintypes.BOOL
    monitor = monitor_from_point(wintypes.POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
    info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    if monitor and get_monitor_info(monitor, ctypes.byref(info)):
        rect = info.work
        area = WorkArea(rect.left, rect.top, rect.right, rect.bottom)
        if area.width > 0 and area.height > 0:
            return area
    return None


def work_area(widget, x: int, y: int) -> WorkArea:
    if sys.platform == "win32":
        try:
            area = _windows_work_area(x, y)
        except OSError:
            area = None
        if area is not None:
            return area
    return WorkArea(0, 0, widget.winfo_screenwidth(), widget.winfo_screenheight())


def geometry(width: int, height: int, x: int, y: int) -> str:
    # A leading plus tells Tk that even a negative offset is an absolute position.
    return f"{width}x{height}+{x}+{y}"
