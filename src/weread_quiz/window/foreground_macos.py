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
