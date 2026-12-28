"""Platform-neutral window metadata."""

from __future__ import annotations

from dataclasses import dataclass

from ..models import Rect


@dataclass(frozen=True)
class WindowInfo:
    """Snapshot of a visible application window."""

    handle: int
    title: str
    left: int = 0
    top: int = 0
    width: int = 0
    height: int = 0
    process_id: int | None = None
    owner_name: str = ""

    @property
    def hwnd(self) -> int:
        """Compatibility alias for the Windows window handle."""
        return self.handle

    @property
    def area(self) -> int:
        return self.width * self.height

    def to_rect(self) -> Rect:
        return Rect(left=self.left, top=self.top, width=self.width, height=self.height)
