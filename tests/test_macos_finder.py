import pytest

Quartz = pytest.importorskip("Quartz")

from weread_quiz.errors import WindowNotFound
from weread_quiz.window import finder, finder_macos
from weread_quiz.window.types import WindowInfo


def _window(
    number=51,
    pid=42,
    owner="WeChat",
    title="微信读书",
    bounds=None,
    layer=0,
):
    return {
        Quartz.kCGWindowNumber: number,
        Quartz.kCGWindowOwnerPID: pid,
        Quartz.kCGWindowOwnerName: owner,
        Quartz.kCGWindowName: title,
        Quartz.kCGWindowBounds: bounds or {
            "X": 10,
            "Y": 20,
            "Width": 500,
            "Height": 800,
        },
        Quartz.kCGWindowLayer: layer,
    }


def test_list_windows_maps_quartz_metadata_to_window_info(monkeypatch):
    monkeypatch.setattr(
        finder_macos,
        "CGWindowListCopyWindowInfo",
        lambda *_: [_window()],
    )

    windows = finder_macos.list_windows()

    assert windows == [
        WindowInfo(
            handle=51,
            title="微信读书",
            left=10,
            top=20,
            width=500,
            height=800,
            process_id=42,
            owner_name="WeChat",
        )
    ]


def test_list_windows_ignores_non_normal_or_invalid_windows(monkeypatch):
    monkeypatch.setattr(
        finder_macos,
        "CGWindowListCopyWindowInfo",
        lambda *_: [
            _window(number=1, layer=1),
            _window(number=2, bounds={"X": 0, "Y": 0, "Width": 0, "Height": 20}),
        ],
    )

    assert finder_macos.list_windows() == []


def test_pick_largest_wechat_accepts_empty_title_when_owner_matches():
    window = WindowInfo(
        handle=51,
        title="",
        width=500,
        height=800,
        process_id=42,
        owner_name="WeChat",
    )

    assert finder.pick_largest_wechat([window]) is window


def test_pick_largest_wechat_prefers_exact_miniprogram_title():
    largest = WindowInfo(
        handle=1,
        title="WeChat",
        width=1000,
        height=1000,
        owner_name="WeChat",
    )
    miniprogram = WindowInfo(
        handle=2,
        title="微信读书",
        width=500,
        height=800,
        owner_name="WeChat",
    )

    assert finder.pick_largest_wechat([largest, miniprogram]) is miniprogram


def test_find_wechat_window_raises_when_no_candidate(monkeypatch):
    monkeypatch.setattr(finder, "list_windows", lambda: [])

    with pytest.raises(WindowNotFound):
        finder.find_wechat_window()


def test_relocate_window_prefers_same_handle_then_closest_portrait():
    previous = WindowInfo(handle=1, title="微信读书", left=2499, top=559,
                          width=414, height=780, owner_name="微信")
    moved = WindowInfo(handle=1, title="", left=2445, top=540,
                       width=414, height=780, owner_name="微信")
    main = WindowInfo(handle=2, title="微信", left=0, top=0,
                      width=1200, height=800, owner_name="微信")
    assert finder.relocate_window(previous, [main, moved]) == moved

    reopened = WindowInfo(handle=3, title="", left=2445, top=540,
                          width=414, height=780, owner_name="微信")
    assert finder.relocate_window(previous, [main, reopened]) == reopened
    assert finder.relocate_window(previous, [main]) is None
