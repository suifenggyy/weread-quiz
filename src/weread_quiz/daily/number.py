"""读取每日一答题号行；优先使用卡片 OCR 预读，独立裁图仅作兜底。"""

from __future__ import annotations

import re

from PIL import Image

from .vision import DAILY_TOTAL_QUESTIONS

# 以下横向尺寸按 430 宽基准，用时乘 width/430；纵向找不到题号行时才用高度比例兜底。
_NUMBER_LEFT = 0
_NUMBER_RIGHT = 300
# 题号行上下留白；macOS 卡片倾斜时同一行字左右高差约 3 像素。
_NUMBER_PAD = 5
# 找不到题号行时的老位置（Windows 788 高时 y196..216），按窗口高度比例换算。
_NUMBER_BAND = (0.249, 0.274)
# 再读不出就整条扫：等级徽标之下到题干第二行（788 高时 y185..300），只能走检测模式。
_NUMBER_WIDE_BAND = (0.235, 0.381)
_NUMBER_WIDE_RIGHT = 400
# 最后一招：按文字内容在画面上半部整块找「第N题」（相对高度，只限定搜索范围）。
_NUMBER_SCAN = (0.1, 0.55)

# OCR 前的放大倍数。题号字很小，放大后才稳。
_OCR_SCALE = 3

# 「第 N 题」里的 N。
_RE_CURRENT = re.compile(r"第\s*(\d+)\s*题")
_VARIANTS = str.maketrans({"題": "题", "後": "后"})


def parse_question_number(text: str) -> int | None:
    """统一卡片预读和点击前复核；明确的末题标记对应固定第 12 题。"""
    normalized = "".join(text.translate(_VARIANTS).split())
    if normalized == "最后一题":
        return DAILY_TOTAL_QUESTIONS
    match = _RE_CURRENT.search(normalized)
    return int(match.group(1)) if match else None


def read_question_number(image: Image.Image, ocr=None) -> int | None:
    """读出题号行里的当前题号。读不出返回 None。

    **先走识别模式**：题号行是位置已知的窄文字带，不需要文本检测 ——
    检测器在这一条上要 1 秒（实测 1050ms），识别模式只要 20ms。
    读题号要用在「答案到了以后按题号复核」这条路上，慢不起。

    识别模式读不出整条时退回检测模式（那条对噪声更稳）。
    """
    from .layout import _px, find_progress_band

    engine = ocr
    if engine is None:
        from ..ocr_core import RapidOcrEngine

        engine = RapidOcrEngine()

    # 题号行位置随平台/窗口变（Windows y201..209，macOS 实测 y214..225），
    # 先用几何找到的那一行；找不到就读老位置，再不行整条宽带交给检测模式。
    located = find_progress_band(image)
    left, right, pad = _px(image, _NUMBER_LEFT), _px(image, _NUMBER_RIGHT), _px(image, _NUMBER_PAD)
    height = image.height
    if located is not None:
        fast_box = (left, max(0, located[0] - pad), right, located[1] + 1 + pad)
        detect_box = fast_box
    else:
        fast_box = (left, int(height * _NUMBER_BAND[0]), right, int(height * _NUMBER_BAND[1]))
        detect_box = (left, int(height * _NUMBER_WIDE_BAND[0]),
                      _px(image, _NUMBER_WIDE_RIGHT), int(height * _NUMBER_WIDE_BAND[1]))
    band = _scaled(image, fast_box)
    number = parse_question_number(_recognize_band(engine, band)) if band is not None else None
    if number is not None:
        return number
    if detect_box != fast_box:
        number = _detect_number(engine, image, detect_box)
        if number is not None:
            return number
    # 几何找的那行可能不是题号行（很短的题干也像一条小字行）：
    # 按文字内容在卡片上半部整块找「第N题」，不依赖任何行的位置。
    return _detect_number(engine, image, (0, int(height * _NUMBER_SCAN[0]),
                                          image.width, int(height * _NUMBER_SCAN[1])))


def _detect_number(engine, image: Image.Image, box) -> int | None:
    band = _scaled(image, box)
    if band is None:
        return None
    try:
        result = engine._engine_run(band)
    except Exception:  # noqa: BLE001 - 读不出当"不知道"
        return None
    for line in result or []:
        number = parse_question_number(line[1])
        if number is not None:
            return number
    return None


def _scaled(image: Image.Image, box):
    band = image.crop(box)
    if band.size[1] < 8:
        return None
    return band.resize((band.size[0] * _OCR_SCALE, band.size[1] * _OCR_SCALE), Image.LANCZOS)


def _recognize_band(engine, band) -> str:
    """识别模式读一条已知位置的文字带；引擎不支持就当读不出。"""
    fast = getattr(engine, "_engine_run_text", None)
    if not callable(fast):
        return ""
    try:
        lines = fast(band)
    except Exception:  # noqa: BLE001 - 读不出当"不知道"
        return ""
    return "".join(text for text, _ in (lines or []))
