import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("AppKit")
pytest.importorskip("Quartz")

from weread_quiz import dpi
from weread_quiz.errors import DesktopPermissionError
from weread_quiz.window import foreground_macos
from weread_quiz.models import Rect
from weread_quiz.window.types import WindowInfo


def test_bring_to_front_activates_target_process(monkeypatch):
    calls = []

    class Application:
        def activateWithOptions_(self, options):
            calls.append(options)
            return True

    class RunningApplication:
        @staticmethod
        def runningApplicationWithProcessIdentifier_(pid):
            calls.append(pid)
            return Application()

    monkeypatch.setattr(
        foreground_macos,
        "AppKit",
        SimpleNamespace(
            NSRunningApplication=RunningApplication,
            NSApplicationActivateIgnoringOtherApps=8,
        ),
    )
    target = WindowInfo(handle=51, title="微信读书", process_id=42)

    assert foreground_macos.bring_to_front(target) is True
    assert calls == [42, 8]


def test_bring_to_front_returns_false_without_a_running_process(monkeypatch):
    monkeypatch.setattr(
        foreground_macos,
        "AppKit",
        SimpleNamespace(
            NSRunningApplication=SimpleNamespace(
                runningApplicationWithProcessIdentifier_=lambda _pid: None
            )
        ),
    )

    assert foreground_macos.bring_to_front(
        WindowInfo(handle=51, title="微信读书", process_id=None)
    ) is False


def test_macos_reports_unsupported_topmost_and_console_operations():
    assert foreground_macos.set_topmost(51) is False
    assert foreground_macos.clear_topmost(51) is False
    assert foreground_macos.move_console_aside(
        Rect(left=10, top=20, width=500, height=800)
    ) == (False, None)
    foreground_macos.restore_console(None)


@pytest.mark.parametrize(
    ("screen_capture", "post_events", "message"),
    [
        (False, True, "屏幕录制"),
        (True, False, "辅助功能"),
    ],
)
def test_permission_denial_is_actionable(
    monkeypatch, screen_capture, post_events, message
):
    monkeypatch.setattr(
        foreground_macos,
        "Quartz",
        SimpleNamespace(
            CGPreflightScreenCaptureAccess=lambda: screen_capture,
            CGPreflightPostEventAccess=lambda: post_events,
        ),
    )

    with pytest.raises(DesktopPermissionError, match=message):
        foreground_macos.ensure_desktop_permissions()


def test_permission_preflight_accepts_both_grants(monkeypatch):
    monkeypatch.setattr(
        foreground_macos,
        "Quartz",
        SimpleNamespace(
            CGPreflightScreenCaptureAccess=lambda: True,
            CGPreflightPostEventAccess=lambda: True,
        ),
    )

    foreground_macos.ensure_desktop_permissions()


def test_dpi_awareness_uses_macos_main_display_scale(monkeypatch):
    monkeypatch.setattr(dpi.sys, "platform", "darwin")
    monkeypatch.setitem(
        sys.modules,
        "AppKit",
        SimpleNamespace(
            NSScreen=SimpleNamespace(
                mainScreen=lambda: SimpleNamespace(backingScaleFactor=lambda: 2.0)
            )
        ),
    )

    assert dpi.init_dpi_awareness() == 2.0


def test_window_scale_uses_display_containing_window(monkeypatch):
    from Quartz import kCGWindowBounds, kCGWindowNumber

    monkeypatch.setattr(dpi.sys, "platform", "darwin")
    monkeypatch.setitem(
        sys.modules,
        "AppKit",
        SimpleNamespace(
            NSScreen=SimpleNamespace(
                screens=lambda: [
                    SimpleNamespace(
                        deviceDescription=lambda: {"NSScreenNumber": 7},
                        backingScaleFactor=lambda: 2.0,
                    )
                ]
            )
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "Quartz",
        SimpleNamespace(
            kCGWindowListOptionOnScreenOnly=1,
            kCGNullWindowID=0,
            kCGWindowBounds=kCGWindowBounds,
            kCGWindowNumber=kCGWindowNumber,
            CGWindowListCopyWindowInfo=lambda *_: [
                {
                    kCGWindowNumber: 51,
                    kCGWindowBounds: {
                        "X": 10,
                        "Y": 20,
                        "Width": 500,
                        "Height": 800,
                    },
                }
            ],
            CGDisplayBounds=lambda _display: SimpleNamespace(
                origin=SimpleNamespace(x=0, y=0),
                size=SimpleNamespace(width=1000, height=1000),
            ),
        ),
    )

    assert dpi.get_scale_for_window(51) == 2.0


@pytest.mark.parametrize(("front", "expected"), [
    # 前面有一个压住左侧的普通窗口（用户切到了别的应用）。
    ([{"kCGWindowNumber": 7, "kCGWindowLayer": 0, "kCGWindowAlpha": 1.0,
       "kCGWindowBounds": {"X": 261, "Y": 267, "Width": 2164, "Height": 1290}}], True),
    # 不相交、透明或非普通层的窗口都不算遮挡。
    ([{"kCGWindowNumber": 7, "kCGWindowLayer": 0, "kCGWindowAlpha": 1.0,
       "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 100, "Height": 100}},
      {"kCGWindowNumber": 8, "kCGWindowLayer": 0, "kCGWindowAlpha": 0.0,
       "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 3000, "Height": 1600}},
      {"kCGWindowNumber": 9, "kCGWindowLayer": 20, "kCGWindowAlpha": 1.0,
       "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 3000, "Height": 1600}}], False),
])
def test_is_occluded_checks_windows_in_front_of_target(monkeypatch, front, expected):
    target_item = {"kCGWindowNumber": 51, "kCGWindowLayer": 0, "kCGWindowAlpha": 1.0,
                   "kCGWindowBounds": {"X": 2135, "Y": 703, "Width": 414, "Height": 780}}
    monkeypatch.setattr(foreground_macos.Quartz, "CGWindowListCopyWindowInfo",
                        lambda *_args: front + [target_item])
    target = WindowInfo(handle=51, title="微信读书", left=2135, top=703,
                        width=414, height=780)
    assert foreground_macos.is_occluded(target) is expected


def test_is_occluded_when_target_not_on_screen(monkeypatch):
    monkeypatch.setattr(foreground_macos.Quartz, "CGWindowListCopyWindowInfo",
                        lambda *_args: [])
    assert foreground_macos.is_occluded(WindowInfo(handle=51, title="微信读书")) is True
