import pytest

from weread_quiz import abort, cli, config, dpi
from weread_quiz.errors import DesktopPermissionError
from weread_quiz.window import foreground
from weread_quiz.window.types import WindowInfo


@pytest.mark.parametrize(
    "arguments",
    [
        ["pk"],
        ["daily", "--route", "daily-days"],
        ["daily", "--route", "daily-coins"],
    ],
)
def test_permission_denial_stops_before_loading_model_config(
    monkeypatch, capsys, arguments
):
    monkeypatch.setattr(dpi, "init_dpi_awareness", lambda: 2.0)

    def deny_permissions():
        raise DesktopPermissionError("缺少 macOS 权限：屏幕录制")

    monkeypatch.setattr(foreground, "ensure_desktop_permissions", deny_permissions)
    monkeypatch.setattr(
        config.AppConfig,
        "from_env",
        classmethod(lambda _cls: pytest.fail("model config loaded without permission")),
    )

    assert cli.main(arguments) == 2
    assert "屏幕录制" in capsys.readouterr().err


def test_macos_stop_message_uses_failsafe_and_terminal_interrupt(monkeypatch):
    monkeypatch.setattr(abort.sys, "platform", "darwin")

    warning, instruction = abort.stop_messages(False)

    assert warning is not None and "不支持全局 Esc" in warning
    assert "左上角" in instruction
    assert "Ctrl+C" in instruction
    assert "Esc" not in instruction


def test_windows_stop_message_keeps_esc(monkeypatch):
    monkeypatch.setattr(abort.sys, "platform", "win32")

    warning, instruction = abort.stop_messages(True)

    assert warning is None
    assert instruction == "就按 Esc 键"


def test_macos_capture_region_uses_embedded_portrait_viewport(monkeypatch):
    expected = object()
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    monkeypatch.setattr(
        "weread_quiz.window.viewport_macos.resolve_capture_region",
        lambda window: expected if window.handle == 51 else None,
    )

    assert cli._capture_region(WindowInfo(handle=51, title="WeChat")) is expected


def test_windows_capture_region_remains_the_native_window(monkeypatch):
    window = WindowInfo(
        handle=51,
        title="WeChat",
        left=10,
        top=20,
        width=500,
        height=800,
    )
    monkeypatch.setattr(cli.sys, "platform", "win32")

    assert cli._capture_region(window) == window.to_rect()
