"""逐题行：题号、题干、答案与答后反馈合成一行；反馈未知不当作答对。"""

import pytest
from PIL import Image

from weread_quiz import cli
from weread_quiz import main as wq_main
from weread_quiz.models import Rect
from weread_quiz.pk import runner as pk
from weread_quiz.vision import VisionQuestion


class _Recorder:
    def __init__(self):
        self.statuses = []
        self.messages = []
        self.run_dir = "test-run"

    def status(self, message):
        self.statuses.append(message)
        self.messages.append(message)

    def log(self, message):
        self.messages.append(message)

    def shot(self, name, image=None):
        return name


def question(**changes):
    result = {"stem": "题目", "options": ["甲", "乙"], "answer": 1,
              "ui_number": 1, "answer_feedback": "correct"}
    result.update(changes)
    return result


def line(result, *, ui_number=1, question_no=1) -> str:
    return pk.format_question_line(result, ui_number=ui_number,
                                   question_no=question_no)


@pytest.mark.parametrize("feedback, mark", [
    ("correct", "✓"), ("wrong", "✗"), ("unknown", "?"), (None, "?"),
])
def test_line_shows_observed_feedback(feedback, mark):
    assert line(question(answer_feedback=feedback)) == f"  1. 题目 → 乙  {mark}"


def test_missing_feedback_is_not_assumed_correct():
    result = question()
    del result["answer_feedback"]
    assert line(result).endswith("?")


def test_unknown_number_is_marked_as_round():
    result = question(ui_number=None)
    assert line(result, ui_number=None, question_no=3).startswith("  第3轮.")


def test_last_question_uses_round_number_as_label():
    result = question(ui_number=None, ui_number_text="最后一题·分数翻倍")
    assert line(result, ui_number=None, question_no=10).startswith("  10.")


def test_guess_still_shows_feedback():
    text = line(question(guessed=True, answer_feedback="wrong", error="识别超时"))
    assert "蒙第一个" in text and "识别超时" in text
    assert text.endswith("✗")


def test_skipped_question_is_not_reported_as_answered():
    text = line(question(skipped=True, reason="screen_changed", answer=None))
    assert "跳过（screen_changed）" in text and "未点击" in text
    assert "✓" not in text and "答对" not in text


def test_bare_index_question_shows_the_ordinal():
    text = line(question(options=[], answer=1, bare_index=True))
    assert "模型只回序号 2" in text


class _FakeStream:
    def __init__(self):
        self.calls = []

    def reconfigure(self, **kwargs):
        self.calls.append(kwargs)


def test_terminal_output_is_forced_to_utf8(monkeypatch):
    """GBK 环境把输出重定向到文件时，✓/⚠ 编不出来 —— 入口统一改 UTF-8。

    不改的话 print 会抛 UnicodeEncodeError，把答题循环打断在半路。
    """
    out, err = _FakeStream(), _FakeStream()
    monkeypatch.setattr(wq_main.sys, "stdout", out)
    monkeypatch.setattr(wq_main.sys, "stderr", err)
    wq_main._force_utf8_output()
    assert out.calls == [{"encoding": "utf-8", "errors": "replace"}]
    assert err.calls == [{"encoding": "utf-8", "errors": "replace"}]


def test_cli_entry_point_forces_utf8(monkeypatch):
    """cli.main() 也要改编码 —— 它可以不经 main 模块被直接调用。"""

    class _Stop(Exception):
        pass

    def _stop():
        raise _Stop

    monkeypatch.setattr(cli, "_force_utf8_output", _stop)
    with pytest.raises(_Stop):
        cli.main(["pk"])


def test_pk_wait_timeout_reports_that_no_question_was_answered(monkeypatch):
    recorder = _Recorder()
    monkeypatch.setattr(pk, "wait_for_question", lambda *args, **kwargs: (None, None))

    report = pk.run_pk(None, object(), recorder=recorder, verbose=False)

    assert report.outcome == "error"
    assert any("答题尚未开始" in message for message in recorder.statuses)
    assert any("自动匹配" in message and "重试" in message
               for message in recorder.statuses)


