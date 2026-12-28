"""macOS window enumeration through CoreGraphics."""

from __future__ import annotations

from Quartz import (
    CGWindowListCopyWindowInfo,
    kCGNullWindowID,
    kCGWindowBounds,
    kCGWindowLayer,
    kCGWindowName,
    kCGWindowNumber,
    kCGWindowOwnerName,
    kCGWindowOwnerPID,
    kCGWindowListOptionOnScreenOnly,
)

from .types import WindowInfo


def list_windows() -> list[WindowInfo]:
    """Return visible normal-layer windows in CoreGraphics desktop coordinates."""
    raw_windows = CGWindowListCopyWindowInfo(
        kCGWindowListOptionOnScreenOnly,
        kCGNullWindowID,
    ) or []
    windows: list[WindowInfo] = []
    for item in raw_windows:
        if item.get(kCGWindowLayer) != 0:
            continue
        bounds = item.get(kCGWindowBounds) or {}
        left = int(bounds.get("X", 0))
        top = int(bounds.get("Y", 0))
        width = int(bounds.get("Width", 0))
        height = int(bounds.get("Height", 0))
        if width <= 0 or height <= 0:
            continue
        handle = item.get(kCGWindowNumber)
        process_id = item.get(kCGWindowOwnerPID)
        if handle is None or process_id is None:
            continue
        windows.append(
            WindowInfo(
                handle=int(handle),
                title=str(item.get(kCGWindowName) or ""),
                left=left,
                top=top,
                width=width,
                height=height,
                process_id=int(process_id),
                owner_name=str(item.get(kCGWindowOwnerName) or ""),
            )
        )
    return windows
