"""每日一答版面结构：按元素之间的关系定位，不用固定的 y 坐标。

窗口可以被拉高、拉宽、缩放：抓屏统一缩放到 430 宽，但窗口高宽比、题干行数、
卡片倾斜都会让元素上下移动（实测 Windows 题号行 y201..209，macOS y214..225；
道具卡在 macOS 上还左移约 10 像素）。所以这里只认结构：

* **选项按钮叠**：几块等宽、左右对齐、上下紧挨的按钮色块（深蓝灰 / 答后青 / 红）；
* **题号行**：按钮叠之上、题干之上的那条"矮的亮字行"；
* **题干**：题号行与首个按钮之间；
* **道具卡**：按钮叠之下的两张并排卡片，左右以按钮叠的中线对称。

尺寸一律按画面宽度折算（``unit``），找不到结构时才按画面高度的比例兜底。
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from ..models import Rect

# 标定宽度：下面所有"像素"尺寸都是在 430 宽画面上量的，用时乘 unit。
_BASE_WIDTH = 430.0

# 按钮色。深蓝灰 R≈42,G≈59,B≈74；答后正确项青色、错误项红色。
_GRAY_BRIGHT = (40, 105)
_GRAY_B_MIN = 50
_GRAY_B_OVER_R = 5
# 按钮是低饱和的灰蓝（B-R 约 10..30），卡片底是饱和的深蓝（B-R 约 70）。
# 不设上限时，卡片上半部较亮的蓝底会和按钮连成一整块，按钮就找不到了。
_GRAY_B_OVER_R_MAX = 45

# 按钮外轮廓尺寸（430 宽下：宽 258..283，高 44..55）。
_BUTTON_MIN_WIDTH = 200
_BUTTON_MAX_WIDTH = 390
_BUTTON_MIN_HEIGHT = 35
_BUTTON_MAX_HEIGHT = 80
# 同一叠按钮：中线偏差、宽度相对差、上下间距（相对按钮高度）。
_STACK_CENTER_TOLERANCE = 26
_STACK_WIDTH_TOLERANCE = 0.12
_STACK_MAX_GAP_RATIO = 1.2

# 文字行：亮度阈值与统计的横向范围（卡片内侧）。
_TEXT_WHITE = 180
_TEXT_LEFT = 30
_TEXT_RIGHT = 400
_TEXT_ROW_MIN = 8
_TEXT_ROW_GAP = 3

# 题号行是一条小而短的字（"第2题 · 共12题"，300..420 像素），题干字更大更多。
_PROGRESS_HEIGHT = (5, 16)
_PROGRESS_PIXELS = (100, 1000)
# 题号行下面紧跟题干：题干行至少高出（或字多出）35%，间距不超过这么多。
_STEM_TALLER_RATIO = 1.35
_STEM_MAX_GAP = 80

# 找不到按钮叠时的兜底比例（相对画面高度），只用来限定搜索范围。
_FALLBACK_TEXT_SEARCH = (0.15, 0.5)
_FALLBACK_OPTION_AREA = (0.33, 0.775)
_FALLBACK_STEM = (0.25, 0.38)
_FALLBACK_CARD = (0.235, 0.775)

# 按钮叠上下各留半个按钮高，答后高亮、过渡动画都还在这块里。
_OPTION_AREA_PAD_RATIO = 0.5
# 题号行上方留白，卡片裁剪从这里开始。
_CARD_PAD = 12

# 道具卡：430 宽下 163x58，两张并排，相对按钮叠中线对称。
_PROP_SIZE = (163, 58)
_PROP_GAP = 16
_PROP_WIDTH = (120, 206)
_PROP_HEIGHT = (39, 86)
_PROP_EDGE_LEVELS = (30, 45)
# Windows 实测：道具卡上沿在最后一个按钮下沿之下约 139 像素。
_PROP_DEFAULT_BELOW_STACK = 139
# 结构都找不到时的道具卡默认位置（Windows 430x788 实测）。
_PROP_DEFAULT_TOP = 633
_PROP_DEFAULT_CENTER = 215.5


def unit(image: Image.Image) -> float:
    """1 个标定像素在这张图上是多少像素。"""
    return image.width / _BASE_WIDTH if image.width else 1.0


def _px(image: Image.Image, value: float) -> int:
    return int(round(value * unit(image)))


@dataclass(frozen=True)
class Block:
    left: int
    top: int
    width: int
    height: int
    kind: str  # gray / blue / red

    @property
    def bottom(self) -> int:
        return self.top + self.height - 1

    @property
    def right(self) -> int:
        return self.left + self.width - 1

    @property
    def center_x(self) -> float:
        return self.left + (self.width - 1) / 2


def button_masks(rgb: np.ndarray) -> dict[str, np.ndarray]:
    region = rgb.astype(np.int16)
    R, G, B = region[..., 0], region[..., 1], region[..., 2]
    bright = (R + G + B) / 3
    return {
        "gray": ((bright > _GRAY_BRIGHT[0]) & (bright < _GRAY_BRIGHT[1])
                 & (B > _GRAY_B_MIN) & (B > R + _GRAY_B_OVER_R)
                 & (B <= R + _GRAY_B_OVER_R_MAX)),
        "blue": (B > 150) & (B > R + 30) & (bright > 110) & (bright < 220),
        "red": (R > 130) & (R > G + 30) & (R > B + 30),
    }


def _button_blocks(image: Image.Image) -> list[Block]:
    rgb = np.asarray(image.convert("RGB"))
    width = rgb.shape[1]
    u = unit(image)
    blocks = []
    for kind, mask in button_masks(rgb).items():
        contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if not (_BUTTON_MIN_WIDTH * u <= w <= _BUTTON_MAX_WIDTH * u
                    and _BUTTON_MIN_HEIGHT * u <= h <= _BUTTON_MAX_HEIGHT * u):
                continue
            # 贴着画面左右边的大色块是窗口外的东西，不是卡片里的按钮。
            if x <= 0 or x + w >= width:
                continue
            blocks.append(Block(x, y, w, h, kind))
    return sorted(blocks, key=lambda b: (b.top, b.left))


def _aligned(previous: Block, block: Block, u: float) -> bool:
    gap = block.top - previous.bottom - 1
    return (abs(block.center_x - previous.center_x) <= _STACK_CENTER_TOLERANCE * u
            and abs(block.width - previous.width) <= _STACK_WIDTH_TOLERANCE * previous.width
            and 0 <= gap <= _STACK_MAX_GAP_RATIO * max(block.height, previous.height))


def find_button_stack(image: Image.Image) -> list[Block]:
    """画面上最像"一列选项按钮"的那组色块（从上到下）；单个按钮也算一叠。"""
    u = unit(image)
    stacks: list[list[Block]] = []
    for block in _button_blocks(image):
        for stack in stacks:
            if _aligned(stack[-1], block, u):
                stack.append(block)
                break
        else:
            stacks.append([block])
    if not stacks:
        return []
    return max(stacks, key=lambda s: (len(s), sum(b.width * b.height for b in s)))


def option_bands(image: Image.Image, stack: list[Block] | None = None) -> list[tuple[int, int]]:
    """按钮叠里还是深蓝灰（未作答）的按钮的纵向区间（含两端）。"""
    stack = find_button_stack(image) if stack is None else stack
    return [(b.top, b.bottom) for b in stack if b.kind == "gray"]


def option_area(image: Image.Image, stack: list[Block] | None = None) -> tuple[int, int]:
    """选项所在的纵向区间：按钮叠上下各放半个按钮高；没有按钮叠按比例兜底。"""
    stack = find_button_stack(image) if stack is None else stack
    if stack:
        pad = int(max(b.height for b in stack) * _OPTION_AREA_PAD_RATIO)
        return max(0, stack[0].top - pad), min(image.height, stack[-1].bottom + 1 + pad)
    return (int(image.height * _FALLBACK_OPTION_AREA[0]),
            int(image.height * _FALLBACK_OPTION_AREA[1]))


def text_row_counts(image: Image.Image) -> np.ndarray:
    gray = np.asarray(image.convert("L"))
    left, right = _px(image, _TEXT_LEFT), _px(image, _TEXT_RIGHT)
    return (gray[:, left:right] >= _TEXT_WHITE).sum(axis=1)


def text_runs(rows: np.ndarray, top: int, bottom: int, minimum: int) -> list[tuple[int, int]]:
    """[top, bottom) 内的亮字行（含两端）；隔 ≤3 行的空隙算同一行字。"""
    runs: list[tuple[int, int]] = []
    for y in range(max(0, top), min(bottom, rows.shape[0])):
        if rows[y] < minimum:
            continue
        if runs and y - runs[-1][1] <= _TEXT_ROW_GAP:
            runs[-1] = (runs[-1][0], y)
        else:
            runs.append((y, y))
    return runs


def find_progress_band(image: Image.Image,
                       stack: list[Block] | None = None) -> tuple[int, int] | None:
    """题号行的纵向区间（含两端）；只看结构，不做 OCR 语义确认。

    候选是一条小而短的亮字行；它下面要么紧跟更高（或字更多）的题干行，要么（题干还没画出来）
    就是按钮叠上方最后一条小字行。复活页、结算页的大字标题不满足这两条。
    """
    stack = find_button_stack(image) if stack is None else stack
    u = unit(image)
    rows = text_row_counts(image)
    top = int(image.height * _FALLBACK_TEXT_SEARCH[0])
    bottom = stack[0].top if stack else int(image.height * _FALLBACK_TEXT_SEARCH[1])
    runs = text_runs(rows, top, bottom, max(1, _px(image, _TEXT_ROW_MIN)))
    low, high = _PROGRESS_HEIGHT[0] * u, _PROGRESS_HEIGHT[1] * u
    least, most = _PROGRESS_PIXELS[0] * u * u, _PROGRESS_PIXELS[1] * u * u
    confirmed = last_small = None
    for index, (start, end) in enumerate(runs):
        height = end - start + 1
        pixels = int(rows[start:end + 1].sum())
        if not (low <= height <= high and least <= pixels <= most):
            continue
        following = runs[index + 1] if index + 1 < len(runs) else None
        if following is not None:
            # 题干行比题号行高，或者字更多（实测题号行 300..400 像素，题干首行 1300+）。
            taller = (following[1] - following[0] + 1 >= height * _STEM_TALLER_RATIO
                      or int(rows[following[0]:following[1] + 1].sum()) >= pixels * _STEM_TALLER_RATIO)
            close = following[0] - end - 1 <= _STEM_MAX_GAP * u
            if taller and close:
                confirmed = (start, end)
        elif stack:
            last_small = (start, end)
    # 很短的题干（"末路之 ___"）本身也是一条小字行、又是按钮上方最后一行；
    # 有下面紧跟题干的确认行时，不能让它顶替。
    return confirmed or last_small


def stem_area(image: Image.Image, stack: list[Block] | None = None) -> tuple[int, int] | None:
    """题干所在的纵向区间 [top, bottom)：题号行之下、首个按钮之上。"""
    stack = find_button_stack(image) if stack is None else stack
    progress = find_progress_band(image, stack)
    if progress is None:
        return None
    if stack:
        return progress[1] + 1, stack[0].top
    return progress[1] + 1, min(image.height, progress[1] + 1 + int(image.height * 0.2))


def stem_compare_area(image: Image.Image) -> tuple[int, int]:
    """比较两帧题干是否变化用的区间：含题号行（换题时题号也会变）。"""
    stack = find_button_stack(image)
    progress = find_progress_band(image, stack)
    if progress is not None and stack:
        return progress[0], stack[0].top
    if progress is not None:
        return progress[0], min(image.height, progress[1] + 1 + int(image.height * 0.12))
    return int(image.height * _FALLBACK_STEM[0]), int(image.height * _FALLBACK_STEM[1])


def card_area(image: Image.Image) -> tuple[int, int]:
    """题号行 + 题干 + 选项这一整块的纵向区间，供 OCR / 模型裁剪。"""
    stack = find_button_stack(image)
    progress = find_progress_band(image, stack)
    top = (max(0, progress[0] - _px(image, _CARD_PAD)) if progress is not None
           else int(image.height * _FALLBACK_CARD[0]))
    bottom = (option_area(image, stack)[1] if stack
              else int(image.height * _FALLBACK_CARD[1]))
    return top, max(top + 1, bottom)


def _prop_outlines(image: Image.Image, below: int) -> list[tuple[int, int, int, int]]:
    rgb = np.asarray(image.convert("RGB"))
    u = unit(image)
    found = []
    for level in _PROP_EDGE_LEVELS:
        mask = (rgb[below:].max(axis=2) > level).astype(np.uint8)
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if (_PROP_WIDTH[0] * u <= w <= _PROP_WIDTH[1] * u
                    and _PROP_HEIGHT[0] * u <= h <= _PROP_HEIGHT[1] * u):
                found.append((x, y + below, w, h))
    return found


def prop_boxes(image: Image.Image) -> dict[str, Rect]:
    """跳题卡（左）和换题卡（右）的外框。

    先找按钮叠之下的卡片外框（暗的那张常常描不出完整轮廓），找到一张就以按钮叠
    中线为轴镜像出另一张；什么都找不到才用按钮叠下方的默认距离 / 标定位置。
    """
    u = unit(image)
    stack = find_button_stack(image)
    width, height = _px(image, _PROP_SIZE[0]), _px(image, _PROP_SIZE[1])
    if stack:
        center = sum(b.center_x for b in stack) / len(stack)
        below = stack[-1].bottom + 1
    else:
        center = _PROP_DEFAULT_CENTER * u
        below = int(image.height * 0.7)
    outlines = _prop_outlines(image, min(below, image.height - 1))
    left_cards = [o for o in outlines if o[0] + o[2] / 2 < center]
    right_cards = [o for o in outlines if o[0] + o[2] / 2 >= center]
    pick = lambda cards: min(cards, key=lambda o: (o[1], -o[2] * o[3])) if cards else None  # noqa: E731
    left, right = pick(left_cards), pick(right_cards)
    if left is not None:
        top, height = left[1], left[3]
        skip = Rect(left[0], top, left[2], height)
        swap = (Rect(*right) if right is not None and abs(right[1] - top) <= height
                else Rect(int(round(2 * center - left[0] - left[2])), top, left[2], height))
    elif right is not None:
        swap = Rect(*right)
        skip = Rect(int(round(2 * center - right[0] - right[2])), right[1], right[2], right[3])
    else:
        top = (stack[-1].bottom + 1 + _px(image, _PROP_DEFAULT_BELOW_STACK) if stack
               else _px(image, _PROP_DEFAULT_TOP))
        gap = _px(image, _PROP_GAP)
        skip = Rect(int(round(center - gap / 2 - width)), top, width, height)
        swap = Rect(int(round(center + gap / 2)), top, width, height)
    return {"skip": skip, "swap": swap}
