"""每日一答像素判据：题号带、题干渲染、答后揭示态及同题校验。"""
from __future__ import annotations

import numpy as np
from PIL import Image

from .buttons import (
    _BUTTON_LEFT,
    _BUTTON_RIGHT,
    _OPTION_BOTTOM,
    _OPTION_TOP,
    find_option_buttons,
)
from ..errors import WqError

# 题干所在的纵向区间。Daily 的题干在 y200..300，区别于 PK 的 y250..345。
_STEM_BAND = (200, 300)

# 二值化阈值：只把足够亮的像素算作"文字"
_STEM_WHITE = 180

_STEM_CHANGE_THRESHOLD = 500

_BUTTON_HEIGHT = 45


_STEM_TEXT_BAND = (225, 290)

_STEM_TEXT_MIN_PIXELS = 100


def stem_text_pixels(image: Image.Image) -> int:
    """题干正文区（不含题号行）的白色像素数。"""
    arr = np.asarray(image.convert("L"))
    top, bottom = _STEM_TEXT_BAND
    band = arr[top : min(bottom, arr.shape[0]), _BUTTON_LEFT:_BUTTON_RIGHT]
    if band.size == 0:
        return 0
    return int((band >= _STEM_WHITE).sum())


def has_rendered_stem(image: Image.Image) -> bool:
    """检查题干正文区是否有足够文字像素，排除空白但帧差稳定的半渲染画面。"""
    return stem_text_pixels(image) >= _STEM_TEXT_MIN_PIXELS


def stem_mask(image: Image.Image) -> np.ndarray:
    arr = np.asarray(image.convert("L"))
    top, bottom = _STEM_BAND
    band = arr[top : min(bottom, arr.shape[0]), _BUTTON_LEFT:_BUTTON_RIGHT]
    return band >= _STEM_WHITE


def stem_change_count(before: Image.Image, after: Image.Image) -> int:
    mask_a = stem_mask(before)
    mask_b = stem_mask(after)
    if mask_a.shape != mask_b.shape:
        return max(mask_a.size, mask_b.size)
    return int(np.count_nonzero(mask_a != mask_b))


def is_new_question(before: Image.Image, after: Image.Image) -> bool:
    return stem_change_count(before, after) > _STEM_CHANGE_THRESHOLD


def is_question_stable(before: Image.Image, after: Image.Image) -> bool:
    """相邻候选帧的题干、按钮布局和选项文字是否稳定。"""
    if before.size != after.size or is_new_question(before, after):
        return False
    try:
        previous = find_option_buttons(before)
        current = find_option_buttons(after)
    except WqError:
        return False
    return len(previous) == len(current) and all(
        abs(a.center_y - b.center_y) <= 2
        and _same_option_text(before, a, after, b)
        for a, b in zip(previous, current)
    )


def is_question_screen(image: Image.Image) -> bool:
    """是不是"正在答题"的界面。"""
    if not has_progress_line(image):
        return False
    try:
        return len(find_option_buttons(image)) >= 2
    except WqError:
        return False


# 答后高亮的颜色判据。daily 的高亮是**青色**（正确项，RGB 约 13,193,255）
# 或**红色**（错误项），不是 PK 的青绿色 —— PK 的绿色判据在 daily 上
# 会同时误报（入口页）和漏报（真实揭示帧），见设计文档方案 1。
_HIGHLIGHT_BLUE_MIN = 150      # B > 150
_HIGHLIGHT_BLUE_OVER_R = 30    # B > R + 30
_HIGHLIGHT_RED_MIN = 130       # R > 130
_HIGHLIGHT_RED_OVER_GB = 30    # R > G + 30 且 R > B + 30
_HIGHLIGHT_ROW_PIXELS = 100    # 一行里超过这么多彩色像素才算"有按钮被染色"
_HIGHLIGHT_MIN_ROWS = 30       # 至少这么多行


