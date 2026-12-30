"""保留真实逐题处理、道具点击及确认函数的流程集成测试。"""
from weread_quiz.daily import runner as daily
from weread_quiz.daily.props import PropState
from weread_quiz.models import Rect
from weread_quiz.vision import VisionQuestion
from test_daily_pipeline import clock, desktop  # noqa: F401


def test_swap_then_answer_uses_new_model_budget_and_only_counts_one_slot(desktop, clock, monkeypatch):
    class Vision:
        def __init__(self):
            self.calls = []

        def read_question(self, image, prompt=None, *, timeout=None, deadline=None):
            self.calls.append(deadline)
            clock.sleep(0.2)
            index = len(self.calls)
            return VisionQuestion(stem="换前题" if index == 1 else "换后题", options=["甲", "乙", "丙"],
                                  answer_index=None if index == 1 else index - 1,
                                  screen="question", progress_no=1 if index <= 2 else 2)

        def read_progress_number(self, image):
            return 1

    vision = Vision()
    config = daily.DailyConfig(Rect(0, 0, 430, 788), vision, verbose=False,
                               use_props_on_failure=True, max_questions=2)
    # 读数顺序：点击前判读 1、点击前复核 1、点击后确认 0。
    counts = iter([1, 1, 0])
    monkeypatch.setattr(daily, "read_props", lambda *a: [
        PropState("swap", next(counts), True, Rect(224, 630, 163, 70))])
    monkeypatch.setattr(daily, "wait_for_next_question", lambda *a, **k:
                        daily._WaitOutcome("next", desktop[0], captured_at=clock.now))
    # 换题的证据之一是"题干变了" —— 这里替身让像素判据成立。
    monkeypatch.setattr(daily, "is_new_question", lambda a, b: True)
    settlements = []
    monkeypatch.setattr(daily, "_read_final", lambda *a, **k: settlements.append(len(vision.calls)) or "success")

    report = daily.run_daily(config)

    assert report.outcome == "success"
    assert len(vision.calls) == 3 and vision.calls[1] > vision.calls[0]
    assert report.answered == 2 and len(report.questions) == 2
    assert report.progress_numbers == [1, 2]
    assert len(report.prop_uses) == 1 and report.prop_uses[0]["confirmed"]
    assert desktop[1] == [665, 390, 460]
    assert settlements == [3]


def _numbered_vision(clock, numbers, *, model_number=True):
    class Vision:
        def __init__(self):
            self.calls = []

        def read_question(self, image, prompt=None, *, timeout=None, deadline=None):
            number = numbers[min(len(self.calls), len(numbers) - 1)]
            self.calls.append(number)
            clock.sleep(0.2)
            return VisionQuestion(stem=f"题{number}", options=["甲", "乙", "丙"], answer_index=0,
                                  screen="question", progress_no=number if model_number else None)

        def read_progress_number(self, image):
            return numbers[min(len(self.calls), len(numbers) - 1)]

    return Vision()


def _run_numbered(desktop, clock, monkeypatch, vision):
    monkeypatch.setattr(daily, "wait_for_next_question", lambda *a, **k:
                        daily._WaitOutcome("next", desktop[0], captured_at=clock.now))
    finals = []
    monkeypatch.setattr(daily, "_read_final", lambda *a, **k: finals.append(len(vision.calls)) or "success")
    config = daily.DailyConfig(Rect(0, 0, 430, 788), vision, verbose=False)
    return daily.run_daily(config), finals


def test_starts_at_the_question_shown_when_earlier_ones_were_answered_by_hand(desktop, clock, monkeypatch):
    vision = _numbered_vision(clock, list(range(3, 13)))

    report, finals = _run_numbered(desktop, clock, monkeypatch, vision)

    # 界面从第 3 题开始：只答 3..12 这 10 题，答完第 12 题直接读结算页。
    assert report.outcome == "success"
    assert report.progress_numbers == list(range(3, 13))
    assert report.answered == 10 and finals == [10]


def test_jumps_forward_mid_run_when_questions_were_answered_by_hand(desktop, clock, monkeypatch):
    # 程序答完第 2 题后，人工连答到第 6 题；作答前读到界面题号就跟上。
    vision = _numbered_vision(clock, [1, 2, 6, 7, 8, 9, 10, 11, 12], model_number=False)

    report, finals = _run_numbered(desktop, clock, monkeypatch, vision)

    assert report.outcome == "success"
    assert report.answered == 9 and finals == [9]


def test_question_counter_never_moves_backward_or_past_the_last_question():
    config = daily.DailyConfig(Rect(0, 0, 430, 788), None, verbose=False)

    assert daily._jump_to_ui_number(config, 7, 5) == 7
    assert daily._jump_to_ui_number(config, 7, None) == 7
    assert daily._jump_to_ui_number(config, 7, 13) == 7
    assert daily._jump_to_ui_number(config, 7, 9) == 9
