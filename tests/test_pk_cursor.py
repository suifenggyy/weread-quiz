from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from weread_quiz import click
from weread_quiz.models import Rect
from weread_quiz.pk import runner as pk
from weread_quiz.pk.buttons import find_option_buttons
from weread_quiz.vision import VisionQuestion


@pytest.mark.parametrize(("over_option", "changed", "should_click"), [
    (True, False, True),
    (True, True, False),
    (False, False, False),
])
def test_preclick_retries_once_only_for_pointer_over_option(
    monkeypatch, over_option, changed, should_click,
):
    with Image.open(Path(__file__).parent / "fixtures" / "pk_two_options.png") as source:
        original = source.convert("RGB")
    obscured = original.copy()
    box = find_option_buttons(original)[0]
    ImageDraw.Draw(obscured).rectangle((130, box.top + 10, 136, box.top + 20), fill="white")
    new_frame = original.copy()
    if changed:
        ImageDraw.Draw(new_frame).rectangle((120, 310, 150, 320), fill="white")
    frames = iter([obscured, new_frame])
    region = Rect(1000, 100, 430, 788)
    aim = (1130, 100 + box.top + 10)
    pointer = [aim if over_option else (1010, 100 + box.top + 10)]
    moves, clicks, captures = [], [], []

    def move(x, y):
        moves.append((x, y))
        pointer[0] = (x, y)

    def grab(_):
        frame = next(frames)
        captures.append(frame)
        return frame

    def press(*args, **kwargs):
        clicks.append(args[0])
        pointer[0] = aim

    monkeypatch.setattr(click.pyautogui, "position", lambda: pointer[0])
    monkeypatch.setattr(click.pyautogui, "moveTo", move)
    monkeypatch.setattr(pk, "grab_screen", grab)
    monkeypatch.setattr(pk, "click_box", press)
    answer = VisionQuestion(stem="题干", options=["甲", "乙"], answer_index=0)

    result = pk.answer_one_question(
        region, object(), image=original, question=answer, captured_at=pk.time.monotonic(),
    )

    assert bool(clicks) is should_click
    assert len(captures) == (2 if over_option else 1)
    assert len(moves) == int(over_option) + int(should_click)
    assert all(region.left < x < region.left + box.left for x, _ in moves)
    assert result["skipped"] is not should_click
