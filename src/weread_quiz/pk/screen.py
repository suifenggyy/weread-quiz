"""PK 像素判据：题干帧差、渲染、揭示态、同题校验及三态卡片模板。"""

from __future__ import annotations

from importlib import resources
from pathlib import Path

import numpy as np
from PIL import Image

from .buttons import cyan_row_counts, find_option_buttons
from ..errors import WqError
from ..models import Rect

# 题干所在的纵向区间。选项区不能算进去 —— 按钮动画噪声太大。
_STEM_BAND = (250, 345)

_STEM_X_RANGE = (40, 390)

# 二值化阈值：只把足够亮的像素算作"文字"
_STEM_WHITE = 180

_STEM_CHANGE_THRESHOLD = 20
_CLICK_VERTICAL_TOLERANCE = 8

_PROGRESS_CACHE_BAND = (248, 296)

_PROGRESS_CHANGE_THRESHOLD = 40


def _stem_band(image: Image.Image) -> np.ndarray:
    """题干判定带：纵向 y250-345，横向 x40-390 的灰度矩阵。"""
    arr = np.asarray(image.convert("L"))
    top, bottom = _STEM_BAND
    band = arr[top : min(bottom, arr.shape[0])]
    left, right = _STEM_X_RANGE
    if band.shape[1] > right:
        band = band[:, left:right]
    return band


def stem_mask(image: Image.Image) -> np.ndarray:
    """题干区二值化掩码。True 表示该像素属于白色文字。"""
    return _stem_band(image) >= _STEM_WHITE


def stem_change_count(before: Image.Image, after: Image.Image) -> int:
    """两张图的题干区有多少个像素的明暗状态不同。"""
    mask_a = stem_mask(before)
    mask_b = stem_mask(after)
    if mask_a.shape != mask_b.shape:
        # 尺寸变了就是画面重绘，按大幅变化处理
        return max(mask_a.size, mask_b.size)
    return int(np.count_nonzero(mask_a != mask_b))


def progress_cache_mask(image: Image.Image) -> np.ndarray:
    """等待阶段题号 OCR 缓存的像素基准，仅包含题号行区块，不作题目身份校验。"""
    gray = np.asarray(image.convert("L"))
    left, right = _STEM_X_RANGE
    top, bottom = _PROGRESS_CACHE_BAND
    return gray[top:bottom, left:right] >= _STEM_WHITE


def progress_cache_changed(baseline: np.ndarray, size: tuple[int, int],
                           image: Image.Image) -> bool:
    """始终与执行 OCR 的帧比较，避免渐变被滚动基准吞掉。"""
    if image.size != size:
        return True
    current = progress_cache_mask(image)
    return (baseline.shape != current.shape
            or int(np.count_nonzero(baseline != current)) > _PROGRESS_CHANGE_THRESHOLD)


def is_new_question(before: Image.Image, after: Image.Image) -> bool:
    """after 是不是换到了下一题。"""
    return stem_change_count(before, after) > _STEM_CHANGE_THRESHOLD


def is_question_stable(before: Image.Image, after: Image.Image) -> bool:
    """相邻候选帧的题干和按钮布局是否稳定，忽略倒计时和颜色动画。"""
    if before.size != after.size or is_new_question(before, after):
        return False
    try:
        previous = find_option_buttons(before)
        current = find_option_buttons(after)
    except WqError:
        return False
    return len(previous) == len(current) and all(
        abs(a.center_y - b.center_y) <= 2
        for a, b in zip(previous, current)
    )


def _option_text_masks(before: Image.Image, after: Image.Image,
                       a: Rect, b: Rect) -> tuple[np.ndarray, np.ndarray]:
    crop_a = (a.left + 8, a.top + 6, a.right - 8, a.bottom - 6)
    crop_b = (b.left + 8, b.top + 6, b.right - 8, b.bottom - 6)
    if abs(a.top - b.top) > 2:
        # Compare absolute positions so a shifting contour does not shift the text.
        crop_a = crop_b = (min(crop_a[0], crop_b[0]), min(crop_a[1], crop_b[1]),
                           max(crop_a[2], crop_b[2]), max(crop_a[3], crop_b[3]))
    return (np.asarray(before.crop(crop_a).convert("L")) >= _STEM_WHITE,
            np.asarray(after.crop(crop_b).convert("L")) >= _STEM_WHITE)


