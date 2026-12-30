"""macOS foreground activation and desktop permission checks."""

from __future__ import annotations

import AppKit
import Quartz

from ..errors import DesktopPermissionError
from ..models import Rect
from .types import WindowInfo


def is_topmost(_handle: int) -> bool:
    return False


def set_topmost(_handle: int) -> bool:
    return False


def clear_topmost(_handle: int) -> bool:
    return False


def redraw(target: WindowInfo) -> None:
    bring_to_front(target)


def bring_to_front(target: WindowInfo) -> bool:
    if target.process_id is None:
        return False
    application = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(
        target.process_id
    )
    if application is None:
        return False
    return bool(
        application.activateWithOptions_(
            AppKit.NSApplicationActivateIgnoringOtherApps
        )
    )


def refresh_window(target: WindowInfo) -> None:
    bring_to_front(target)


def _intersects(bounds, target: WindowInfo) -> bool:
    x, y = bounds.get("X", 0), bounds.get("Y", 0)
    w, h = bounds.get("Width", 0), bounds.get("Height", 0)
    return (x < target.left + target.width and target.left < x + w
            and y < target.top + target.height and target.top < y + h)


def is_occluded(target: WindowInfo) -> bool:
    """小程序窗口是否被前面的普通窗口压住（或已不在屏幕上）。

    macOS 没有置顶，用户切到别的应用后抓屏就会抓到别的窗口。
    窗口列表按前到后排列，遇到目标窗口之前出现的相交窗口就是遮挡。
    """
    raw = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID,
    ) or []
    for item in raw:
        if item.get(Quartz.kCGWindowNumber) == target.handle:
            return False
        if item.get(Quartz.kCGWindowLayer) != 0:
            continue
        if (item.get(Quartz.kCGWindowAlpha) or 0) <= 0.01:
            continue
        if _intersects(item.get(Quartz.kCGWindowBounds) or {}, target):
            return True
    return True


def console_hwnd() -> int:
    return 0


def window_rect(_handle: int) -> tuple[int, int, int, int] | None:
    return None


def move_console_aside(
    _avoid: Rect,
) -> tuple[bool, tuple[int, int, int, int] | None]:
    return False, None


def restore_console(_rect: tuple[int, int, int, int] | None) -> None:
    return None


def ensure_desktop_permissions() -> None:
    missing = []
    if not Quartz.CGPreflightScreenCaptureAccess():
        missing.append("屏幕录制")
    if not Quartz.CGPreflightPostEventAccess():
        missing.append("辅助功能")
    if missing:
        names = "、".join(missing)
        raise DesktopPermissionError(
            f"缺少 macOS 权限：{names}。请在“系统设置 > 隐私与安全性”中"
            "向运行本程序的终端授予权限，然后退出并重新打开终端。"
        )
