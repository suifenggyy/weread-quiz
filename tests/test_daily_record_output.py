"""每日一答的终端逐题行：每题一行，答后反馈合成进去；明细只落盘。

与 PK 共用 record.format_question_line —— 两边的终端格式必须一样。
"""

import pytest
from PIL import Image

from weread_quiz.daily import runner as daily
from weread_quiz.daily.hybrid import DailyHybridReader
from weread_quiz.models import Rect
from test_daily_pipeline import Ocr, Vision, clock, desktop, read  # noqa: F401


class _Feedback:
    """假的答后反馈：按 _FEEDBACK_SEQUENCE 依次给结果。"""

    def __init__(self, mode):
        self.last_question = False
        self.status = "unknown"

    def start(self, before, box):
        pass

    def observe_now(self, grab):
        pass

    def observe(self, image):
        pass

    def sample_window(self, grab, **kwargs):
        pass

    def finish(self, result, *, recorder=None, verbose=True, label="本题",
               terminal=False):
        result["answer_feedback"] = (_FEEDBACK_SEQUENCE.pop(0)
                                      if _FEEDBACK_SEQUENCE else "unknown")


# 每题一个实例，状态得由外部队列喂 —— 用例按需预置。
_FEEDBACK_SEQUENCE = []


class _Recorder:
    echo = False

    def __init__(self):
        self.messages = []
        self.statuses = []

    def log(self, message):
        self.messages.append(message)

    def status(self, message):
        self.statuses.append(message)
        self.messages.append(message)

    def shot(self, name, image=None):
        pass


def _config(reader, recorder, **kwargs):
    return daily.DailyConfig(Rect(0, 0, 430, 788), reader, verbose=True,
                             recorder=recorder, **kwargs)


def _question_lines(output: str) -> list[str]:
    return [line for line in output.splitlines()
            if line.startswith("  ") and "→" in line]


def test_one_line_per_question_with_feedback_mark(desktop, monkeypatch, capsys):
    vision = Vision()
    reader = DailyHybridReader(vision, Ocr(read()), verbose=True)
    _FEEDBACK_SEQUENCE[:] = ["correct", "wrong"]
    monkeypatch.setattr(daily, "AnswerFeedback", _Feedback)
    monkeypatch.setattr(daily, "wait_for_next_question",
                        lambda *a, **k: daily._WaitOutcome("next", desktop[0],
                                                          captured_at=100.25))
    monkeypatch.setattr(daily, "_read_final", lambda cfg, **kwargs: "success")
    recorder = _Recorder()

    report = daily.run_daily(_config(reader, recorder, max_questions=2))
    assert report.outcome == "success" and report.answered == 2

    output = capsys.readouterr().out
    lines = _question_lines(output)
    assert len(lines) == 2
    assert lines[0].startswith("  1. ") and lines[0].endswith("✓")
    assert lines[1].startswith("  1. ") and lines[1].endswith("✗")
    # 逐题行里不再单独打一行「答后反馈」。
    assert "答后反馈" not in output
    assert any("正在等待第一题" in message for message in recorder.statuses)
    assert any("识别完成" in message and "选项" in message for message in recorder.statuses)
    assert any("点击已发送" in message for message in recorder.statuses)
    assert any("正在等待下一题" in message for message in recorder.statuses)
    assert any("每日一答结束" in message for message in recorder.statuses)


def test_per_question_token_only_goes_to_log(desktop, monkeypatch, capsys):
    vision = Vision()
    reader = DailyHybridReader(vision, Ocr(read()), verbose=True)
    recorder = _Recorder()
    monkeypatch.setattr(daily, "AnswerFeedback", _Feedback)
    monkeypatch.setattr(daily, "wait_for_next_question",
                        lambda *a, **k: daily._WaitOutcome("next", desktop[0],
                                                          captured_at=100.25))
    monkeypatch.setattr(daily, "_read_final", lambda cfg, **kwargs: "success")

    daily.run_daily(_config(reader, recorder, max_questions=2))
    output = capsys.readouterr().out
    assert "第 1 题 token" not in output
    assert any("第 1 题 token" in message for message in recorder.messages)


def test_first_question_timeout_saves_last_frame_and_reports_paths(
    monkeypatch, clock, tmp_path
):
    image = Image.new("RGB", (430, 788), "gray")
    monkeypatch.setattr(daily, "grab_screen", lambda _region: image)
    monkeypatch.setattr(daily, "is_blank_frame", lambda _image: False)
    monkeypatch.setattr(daily, "is_question_screen", lambda _image: False)
    recorder = _Recorder()
    recorder.run_dir = tmp_path
    recorder.shot = lambda name, image=None: (
        image.save(path := tmp_path / f"{name}.png") or path
    )
    cfg = daily.DailyConfig(
        Rect(0, 0, 430, 788), Vision(), verbose=False, recorder=recorder
    )
    context = daily.DailyCaptureContext()

    found, question = daily.wait_for_question(
        cfg, timeout=0.5, capture_context=context
    )

    assert found is None and question is None
    assert context.timeout_screenshot == tmp_path / "first_question_timeout.png"
    assert context.timeout_screenshot.exists()
    report = daily.DailyReport()
    monkeypatch.setattr(daily, "wait_for_question", lambda *args, **kwargs: (None, None))
    daily._wait_first_question(cfg, report, capture_context=context)
    assert str(context.timeout_screenshot) in report.error
    assert str(tmp_path) in report.error


