from PIL import Image

from weread_quiz import advance
from weread_quiz.models import Rect


class _Recorder:
    def __init__(self, screenshot):
        self.statuses = []
        self.messages = []
        self.screenshot = screenshot

    def status(self, message):
        self.statuses.append(message)

    def log(self, message):
        self.messages.append(message)

    def shot(self, name):
        return self.screenshot


def _line(text="开始游戏"):
    return [(text, 0.99, ((10, 10), (60, 10), (60, 30), (10, 30)))]


def _prepare_navigation(monkeypatch):
    monkeypatch.setattr(advance, "grab_screen", lambda _region: Image.new("RGB", (430, 788)))
    monkeypatch.setattr(advance, "is_blank_frame", lambda _image: False)


def test_navigation_reports_recheck_click_and_wait_for_question(monkeypatch, tmp_path):
    _prepare_navigation(monkeypatch)
    monkeypatch.setattr(advance, "_read_all_lines", lambda _ocr, _image: _line())
    clicks = []
    monkeypatch.setattr(advance, "click_box", lambda *args: clicks.append(args))
    recorder = _Recorder(tmp_path / "advance_stuck.png")

    result = advance.advance_to_question(
        region=Rect(0, 0, 430, 788),
        ocr=object(),
        recorder=recorder,
        targets=("开始游戏",),
        is_question_page=lambda _image: False,
        timeout=1,
    )

    assert result is True
    assert clicks
    assert any("识别到入口「开始游戏」" in message for message in recorder.statuses)
    assert any("复核通过" in message for message in recorder.statuses)
    assert any("首题确认" in message for message in recorder.statuses)
    assert recorder.statuses.index(next(
        message for message in recorder.statuses if "识别到入口" in message
    )) < recorder.statuses.index(next(
        message for message in recorder.statuses if "复核通过" in message
    ))


def test_navigation_timeout_reports_not_started_and_evidence(monkeypatch, tmp_path):
    _prepare_navigation(monkeypatch)
    calls = 0

    def read_lines(_ocr, _image):
        nonlocal calls
        calls += 1
        return _line() if calls == 1 else []

    monkeypatch.setattr(advance, "_read_all_lines", read_lines)
    monkeypatch.setattr(advance.time, "sleep", lambda _seconds: None)
    recorder = _Recorder(tmp_path / "advance_stuck.png")

    result = advance.advance_to_question(
        region=Rect(0, 0, 430, 788),
        ocr=object(),
        recorder=recorder,
        targets=("开始游戏",),
        is_question_page=lambda _image: False,
        timeout=0.01,
        poll_interval=0,
    )

    assert result is False
    failure = recorder.statuses[-1]
    assert "答题尚未开始" in failure
    assert str(recorder.screenshot) in failure
    assert "手动进入答题页" in failure
