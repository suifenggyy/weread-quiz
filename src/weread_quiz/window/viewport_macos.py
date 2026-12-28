"""Locate the portrait mini-program surface embedded in the WeChat window."""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from ..capture import grab_screen
from ..dpi import BASELINE_WIDTH
from ..errors import WindowNotFound
from ..models import Rect
from .types import WindowInfo

_REFERENCE_HEIGHT = 788
_DARK_THRESHOLD = 65
_MAX_ANALYSIS_WIDTH = 1000
_MIN_HEIGHT_RATIO = 0.3
_MIN_COMPONENT_DENSITY = 0.2
_MIN_COMPONENT_WIDTH_RATIO = 0.45
_MAX_COMPONENT_WIDTH_RATIO = 1.1


def find_portrait_viewport(image: Image.Image, host: Rect) -> Rect | None:
    """Find a dark portrait surface near the selected WeChat window."""
    scale = min(1.0, _MAX_ANALYSIS_WIDTH / image.width)
    analysis_size = (
        max(1, round(image.width * scale)),
        max(1, round(image.height * scale)),
    )
    analysis = image.resize(analysis_size, Image.Resampling.BILINEAR)
    gray = cv2.cvtColor(np.asarray(analysis), cv2.COLOR_RGB2GRAY)
    mask = (gray < _DARK_THRESHOLD).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)

    host_center_x = host.left + host.width / 2
    host_center_y = host.top + host.height / 2
    candidates: list[tuple[float, Rect]] = []
    for x, y, width, height, area in stats[1:count]:
        left = round(x / scale)
        top = round(y / scale)
        right = round((x + width) / scale)
        bottom = round((y + height) / scale)
        component_width = right - left
        component_height = bottom - top
        if component_height < image.height * _MIN_HEIGHT_RATIO:
            continue
        width_ratio = component_width / component_height
        if not _MIN_COMPONENT_WIDTH_RATIO <= width_ratio <= _MAX_COMPONENT_WIDTH_RATIO:
            continue
        if area / (width * height) < _MIN_COMPONENT_DENSITY:
            continue

        center_x = (left + right) / 2
        center_y = (top + bottom) / 2
        if not (
            host.left <= center_x <= host.left + host.width
            and host.top <= center_y <= host.top + host.height
        ):
            continue

        viewport_width = round(component_height * BASELINE_WIDTH / _REFERENCE_HEIGHT)
        viewport_left = round(center_x - viewport_width / 2)
        if (
            viewport_left < 0
            or top < 0
            or viewport_left + viewport_width > image.width
            or bottom > image.height
        ):
            continue
        region = Rect(
            left=viewport_left,
            top=top,
            width=viewport_width,
            height=component_height,
        )
        distance = (
            abs(center_x - host_center_x) / max(host.width, 1)
            + abs(center_y - host_center_y) / max(host.height, 1)
        )
        score = area / (width * height) - 0.25 * distance
        candidates.append((score, region))

    return max(candidates, key=lambda item: item[0])[1] if candidates else None


_MINIPROGRAM_TITLE = "微信读书"


def _is_dedicated_miniprogram_window(window: WindowInfo) -> bool:
    """独立的「微信读书」小程序窗口本身就是竖屏画面，无需再做暗区检测。"""
    return (window.title.strip() == _MINIPROGRAM_TITLE
            and 0 < window.width < window.height)


def resolve_capture_region(window: WindowInfo) -> Rect:
    """Return the embedded mini-program region or fail before any click."""
    if _is_dedicated_miniprogram_window(window):
        # 暗区连通域会把窗口外的深色内容（深色 IDE、壁纸）连进来，
        # 得到偏大的区域，导致所有固定坐标的像素判据错位。
        return window.to_rect()
    viewport = find_portrait_viewport(grab_screen(), window.to_rect())
    if viewport is None:
        raise WindowNotFound(
            "无法在微信窗口内自动定位竖屏小程序画面。"
            "请让微信读书小程序窗口完整显示且不要被其他窗口遮挡，再重试。"
        )
    return viewport