def test_dry_run_line_marks_not_clicked(desktop, capsys):
    vision = Vision()
    reader = DailyHybridReader(vision, Ocr(read()), verbose=True)

    report = daily.run_daily(_config(reader, _Recorder(), dry_run=True))
    assert report.outcome == "dry_run"

    lines = _question_lines(capsys.readouterr().out)
    assert len(lines) == 1
    assert lines[0].endswith("（未点击）")


def test_skipped_question_is_not_reported_as_answered(desktop, monkeypatch, capsys):
    vision = Vision()
    reader = DailyHybridReader(vision, Ocr(read()), verbose=True)
    monkeypatch.setattr(daily, "AnswerFeedback", _Feedback)
    monkeypatch.setattr(daily, "wait_for_next_question",
                        lambda *a, **k: daily._WaitOutcome("next", desktop[0],
                                                          captured_at=100.25))
    monkeypatch.setattr(daily, "_read_final", lambda cfg, **kwargs: "success")

    real = daily.answer_one_question

    def skipped(*args, **kwargs):
        result = real(*args, **kwargs)
        result["skipped"] = True
        result["error"] = "screen_changed"
        return result

    monkeypatch.setattr(daily, "answer_one_question", skipped)
    report = daily.run_daily(_config(reader, _Recorder(), max_questions=1))

    lines = _question_lines(capsys.readouterr().out)
    assert lines and "跳过（screen_changed），未点击" in lines[0]
    assert lines[0].endswith("-")
    assert report.skipped == 1 and report.answered == 0


def test_missing_first_question_reports_not_started_and_next_action(
        monkeypatch, capsys):
    reader = DailyHybridReader(Vision(), Ocr(read()), verbose=False)
    recorder = _Recorder()
    monkeypatch.setattr(daily, "wait_for_question", lambda *args, **kwargs: (None, None))

    report = daily.run_daily(_config(reader, recorder))

    assert report.outcome == "error"
    assert any("答题未开始" in message for message in recorder.statuses)
    assert any("请确认小程序已点" in message for message in recorder.statuses)


@pytest.mark.parametrize("skipped", [True, False])
def test_revive_log_distinguishes_no_click_from_wrong_answer(
        desktop, monkeypatch, skipped):
    reader = DailyHybridReader(Vision(), Ocr(read()), verbose=False)
    recorder = _Recorder()
    monkeypatch.setattr(daily, "AnswerFeedback", _Feedback)
    monkeypatch.setattr(daily, "is_same_question", lambda a, b: not skipped)
    monkeypatch.setattr(daily, "wait_for_next_question", lambda *a, **k:
                        daily._WaitOutcome("revive", reason="读到复活文字"))
    report = daily.run_daily(_config(reader, recorder))
    assert report.outcome == "wrong"  # 保持现有结果枚举兼容，只修正描述。
    if skipped:
        assert report.answered == 0 and not desktop[1]
        assert "未点击" in report.summary()
        assert "答错" not in report.summary()
        assert any("（跳过未点击）" in message and "耗时" in message
                   for message in recorder.messages)
        assert not any("（点击完成）" in message for message in recorder.messages)
    else:
        assert report.answered == 1 and len(desktop[1]) == 1
        assert "答错" in report.summary()
        assert any("（点击完成）" in message for message in recorder.messages)


def test_first_question_wait_follows_moved_window(monkeypatch, clock):
    """进入游戏后小程序窗口挪了位置：等首题要改按新位置抓屏，而不是一直抓旧区域。"""
    from weread_quiz.daily import screen

    moved = Rect(2445, 540, 414, 780)
    question = Image.new("RGB", (430, 810), "blue")
    elsewhere = Image.new("RGB", (430, 810), "gray")
    regions = []

    def grab(region):
        regions.append(region)
        return question if region == moved else elsewhere

    monkeypatch.setattr(daily, "grab_screen", grab)
    monkeypatch.setattr(daily, "is_blank_frame", lambda _image: False)
    monkeypatch.setattr(daily, "is_question_screen", lambda image: image is question)
    monkeypatch.setattr(screen, "has_rendered_stem", lambda _image: True)
    monkeypatch.setattr(daily, "has_answer_reveal", lambda _image: False)
    monkeypatch.setattr(daily, "is_question_stable", lambda a, b: True)
    recorder = _Recorder()
    cfg = daily.DailyConfig(Rect(2499, 559, 414, 780), object(), verbose=False,
                            recorder=recorder, relocate=lambda: moved)

    found, _ = daily.wait_for_question(cfg, timeout=10.0)

    assert found is question
    assert cfg.region == moved
    assert regions[0] == Rect(2499, 559, 414, 780)
    assert any("小程序窗口位置变化" in message for message in recorder.messages)