def test_pk_wait_timeout_saves_last_frame_and_reports_paths(
    monkeypatch, tmp_path
):
    from pathlib import Path

    image = Image.new("RGB", (430, 788), "gray")
    recorder = _Recorder()
    recorder.run_dir = tmp_path

    def save_shot(name, image=None):
        path = Path(tmp_path) / f"{name}.png"
        image.save(path)
        return path

    recorder.shot = save_shot
    now = [100.0]
    monkeypatch.setattr(pk.time, "time", lambda: now[0])
    monkeypatch.setattr(pk.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(pk.time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(
        pk, "_poll_sleep", lambda _totals: now.__setitem__(0, now[0] + 0.2)
    )
    monkeypatch.setattr(pk, "grab_screen", lambda _region: image)
    monkeypatch.setattr(pk, "is_blank_frame", lambda _image: False)
    monkeypatch.setattr(pk, "looks_like_question_template", lambda _image: False)
    monkeypatch.setattr(pk, "has_rendered_stem", lambda _image: False)
    monkeypatch.setattr(pk, "_read_progress_line", lambda *_args: (False, ""))

    report = pk.run_pk(
        None,
        object(),
        recorder=recorder,
        verbose=False,
    )

    screenshot = tmp_path / "first_question_timeout.png"
    assert report.outcome == "error"
    assert screenshot.exists()
    assert str(screenshot) in report.error
    assert any(str(screenshot) in message and str(tmp_path) in message
               for message in recorder.statuses)


def test_pk_run_reports_question_data_and_final_outcome(monkeypatch):
    recorder = _Recorder()
    image = Image.new("RGB", (430, 788))

    def wait_for_question(_region, _vision, *, capture_context, **kwargs):
        capture_context.progress_text = "第 1 题 共 10 题"
        return image, None

    monkeypatch.setattr(pk, "wait_for_question", wait_for_question)
    monkeypatch.setattr(
        pk,
        "answer_one_question",
        lambda *args, **kwargs: {
            "stem": "合成题干",
            "options": ["甲", "乙"],
            "answer": 1,
            "guessed": False,
            "skipped": False,
            "error": "",
        },
    )
    monkeypatch.setattr(pk, "wait_for_next_question", lambda *args, **kwargs: (None, None))
    monkeypatch.setattr(pk, "_read_final", lambda *args, **kwargs: None)

    report = pk.run_pk(
        None,
        object(),
        max_questions=1,
        recorder=recorder,
        verbose=False,
        next_question_delay=0,
    )

    assert report.questions
    assert any("已确认 PK 答题页" in message for message in recorder.statuses)
    assert any("题干「合成题干」" in message and "模型选择「乙」" in message
               for message in recorder.statuses)
    assert any("PK 答题中止" in message for message in recorder.statuses)


def test_pk_round_limit_does_not_report_match_as_finished(monkeypatch):
    from types import SimpleNamespace
    from weread_quiz import result as result_module

    recorder = _Recorder()
    image = Image.new("RGB", (430, 788))

    def wait_for_question(_region, _vision, *, capture_context, **kwargs):
        capture_context.progress_text = "第 1 题 共 10 题"
        return image, None

    def wait_for_next_question(*_args, capture_context, **_kwargs):
        capture_context.progress_text = "第 2 题 共 10 题"
        return image, None

    monkeypatch.setattr(pk, "wait_for_question", wait_for_question)
    monkeypatch.setattr(
        pk,
        "answer_one_question",
        lambda *args, **kwargs: {
            "stem": "仍在进行的题",
            "options": ["甲", "乙"],
            "answer": 0,
            "guessed": False,
            "skipped": False,
            "error": "",
        },
    )
    monkeypatch.setattr(pk, "wait_for_next_question", wait_for_next_question)
    monkeypatch.setattr(pk, "grab_screen", lambda _region: image)
    monkeypatch.setattr(pk.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(
        result_module,
        "read_result",
        lambda *args, **kwargs: {"result": "胜利"},
    )

    report = pk.run_pk(
        None,
        SimpleNamespace(_ocr=None),
        max_questions=1,
        recorder=recorder,
        verbose=False,
        next_question_delay=0,
    )

    assert report.outcome == "questions_exhausted"
    assert "对局未结束" in report.error
    assert report.final == {}
    assert any("轮数上限" in message and "对局尚未结束" in message
               for message in recorder.statuses)
    assert not any("PK 对局结束" in message for message in recorder.statuses)


def test_pk_final_status_reports_result_and_score(monkeypatch):
    from types import SimpleNamespace
    from weread_quiz import result as result_module

    recorder = _Recorder()
    report = pk.PKReport()
    monkeypatch.setattr(pk.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(pk, "grab_screen", lambda _region: object())
    monkeypatch.setattr(pk, "_read_final_score", lambda _context, _ocr: (12, 10))
    monkeypatch.setattr(
        result_module,
        "read_result",
        lambda *args, **kwargs: {"result": "胜利", "score": "奖励 5 分"},
    )

    pk._read_final(None, report, SimpleNamespace(_ocr=None), recorder, verbose=False)

    assert any("结果 胜利" in message and "最终比分 12:10" in message
               and "奖励 5 分" in message for message in recorder.statuses)


def test_pk_click_status_brackets_the_actual_click(monkeypatch):
    recorder = _Recorder()
    image = Image.new("RGB", (430, 788))
    context = pk.PKCaptureContext(captured_at=pk.time.monotonic(), question_no=1)
    clicks = []
    monkeypatch.setattr(pk, "is_question_screen", lambda _image: True)
    monkeypatch.setattr(
        pk,
        "find_option_buttons",
        lambda _image: [Rect(60, 400, 310, 44), Rect(60, 480, 310, 44)],
    )
    monkeypatch.setattr(pk, "grab_screen", lambda _region: image)
    monkeypatch.setattr(pk, "is_same_question", lambda *_args: True)
    monkeypatch.setattr(pk, "click_box", lambda *args, **kwargs: clicks.append(args))

    pk.answer_one_question(
        Rect(0, 0, 430, 788),
        object(),
        image=image,
        question=VisionQuestion(
            stem="点选题", options=["甲", "乙"], answer_index=1, screen="question"
        ),
        recorder=recorder,
        question_no=1,
        verbose=False,
        captured_at=context.captured_at,
        capture_context=context,
    )

    assert clicks
    before, after = [message for message in recorder.statuses
                     if "点击前" in message or "点击已发送" in message]
    assert "复核通过" in before and "乙" in before
    assert "点击已发送" in after
    assert recorder.statuses.index(before) < recorder.statuses.index(after)


def test_pk_skip_status_explains_no_click(monkeypatch):
    recorder = _Recorder()
    image = Image.new("RGB", (430, 788))
    next_question_no = [2]

    def wait_for_question(_region, _vision, *, capture_context, **kwargs):
        capture_context.progress_text = "第 1 题 共 10 题"
        return image, None

    def wait_for_next_question(*_args, capture_context, **_kwargs):
        number = next_question_no[0]
        next_question_no[0] += 1
        capture_context.progress_text = f"第 {number} 题 共 10 题"
        return (image, None) if number == 2 else (None, None)

    monkeypatch.setattr(pk, "wait_for_question", wait_for_question)
    monkeypatch.setattr(
        pk,
        "answer_one_question",
        lambda *args, **kwargs: {
            "stem": "变化的题",
            "options": ["甲", "乙"],
            "answer": None,
            "guessed": False,
            "skipped": True,
            "reason": "screen_changed",
            "error": "",
        },
    )
    monkeypatch.setattr(pk, "wait_for_next_question", wait_for_next_question)
    monkeypatch.setattr(pk, "_read_final", lambda *args, **kwargs: None)

    pk.run_pk(
        None,
        object(),
        max_questions=2,
        recorder=recorder,
        verbose=False,
        next_question_delay=0,
    )

    assert any("已跳过，未点击" in message and "题面已变化" in message
               for message in recorder.statuses)
    assert any("第 2 题已跳过" in message for message in recorder.statuses)


def test_pk_dry_run_writes_recognition_and_no_click_outcome(monkeypatch):
    from types import SimpleNamespace

    recorder = _Recorder()
    image = Image.new("RGB", (430, 788))
    question = VisionQuestion(
        stem="dry-run题干", options=["甲", "乙"], answer_index=1, screen="question"
    )
    monkeypatch.setattr(cli, "wait_for_question", lambda *args, **kwargs: (image, question))
    monkeypatch.setattr(
        "weread_quiz.pk.buttons.find_option_buttons",
        lambda _image: [SimpleNamespace(center_y=320), SimpleNamespace(center_y=390)],
    )

    result = cli._run_pk_with_vision(
        SimpleNamespace(guess_on_failure=True),
        Rect(0, 0, 430, 788),
        SimpleNamespace(usage=None, last_question_usage=None, _ocr=None),
        recorder,
        dry_run=True,
        max_questions=1,
        stop_instruction="",
    )

    assert result == 0
    assert any("dry-run" in message and "正在等待" in message
               for message in recorder.statuses)
    assert any("dry-run题干" in message and "模型选择「乙」" in message
               for message in recorder.statuses)
    assert any("未点击" in message and "识别完成" in message
               for message in recorder.statuses)


@pytest.mark.parametrize(
    ("image", "question", "expected_result", "expected_status"),
    [
        (None, None, 1, "等待答题页超时"),
        (Image.new("RGB", (430, 788)), None, 0, "未取得模型答案"),
    ],
)
def test_pk_dry_run_reports_wait_and_recognition_failures(
    monkeypatch, image, question, expected_result, expected_status
):
    from types import SimpleNamespace

    recorder = _Recorder()
    vision = SimpleNamespace(
        usage=None, last_question_usage=None, _ocr=None,
        read_question=lambda *args, **kwargs: question,
    )
    monkeypatch.setattr(
        cli, "wait_for_question", lambda *args, **kwargs: (image, question)
    )

    result = cli._run_pk_with_vision(
        SimpleNamespace(guess_on_failure=True),
        Rect(0, 0, 430, 788),
        vision,
        recorder,
        dry_run=True,
        max_questions=1,
        stop_instruction="",
    )

    assert result == expected_result
    assert any(expected_status in message for message in recorder.statuses)
    if image is not None:
        assert any("未点击" in message for message in recorder.statuses)


def test_pk_dry_run_reports_model_recognition_exception_without_details(monkeypatch):
    from types import SimpleNamespace
    from weread_quiz.errors import RecognitionTimeout

    recorder = _Recorder()
    image = Image.new("RGB", (430, 788))

    def fail_recognition(*args, **kwargs):
        raise RecognitionTimeout("secret request detail")

    monkeypatch.setattr(
        cli, "wait_for_question", lambda *args, **kwargs: (image, None)
    )

    result = cli._run_pk_with_vision(
        SimpleNamespace(guess_on_failure=True),
        Rect(0, 0, 430, 788),
        SimpleNamespace(
            usage=None, last_question_usage=None, _ocr=None,
            read_question=fail_recognition,
        ),
        recorder,
        dry_run=True,
        max_questions=1,
        stop_instruction="",
    )

    assert result == 1
    assert any("RecognitionTimeout" in message and "未取得答案" in message
               for message in recorder.statuses)
    assert all("secret request detail" not in message for message in recorder.messages)
    assert any("未点击" in message for message in recorder.statuses)