def is_same_question(before: Image.Image, after: Image.Image) -> bool:
    """点击前允许小幅纵向抖动，但仍检查题干和选项文字。"""
    if before.size != after.size or is_new_question(before, after):
        return False
    try:
        previous = find_option_buttons(before)
        current = find_option_buttons(after)
    except WqError:
        return False
    if len(previous) != len(current):
        return False
    for a, b in zip(previous, current):
        vertical_shift = abs(a.top - b.top)
        if vertical_shift > _CLICK_VERTICAL_TOLERANCE:
            return False
        if any(abs(getattr(a, name) - getattr(b, name)) > 2
               for name in ("left", "width", "height")):
            return False
        first, second = _option_text_masks(before, after, a, b)
        if first.shape != second.shape:
            return False
        if np.count_nonzero(first != second) > _STEM_CHANGE_THRESHOLD:
            return False
        if (vertical_shift > 2
                and np.count_nonzero(first & second) <= _STEM_CHANGE_THRESHOLD):
            return False
    return True


def same_question_diff(before: Image.Image, after: Image.Image) -> str:
    """说明同题校验在哪一步失败，仅供 screen_changed 留证；不参与判定。"""
    if before.size != after.size:
        return f"尺寸 {before.size}→{after.size}"
    parts = [f"题干差异 {stem_change_count(before, after)}px（阈值 {_STEM_CHANGE_THRESHOLD}）"]
    try:
        previous = find_option_buttons(before)
        current = find_option_buttons(after)
    except WqError as exc:
        parts.append(f"按钮定位失败：{exc}")
        return "；".join(parts)
    parts.append(f"按钮 {len(previous)}→{len(current)}")
    for index, (a, b) in enumerate(zip(previous, current)):
        shift = max(abs(getattr(a, name) - getattr(b, name))
                    for name in ("left", "top", "width", "height"))
        first, second = _option_text_masks(before, after, a, b)
        text = int(np.count_nonzero(first != second)) if first.shape == second.shape else -1
        parts.append(f"按钮{index + 1} 位移 {shift}px 文字差异 {text}px")
    return "；".join(parts)


def is_question_screen(image: Image.Image) -> bool:
    """这张图是不是正在答题（而不是匹配页、结算页、聊天页）。"""
    try:
        return len(find_option_buttons(image)) >= 2
    except WqError:
        return False


# 比分行（「头像 0 VS 0 头像」）所在的纵向区间。它在答题卡片**上方**，
# 不属于卡片。
#
# 换题转场时答题卡片会淡出，卡片模板随之失配 —— 但比分行不动。用它
# 当「对局还在不在」的判据：结算页上整条都没有。
_SCORE_ROW_BAND = (115, 190)

# 比分面板的上、下边框是一整行青色（实测题面峰值恒为 312）。结算页那一
# 带最宽的一行只有 176 —— 那是称号六边形的边。阈值卡在中间。
_SCORE_ROW_MIN_PEAK = 240


def has_score_row(image: Image.Image) -> bool:
    """比分行还在不在。

    用「某一行的青色像素够多」来认，不认具体形状 —— 比分面板是圆角
    矩形，上下边框是两条整行青色，宽度和页面一致。
    """
    counts = cyan_row_counts(image, top=_SCORE_ROW_BAND[0],
                              bottom=_SCORE_ROW_BAND[1])
    if counts.size == 0:
        return False
    return bool(counts.max() >= _SCORE_ROW_MIN_PEAK)


_STEM_TEXT_BAND = (296, 360)

_STEM_TEXT_MIN_PIXELS = 100


def stem_text_pixels(image: Image.Image) -> int:
    """题干正文区（不含题号行）的白色像素数。"""
    arr = np.asarray(image.convert("L"))
    top, bottom = _STEM_TEXT_BAND
    band = arr[top : min(bottom, arr.shape[0])]
    if band.size == 0:
        return 0
    left, right = _STEM_X_RANGE
    if band.shape[1] > right:
        band = band[:, left:right]
    return int((band >= _STEM_WHITE).sum())


def has_rendered_stem(image: Image.Image) -> bool:
    """题干正文区存在文字像素时返回真；空白半渲染帧不放行。"""
    return stem_text_pixels(image) >= _STEM_TEXT_MIN_PIXELS


_OPTION_AREA = (340, 700)

_REVEAL_MIN_GREEN = 120
_REVEAL_MIN_GREEN_OVER_RED = 60

_REVEAL_FILL_THRESHOLD = 5000


def reveal_fill_count(image: Image.Image) -> int:
    """选项区里"答对高亮"的绿色像素数。越大越像揭示态。"""
    arr = np.asarray(image.convert("RGB")).astype(int)
    top, bottom = _OPTION_AREA
    band = arr[top : min(bottom, arr.shape[0])]
    if band.size == 0:
        return 0
    red, green = band[:, :, 0], band[:, :, 1]
    mask = (green > _REVEAL_MIN_GREEN) & ((green - red) > _REVEAL_MIN_GREEN_OVER_RED)
    return int(np.count_nonzero(mask))


def has_answer_reveal(image: Image.Image) -> bool:
    """这张图是不是**答后揭示态**：刚答完，正确项还没被点亮动画收走。"""
    return reveal_fill_count(image) >= _REVEAL_FILL_THRESHOLD


