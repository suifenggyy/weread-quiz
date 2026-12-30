"""每日一答像素判据：题号带、题干渲染、答后揭示态及同题校验。"""
from __future__ import annotations

import numpy as np
from PIL import Image

from .buttons import (
    _BUTTON_LEFT,
    _BUTTON_RIGHT,
    find_option_buttons,
)
from . import layout
from .layout import find_progress_band
from ..errors import WqError

# 题干区、题号行、选项区的位置都由 layout 按结构找（窗口会缩放/拉高，不写死 y）。

# 二值化阈值：只把足够亮的像素算作"文字"
_STEM_WHITE = 180

_STEM_CHANGE_THRESHOLD = 500

_STEM_TEXT_MIN_PIXELS = 100


def _columns(image: Image.Image) -> slice:
    return slice(layout._px(image, _BUTTON_LEFT), layout._px(image, _BUTTON_RIGHT))


def stem_text_pixels(image: Image.Image) -> int:
    """题干正文区（题号行之下、首个按钮之上）的白色像素数。

    找不到题号行（被提示条盖住、还没画出来）时，退回题号行到按钮之间的兜底区。
    """
    area = layout.stem_area(image) or layout.stem_compare_area(image)
    arr = np.asarray(image.convert("L"))
    band = arr[area[0]:area[1], _columns(image)]
    if band.size == 0:
        return 0
    return int((band >= _STEM_WHITE).sum())


def has_rendered_stem(image: Image.Image) -> bool:
    """检查题干正文区是否有足够文字像素，排除空白但帧差稳定的半渲染画面。"""
    unit = layout.unit(image)
    return stem_text_pixels(image) >= _STEM_TEXT_MIN_PIXELS * unit * unit


def stem_mask(image: Image.Image, area: tuple[int, int] | None = None) -> np.ndarray:
    """题号行到首个按钮之间的亮字掩码；area 给定时按它裁（两帧比较要用同一块）。"""
    top, bottom = layout.stem_compare_area(image) if area is None else area
    arr = np.asarray(image.convert("L"))
    band = arr[top : min(bottom, arr.shape[0]), _columns(image)]
    return band >= _STEM_WHITE


def stem_change_count(before: Image.Image, after: Image.Image) -> int:
    # 两帧用同一块区域比：以前一帧的版面为准（换题后题干行数变了也照样比得出差异）。
    area = layout.stem_compare_area(before)
    mask_a = stem_mask(before, area)
    mask_b = stem_mask(after, area)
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
    top, bottom = layout.option_area(image)
    if bottom <= top:
        return False
    region = arr[top:bottom, _columns(image)]
    R = region[:, :, 0].astype(int)
    G = region[:, :, 1].astype(int)
    B = region[:, :, 2].astype(int)
    bright = (R + G + B) / 3
    blue = (B > _HIGHLIGHT_BLUE_MIN) & (B > R + _HIGHLIGHT_BLUE_OVER_R) & (bright > 110) & (bright < 220)
    red = (R > _HIGHLIGHT_RED_MIN) & (R > G + _HIGHLIGHT_RED_OVER_GB) & (R > B + _HIGHLIGHT_RED_OVER_GB)
    highlighted = blue | red
    rows = (highlighted.sum(axis=1) > layout._px(image, _HIGHLIGHT_ROW_PIXELS)).sum()
    return bool(rows >= layout._px(image, _HIGHLIGHT_MIN_ROWS))


def has_progress_line(image: Image.Image) -> bool:
    """有没有题号行；这是几何预筛，不是 OCR 语义确认。"""
    return find_progress_band(image) is not None


def gate_diagnostics(image: Image.Image) -> str:
    """把首题门控用到的几何量写成一行日志，事后只看记录也能判断哪一关没过。"""
    import cv2

    rgb = np.asarray(image.convert("RGB"))
    width, height = image.size
    stack = layout.find_button_stack(image)
    progress = find_progress_band(image, stack)
    rows = layout.text_row_counts(image)
    text_runs = [f"{a}-{b}:{int(rows[a:b + 1].sum())}"
                 for a, b in layout.text_runs(rows, int(height * 0.15), int(height * 0.45), 10)]
    region = rgb.astype(np.int16)
    R, G, B = region[:, :, 0], region[:, :, 1], region[:, :, 2]
    bright = (R + G + B) / 3
    fill = (bright > 40) & (bright < 105) & (B > 50) & (B > R + 5)
    contours, _ = cv2.findContours(fill.astype(np.uint8), cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    boxes = sorted(cv2.boundingRect(c) for c in contours)
    boxes = [f"{x},{y},{w}x{h}" for x, y, w, h in boxes if w >= 100 and h >= 15]
    area = layout.option_area(image, stack)
    # 选项区中线的颜色采样：按钮配色若因色彩空间偏移不满足 B>R+5，在这里能看出来。
    samples = [f"{y}:{tuple(int(v) for v in rgb[y, width // 2 - 60])}"
               for y in range(area[0], area[1], 35)]
    stack_text = ";".join(f"{b.kind}{b.left},{b.top},{b.width}x{b.height}" for b in stack)
    try:
        buttons = str(len(find_option_buttons(image)))
    except WqError as exc:
        buttons = f"0({str(exc)[:16]})"
    return (f"尺寸{width}×{height} 题号行={progress or '无'} 按钮叠={stack_text or '无'} "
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