def test_first_question_wait_raises_covered_window(monkeypatch, clock):
    """用户切到别的应用把小程序压住：等首题要把它置前，置前后才能抓到题面。"""
    from weread_quiz.daily import screen

    question = Image.new("RGB", (430, 810), "blue")
    covered = Image.new("RGB", (430, 810), "white")
    state = {"covered": True}
    monkeypatch.setattr(daily, "grab_screen",
                        lambda _region: covered if state["covered"] else question)
    monkeypatch.setattr(daily, "is_blank_frame", lambda _image: False)
    monkeypatch.setattr(daily, "is_question_screen", lambda image: image is question)
    monkeypatch.setattr(screen, "has_rendered_stem", lambda _image: True)
    monkeypatch.setattr(daily, "has_answer_reveal", lambda _image: False)
    monkeypatch.setattr(daily, "is_question_stable", lambda a, b: True)

    def ensure_visible():
        was_covered = state["covered"]
        state["covered"] = False
        return was_covered

    recorder = _Recorder()
    cfg = daily.DailyConfig(Rect(2135, 703, 414, 780), object(), verbose=False,
                            recorder=recorder, ensure_visible=ensure_visible)

    found, _ = daily.wait_for_question(cfg, timeout=10.0)

    assert found is question
    assert any("已重新置前" in message for message in recorder.messages)


def test_progress_line_tolerates_taller_macos_window():
    """macOS 窗口比 Windows 样本高，内容放大约 4%，题号会滑出固定的 y200..210。"""
    from pathlib import Path
    from weread_quiz.daily import screen

    image = Image.open(Path(__file__).parent / "fixtures" / "daily_poem_three_options.png")
    content = image.convert("RGB").crop((0, 0, 422, 780))
    scaled = content.resize((439, 811)).crop((0, 0, 430, 810))

    assert screen.is_question_screen(scaled)


def test_real_macos_tilted_two_line_question_is_recognized():
    """macOS 实拍：题号行在 y214..225（固定带 y200..210 一个像素都碰不到），题干两行。"""
    from pathlib import Path
    from weread_quiz.daily import screen
    from weread_quiz.daily.buttons import find_option_buttons

    fixtures = Path(__file__).parent / "fixtures"
    image = Image.open(fixtures / "daily_macos_tilted_two_line.png").convert("RGB")

    top, bottom = screen.find_progress_band(image)
    assert 210 <= top <= 216 and 222 <= bottom <= 228
    assert len(find_option_buttons(image)) == 2
    assert screen.is_question_screen(image) and screen.has_rendered_stem(image)

    revive = Image.open(fixtures / "daily_macos_revive.png").convert("RGB")
    assert screen.find_progress_band(revive) is None
    assert not screen.is_question_screen(revive)


def test_first_question_wait_accepts_frame_when_ocr_reads_number(monkeypatch, clock):
    """学 PK：像素门控不过时 OCR 题号行，读出第N题就开始答题，而不是等到超时。"""
    frame = Image.new("RGB", (430, 810), "navy")
    monkeypatch.setattr(daily, "grab_screen", lambda _region: frame)
    monkeypatch.setattr(daily, "is_blank_frame", lambda _image: False)
    monkeypatch.setattr(daily, "is_question_screen", lambda _image: False)
    monkeypatch.setattr(daily, "has_answer_reveal", lambda _image: False)
    reads = []

    class Vision:
        def read_progress_number(self, image):
            reads.append(image)
            return 1 if len(reads) >= 2 else None

    recorder = _Recorder()
    cfg = daily.DailyConfig(Rect(0, 0, 414, 780), Vision(), verbose=False, recorder=recorder)

    found, question = daily.wait_for_question(cfg, timeout=10.0)

    assert found is frame and question is None
    assert len(reads) == 2
    assert any("OCR 读到题号第1题" in m for m in recorder.messages)


def test_first_question_wait_records_gate_diagnostics(monkeypatch, clock):
    other = Image.new("RGB", (430, 810), "black")
    monkeypatch.setattr(daily, "grab_screen", lambda _region: other)
    recorder = _Recorder()
    cfg = daily.DailyConfig(Rect(0, 0, 414, 780), object(), verbose=False, recorder=recorder)

    daily.wait_for_question(cfg, timeout=3.0)

    diagnostics = [m for m in recorder.messages if m.startswith("首题等待诊断")]
    assert diagnostics and "题号行=无" in diagnostics[0] and "按钮=0" in diagnostics[0]
    assert "截图=未保存" in diagnostics[0]