# 模板图的来源分辨率：卡片转角就是从这张 414×780 的真实答题页裁的。
_TEMPLATE_REF_WIDTH = 414
# 模板是卡片左上角的框线。搜索区域按参考宽度换算，不随窗口底部空白拉伸。
_TEMPLATE_SEARCH = (8, 164, 141, 341)
_CARD_TOP_EDGE_MIN_FRACTION = 0.75

# 匹配分数阈值。
#
_TEMPLATE_SCORE_THRESHOLD = 0.75

# Canny 边缘检测阈值。框线转角是细线，用边缘比用灰度更能凸显形状。
_TEMPLATE_CANNY = (80, 200)

# 解码后的模板图缓存，以及"资源不可用已提示过"的标记。
# 等待阶段每帧都会调，重复读盘既慢又会在资源缺失时刷屏。
_template_cache: Image.Image | None = None
_template_warned = False


def _resolve_template_resource() -> Path:
    """定位打包进来的卡片模板图。"""
    try:
        candidate = resources.files(__package__.rpartition(".")[0]).joinpath("assets/pk_question_card.png")
        path = Path(str(candidate))
        if path.is_file():
            return path
    except (ModuleNotFoundError, TypeError, ValueError, OSError):
        pass
    return Path(__file__).resolve().parent.parent / "assets" / "pk_question_card.png"


_TEMPLATE_RESOURCE = _resolve_template_resource()


def _warn_template_unavailable(reason: str) -> None:
    """资源不可用只提示一次 —— 等待阶段每帧都会调，提示多了是刷屏。"""
    global _template_warned
    if _template_warned:
        return
    _template_warned = True
    print(f"  ⚠ PK 卡片模板不可用（{reason}），本轮跳过结构预筛")


def _load_template_image() -> Image.Image | None:
    """从磁盘读模板图。读不出来返回 None（不抛异常）。"""
    try:
        with Image.open(_TEMPLATE_RESOURCE) as image:
            return image.convert("RGB")
    except (OSError, ValueError, SyntaxError) as exc:
        _warn_template_unavailable(f"{type(exc).__name__}")
        return None


def _template_image() -> Image.Image | None:
    """拿到模板图，进程内只解码一次。"""
    global _template_cache
    if _template_cache is None:
        _template_cache = _load_template_image()
    return _template_cache


def _edges(image: Image.Image):
    """灰度 + Canny 边缘。"""
    import cv2  # noqa: PLC0415

    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    return cv2.Canny(gray, _TEMPLATE_CANNY[0], _TEMPLATE_CANNY[1])


def _template_score(image: Image.Image, template: Image.Image) -> float | None:
    """按窗口宽度定位题卡转角，并用同一高度的青色顶边复核。"""
    import cv2  # noqa: PLC0415

    width, height = image.size
    if width <= 0 or height <= 0:
        return None
    scale = width / _TEMPLATE_REF_WIDTH
    x0, y0, x1, y1 = (round(value * scale) for value in _TEMPLATE_SEARCH)
    y1 = min(y1, height)
    if x1 <= x0 or y1 <= y0:
        return None
    size = (round((x1 - x0) / scale), round((y1 - y0) / scale))
    if size[0] < template.width or size[1] < template.height:
        return None

    rows = cyan_row_counts(image, top=y0, bottom=y1)
    wide_rows = np.flatnonzero(rows >= width * _CARD_TOP_EDGE_MIN_FRACTION)
    if not wide_rows.size:
        return 0.0
    region = image.crop((x0, y0, x1, y1)).resize(size, Image.LANCZOS)
    result = cv2.matchTemplate(_edges(region), _edges(template), cv2.TM_CCOEFF_NORMED)
    # 把匹配窗口的纵向范围换回截图坐标，只保留覆盖宽顶边的候选。
    starts = np.arange(result.shape[0])
    row_scale = (y1 - y0) / size[1]
    top = np.rint(starts * row_scale).astype(int)
    bottom = np.rint((starts + template.height) * row_scale).astype(int)
    valid = ((top[:, None] <= wide_rows) & (wide_rows < bottom[:, None])).any(axis=1)
    return float(result[valid].max()) if valid.any() else 0.0


def looks_like_question_template(image: Image.Image) -> bool | None:
    """卡片结构模板三态判定：匹配为 True，不匹配为 False，无法检测为 None。"""
    template = _template_image()
    if template is None:
        return None
    try:
        score = _template_score(image, template)
    except Exception:  # noqa: BLE001 - 预筛算不出来不能打断答题流程
        # KeyboardInterrupt / SystemExit 不是 Exception 的子类，
        # 所以紧急停止不会被吞掉。
        return None
    if score is None:
        return None
    return score >= _TEMPLATE_SCORE_THRESHOLD
