from pathlib import Path

import pytest
from PIL import Image

from weread_quiz.pk.runner import _is_next_question_ready
from weread_quiz.pk.screen import looks_like_question_template

FIXTURES = Path(__file__).parent / "fixtures"


def _frame(name, height, offset=0):
    with Image.open(FIXTURES / name) as source:
        image = Image.new("RGB", (source.width, height))
        image.paste(source, (0, offset))
    return image


@pytest.mark.parametrize(("height", "offset"), [(788, 0), (930, 0), (917, 20)])
def test_next_pk_question_at_different_window_heights(height, offset):
    previous = _frame("pk_two_options.png", height, offset)
    current = _frame("pk_shifted_options.png", height, offset)
    assert _is_next_question_ready(current, previous)
    assert not _is_next_question_ready(current, current)


@pytest.mark.parametrize("name", ["daily_poem_three_options.png", None])
def test_tall_window_without_pk_card_does_not_match(name):
    image = _frame(name, 930) if name else Image.new("RGB", (430, 930))
    assert looks_like_question_template(image) is False
