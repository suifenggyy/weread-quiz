"""点击封装。"""

from __future__ import annotations

import time

import pyautogui

from . import abort
from .dpi import box_center_to_screen
from .models import Rect

# 紧急中止：把鼠标猛地推到屏幕左上角时，pyautogui 抛 FailSafeException。
# pk.py / daily.py 捕获它并停下。
#
# Esc 是主入口（见 abort.py），这个角落 failsafe 保留作兜底 ——
# 万一键盘钩子装不上，至少还有一条中止路径。
pyautogui.FAILSAFE = True


def click_box(box: Rect, region: Rect, pause: float = 0.3) -> None:
    """点击截图里的框。坐标由 dpi.box_center_to_screen 从标定坐标换算到屏幕。"""
    # 按了 Esc 就不再点 —— 中止必须赶在这一次点击之前生效。
    abort.check()
    x, y = box_center_to_screen(region, box)
    pyautogui.click(x, y)
    time.sleep(pause)


def park_pointer_if_over(region: Rect, boxes: list[Rect]) -> bool:
    """移开覆盖按钮的指针，不点击；返回是否移动。"""
    if not isinstance(region, Rect):
        return False
    abort.check()
    x, y = pyautogui.position()
    for box in boxes:
        left, top = box_center_to_screen(region, Rect(box.left, box.top, 0, 0))
        right, bottom = box_center_to_screen(region, Rect(box.right, box.bottom, 0, 0))
        if left <= x < right and top <= y < bottom:
            margin_x, _ = box_center_to_screen(region, Rect(12, 0, 0, 0))
            pyautogui.moveTo(margin_x, (top + bottom) / 2)
            return True
    return False
