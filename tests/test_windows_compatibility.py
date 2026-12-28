from types import SimpleNamespace

from weread_quiz import cli
from weread_quiz.models import Rect
from weread_quiz.window import finder, foreground
from weread_quiz.window.types import WindowInfo


def test_windows_finder_maps_native_window_rect(monkeypatch):
    def get_window_rect(_hwnd, rect_pointer):
        rect = rect_pointer._obj
        rect.left = 10
        rect.top = 20
        rect.right = 410
        rect.bottom = 620
        return 1

    monkeypatch.setattr(finder.ctypes, "windll", SimpleNamespace(
        user32=SimpleNamespace(GetWindowRect=get_window_rect)
    ), raising=False)

    assert finder._get_rect(7) == Rect(left=10, top=20, width=400, height=600)


def test_pk_runner_uses_a_stop_instruction_in_its_own_scope(monkeypatch, capsys):
    report = SimpleNamespace(
        questions=[],
        guessed=[],
        answered=True,
        summary=lambda: "done",
    )
    monkeypatch.setattr(cli, "usage_snapshot", lambda _vision: object())
    monkeypatch.setattr(cli, "usage_since", lambda _vision, _start: None)
    monkeypatch.setattr(cli, "emit_usage", lambda *_args: None)
    monkeypatch.setattr(cli, "run_pk", lambda *_args, **_kwargs: report)

    result = cli._run_pk_with_vision(
        cfg=SimpleNamespace(guess_on_failure=False),
        region=Rect(left=0, top=0, width=10, height=10),
        vision=SimpleNamespace(gate_summary=None),
        recorder=SimpleNamespace(run_dir="run"),
        dry_run=False,
        max_questions=1,
        stop_instruction=" Ctrl+C",
    )

    assert result == 0
    assert "想中止" in capsys.readouterr().out


def test_windows_restore_uses_numeric_handle_for_window_info(monkeypatch):
    shown = []
    user32 = SimpleNamespace(
        IsIconic=lambda _handle: True,
        ShowWindow=lambda handle, _command: shown.append(handle),
        SetForegroundWindow=lambda _handle: 1,
        BringWindowToTop=lambda _handle: None,
    )
    monkeypatch.setattr(foreground, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(
        foreground.ctypes,
        "windll",
        SimpleNamespace(user32=user32),
        raising=False,
    )
    monkeypatch.setattr(foreground, "set_topmost", lambda _handle: True)
    monkeypatch.setattr(foreground, "redraw", lambda _handle: None)
    monkeypatch.setattr(foreground.time, "sleep", lambda _seconds: None)

    foreground.bring_to_front(WindowInfo(handle=123, title="WeChat"))

    assert shown == [123]
