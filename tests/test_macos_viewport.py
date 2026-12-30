import numpy as np
from PIL import Image

from weread_quiz.daily.screen import is_question_screen
from weread_quiz.models import Rect
from weread_quiz.window.viewport_macos import find_portrait_viewport


def _screen_with_portrait_viewport():
    pixels = np.full((1200, 900, 3), 230, dtype=np.uint8)
    pixels[180:960, 220:720] = (10, 18, 32)
    page = np.full((788, 430, 3), (10, 18, 32), dtype=np.uint8)
    page[200:211, 50:110] = (240, 240, 240)  # 题号行：字小且短
    page[235:255, 60:370] = (240, 240, 240)
    page[340:375, 30:400] = (45, 62, 75)
    page[405:440, 30:400] = (45, 62, 75)
    embedded = Image.fromarray(page).resize((426, 780))
    pixels[180:960, 257:683] = np.asarray(embedded)
    return Image.fromarray(pixels)


def test_finds_portrait_viewport_inside_wechat_window_bounds():
    screen = _screen_with_portrait_viewport()
    wechat_window = Rect(left=180, top=250, width=600, height=700)

    viewport = find_portrait_viewport(screen, wechat_window)

    assert viewport is not None
    assert viewport.height == 780
    assert viewport.width == round(780 * 430 / 788)
    assert viewport.left == 257
    assert viewport.top == 180


def test_detected_region_recovers_the_daily_question_layout():
    screen = _screen_with_portrait_viewport()
    viewport = find_portrait_viewport(
        screen,
        Rect(left=180, top=250, width=600, height=700),
    )

    assert viewport is not None
    crop = screen.crop(
        (
            viewport.left,
            viewport.top,
            viewport.left + viewport.width,
            viewport.top + viewport.height,
        )
    ).resize((430, 788))
    assert is_question_screen(crop)


def test_ignores_portrait_dark_regions_outside_wechat_window():
    screen = _screen_with_portrait_viewport()
    unrelated_window = Rect(left=0, top=0, width=150, height=150)

    assert find_portrait_viewport(screen, unrelated_window) is None


def test_does_not_treat_a_wide_dark_area_as_a_portrait_viewport():
    pixels = np.full((900, 1400, 3), 230, dtype=np.uint8)
    pixels[200:650, 250:1100] = (10, 18, 32)

    assert find_portrait_viewport(
        Image.fromarray(pixels),
        Rect(left=200, top=100, width=1000, height=700),
    ) is None


def test_dedicated_miniprogram_window_uses_its_own_rect(monkeypatch):
    from weread_quiz.window import viewport_macos
    from weread_quiz.window.types import WindowInfo

    def fail_grab(*_args, **_kwargs):
        raise AssertionError("独立小程序窗口不应再做暗区检测")

    monkeypatch.setattr(viewport_macos, "grab_screen", fail_grab)
    window = WindowInfo(handle=1, title="微信读书", left=2548, top=351,
                        width=414, height=780)

    assert viewport_macos.resolve_capture_region(window) == window.to_rect()


def test_main_wechat_window_still_detects_embedded_viewport(monkeypatch):
    from weread_quiz.window import viewport_macos
    from weread_quiz.window.types import WindowInfo

    monkeypatch.setattr(viewport_macos, "grab_screen",
                        lambda *_a, **_k: _screen_with_portrait_viewport())
    window = WindowInfo(handle=2, title="微信", left=180, top=250,
                        width=600, height=700)

    region = viewport_macos.resolve_capture_region(window)

    assert (region.left, region.top, region.height) == (257, 180, 780)
