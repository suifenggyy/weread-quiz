"""窗口拉高、上沿裁掉一截、整体缩放后，每日一答仍按版面结构识别（不靠固定像素）。"""

import numpy as np
import pytest
from PIL import Image

from weread_quiz.daily import layout, props, screen
from weread_quiz.daily.buttons import find_option_buttons

FIXTURES = "tests/fixtures/"


def _shift(image: Image.Image, top: int, bottom: int = 0) -> Image.Image:
    """上沿加 top 行（负数为裁掉），下沿加 bottom 行；新增行复制边缘像素。"""
    pixels = np.asarray(image.convert("RGB"))
    if top < 0:
        pixels = pixels[-top:]
        top = 0
    pixels = np.pad(pixels, ((top, bottom), (0, 0), (0, 0)), mode="edge")
    return Image.fromarray(pixels)


def _scale(image: Image.Image, factor: float) -> Image.Image:
    return image.resize((round(image.width * factor), round(image.height * factor)), Image.LANCZOS)


VARIANTS = {
    "original": (lambda image: image, 0, 1.0),
    "taller": (lambda image: _shift(image, 40, 80), 40, 1.0),
    "cropped": (lambda image: _shift(image, -15), -15, 1.0),
    "scaled": (lambda image: _scale(image, 1.3), 0, 1.3),
}


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("name, progress, buttons", [
    ("daily_macos_tilted_two_line.png", (213, 225), 2),
    ("daily_poem_three_options.png", (201, 209), 3),
    # 用户在 Mac 上的截图：卡片上半部的蓝底曾和按钮连成一块，按钮叠找不到。
    ("daily_macos_screenshot_q2.png", (213, 225), 2),
    # 很短的题干（"末路之 ___"）也是一条小字行，曾顶替题号行，题干区变成空的。
    ("daily_macos_short_stem_q1.png", (215, 225), 3),
])
def test_question_layout_follows_the_window(name, progress, buttons, variant):
    transform, offset, factor = VARIANTS[variant]
    image = transform(Image.open(FIXTURES + name).convert("RGB"))

    assert screen.is_question_screen(image)
    band = layout.find_progress_band(image)
    assert band is not None
    assert abs(band[0] - (progress[0] * factor + offset)) <= 3 * factor
    assert abs(band[1] - (progress[1] * factor + offset)) <= 3 * factor
    assert len(find_option_buttons(image)) == buttons
    assert screen.has_rendered_stem(image)


@pytest.mark.parametrize("variant", VARIANTS)
def test_revive_page_is_never_a_question_after_resize(variant):
    transform, _, _ = VARIANTS[variant]
    image = transform(Image.open(FIXTURES + "daily_macos_revive.png").convert("RGB"))

    assert not screen.has_progress_line(image)
    assert not screen.is_question_screen(image)


@pytest.mark.parametrize("variant", VARIANTS)
def test_props_and_toast_follow_the_window(variant):
    transform, offset, factor = VARIANTS[variant]
    enabled = transform(Image.open(FIXTURES + "daily_props_skip_enabled.png").convert("RGB"))
    disabled = transform(Image.open(FIXTURES + "daily_props_skip_disabled.png").convert("RGB"))
    toast = transform(Image.open(FIXTURES + "daily_prop_toast.png").convert("RGB"))

    assert props.has_enabled_color(enabled, "skip")
    assert not props.has_enabled_color(disabled, "skip")
    assert props.has_toast(toast)
    assert not props.has_toast(enabled)
    skip = layout.prop_boxes(enabled)["skip"]
    assert abs(skip.top - (633 * factor + offset)) <= 8 * factor


def test_macos_prop_cards_are_found_left_of_the_windows_position():
    image = Image.open(FIXTURES + "daily_macos_tilted_two_line.png").convert("RGB")
    boxes = layout.prop_boxes(_shift(image, 40, 80))

    assert abs(boxes["skip"].left - 34) <= 4
    assert abs(boxes["skip"].top - (621 + 40)) <= 4
    assert boxes["swap"].left > boxes["skip"].right