def has_answer_reveal(image: Image.Image) -> bool:
    """检查选项区的大面积青色或红色高亮；揭示态不能作为下一题返回。"""
    arr = np.asarray(image.convert("RGB"))
    height = arr.shape[0]
    top, bottom = _OPTION_TOP, min(_OPTION_BOTTOM, height)
    if bottom <= top:
        return False
    region = arr[top:bottom, _BUTTON_LEFT:_BUTTON_RIGHT]
    R = region[:, :, 0].astype(int)
    G = region[:, :, 1].astype(int)
    B = region[:, :, 2].astype(int)
    bright = (R + G + B) / 3
    blue = (B > _HIGHLIGHT_BLUE_MIN) & (B > R + _HIGHLIGHT_BLUE_OVER_R) & (bright > 110) & (bright < 220)
    red = (R > _HIGHLIGHT_RED_MIN) & (R > G + _HIGHLIGHT_RED_OVER_GB) & (R > B + _HIGHLIGHT_RED_OVER_GB)
    highlighted = blue | red
    return bool((highlighted.sum(axis=1) > _HIGHLIGHT_ROW_PIXELS).sum() >= _HIGHLIGHT_MIN_ROWS)


_PROGRESS_WHITE = 180
_PROGRESS_MIN_PIXELS = 100
# 题号行字小且短（实测 300..384 像素）；大字标题/题干一行都在 1200 以上。
_PROGRESS_MAX_PIXELS = 1000
# 题号行（"第2题 · 共12题"）位置不固定：Windows 在 y201..209，macOS 窗口更高、
# 卡片还会倾斜，实测在 y214..225。像 PK 一样动态找：倒计时和等级徽标之下，
# 第一条"矮的亮字行"就是题号。题干字更大（行高 ≥19），复活页标题在 y274 之后。
_PROGRESS_SEARCH = (188, 245)
_PROGRESS_ROW_MIN = 8
_PROGRESS_HEIGHT = (5, 16)


def _white_row_counts(image: Image.Image) -> np.ndarray:
    arr = np.asarray(image.convert("L"))
    return (arr[:, _BUTTON_LEFT:_BUTTON_RIGHT] >= _PROGRESS_WHITE).sum(axis=1)


def _text_runs(rows: np.ndarray, top: int, bottom: int,
               minimum: int = _PROGRESS_ROW_MIN) -> list[tuple[int, int]]:
    """[top, bottom) 内连续亮行的区间（含两端），相隔 ≤2 行的空隙视为同一行字。"""
    runs: list[tuple[int, int]] = []
    for y in range(max(0, top), min(bottom, rows.shape[0])):
        if rows[y] < minimum:
            continue
        if runs and y - runs[-1][1] <= 3:
            runs[-1] = (runs[-1][0], y)
        else:
            runs.append((y, y))
    return runs


def find_progress_band(image: Image.Image) -> tuple[int, int] | None:
    """题号行的纵向区间（含两端）；找不到返回 None。只看几何，不做 OCR 语义确认。"""
    rows = _white_row_counts(image)
    low, high = _PROGRESS_HEIGHT
    # 等级徽标"LV.5"也是矮亮字（macOS 实测 95 像素，贴着阈值），取最亮的一条。
    best, best_pixels = None, _PROGRESS_MIN_PIXELS - 1
    for top, bottom in _text_runs(rows, _PROGRESS_SEARCH[0], _PROGRESS_SEARCH[1] + high):
        if top >= _PROGRESS_SEARCH[1]:
            break
        pixels = int(rows[top:bottom + 1].sum())
        if (low <= bottom - top + 1 <= high and pixels <= _PROGRESS_MAX_PIXELS
                and pixels > best_pixels):
            best, best_pixels = (top, bottom), pixels
    return best


def has_progress_line(image: Image.Image) -> bool:
    """有没有题号行；这是几何预筛，不是 OCR 语义确认。"""
    return find_progress_band(image) is not None


