import importlib

import pytest


@pytest.mark.parametrize(
    "module",
    [
        "weread_quiz.abort",
        "weread_quiz.dpi",
        "weread_quiz.window.finder",
        "weread_quiz.window.foreground",
    ],
)
def test_platform_modules_import_without_loading_windows_dlls(module):
    assert importlib.import_module(module)


def test_window_info_supports_platform_neutral_identity():
    from weread_quiz.models import Rect
    from weread_quiz.window.types import WindowInfo

    window = WindowInfo(
        handle=51,
        title="微信读书",
        left=10,
        top=20,
        width=500,
        height=800,
        process_id=42,
        owner_name="WeChat",
    )

    assert window.handle == 51
    assert window.hwnd == 51
    assert window.area == 400_000
    assert window.to_rect() == Rect(left=10, top=20, width=500, height=800)