def _row_runs(rows: np.ndarray, offset: int, minimum: int) -> list[str]:
    runs, start = [], None
    for index, value in enumerate(list(rows) + [0]):
        if value >= minimum and start is None:
            start = index
        elif value < minimum and start is not None:
            runs.append(f"{start + offset}-{index - 1 + offset}")
            start = None
    return runs


def gate_diagnostics(image: Image.Image) -> str:
    """把首题门控用到的几何量写成一行日志，事后只看记录也能判断哪一关没过。"""
    import cv2

    rgb = np.asarray(image.convert("RGB"))
    gray = np.asarray(image.convert("L"))
    width, height = image.size
    rows = _white_row_counts(image)
    progress = find_progress_band(image)
    text_runs = [f"{a}-{b}:{int(rows[a:b + 1].sum())}"
                 for a, b in _text_runs(rows, 150, min(320, height), 10)]
    region = rgb[:, _BUTTON_LEFT:_BUTTON_RIGHT].astype(np.int16)
    R, G, B = region[:, :, 0], region[:, :, 1], region[:, :, 2]
    bright = (R + G + B) / 3
    fill = (bright > 40) & (bright < 105) & (B > 50) & (B > R + 5)
    contours, _ = cv2.findContours(fill.astype(np.uint8), cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    boxes = sorted(cv2.boundingRect(c) for c in contours)
    boxes = [f"{x + _BUTTON_LEFT},{y},{w}x{h}" for x, y, w, h in boxes if w >= 100 and h >= 15]
    # 选项区中线的颜色采样：按钮配色若因色彩空间偏移不满足 B>R+5，在这里能看出来。
    samples = [f"{y}:{tuple(int(v) for v in rgb[y, width // 2 - 60])}"
               for y in range(_OPTION_TOP, min(_OPTION_BOTTOM, height), 35)]
    try:
        buttons = str(len(find_option_buttons(image)))
    except WqError as exc:
        buttons = f"0({str(exc)[:16]})"
    return (f"尺寸{width}×{height} 题号行={progress or '无'} "
            f"亮行(起-止:像素)={','.join(text_runs) or '无'} 题干像素={stem_text_pixels(image)} "
            f"按钮={buttons} 揭示={has_answer_reveal(image)} "
            f"蓝灰块={';'.join(boxes[:8]) or '无'} 采样={' '.join(samples)}")


# 点击前复核时，按钮内文字掩码允许的差异像素数。
#
_SAME_TEXT_TOLERANCE = 8
# 点击身份校验独立于动画稳定阈值，题干和题号的小幅改变也不能放行。
_SAME_STEM_TOLERANCE = 8


def _same_option_text(before, previous, after, current) -> bool:
    """稳定门控和点击复核共用按钮内文字掩码，动画中文字变化不能放行。"""
    masks = []
    for image, box in ((before, previous), (after, current)):
        interior = image.crop((box.left + 8, box.top + 6,
                               box.right - 8, box.bottom - 6))
        masks.append(np.asarray(interior.convert("L")) >= _STEM_WHITE)
    return (masks[0].shape == masks[1].shape
            and int(np.count_nonzero(masks[0] != masks[1])) <= _SAME_TEXT_TOLERANCE)


def is_same_question(before: Image.Image, after: Image.Image) -> bool:
    """点击前的身份校验：题干、按钮布局、按钮内文字都没变。"""
    if not has_progress_line(before) or not has_progress_line(after):
        return False
    if not is_question_stable(before, after):
        return False
    if stem_change_count(before, after) > _SAME_STEM_TOLERANCE:
        return False
    try:
        previous = find_option_buttons(before)
        current = find_option_buttons(after)
    except WqError:
        return False
    for a, b in zip(previous, current):
        if any(abs(getattr(a, name) - getattr(b, name)) > 2
               for name in ("left", "top", "width", "height")):
            return False
    return True
