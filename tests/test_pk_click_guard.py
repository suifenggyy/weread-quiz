import pytest
from PIL import Image, ImageDraw

from weread_quiz.pk.buttons import find_option_buttons
from weread_quiz.pk.screen import is_question_stable, is_same_question


def _frame(offset=0, *, attachment=False, changed_option=False, changed_stem=False):
    image = Image.new("RGB", (430, 788), (10, 15, 20))
    draw = ImageDraw.Draw(image)
    cyan = (0, 200, 215)
    draw.rectangle((180, 307, 220 + 10 * changed_stem, 314), fill="white")
    for top in (380, 450 + offset):
        draw.rectangle((74, top, 356, top + 44), outline=cyan, width=2)
    if attachment:
        draw.line((85, 433, 85, 450), fill=cyan)
    draw.rectangle((200, 398, 217, 405), fill="white")
    draw.rectangle((200, 468, 217 + 10 * changed_option, 475), fill="white")
    return image


def test_thin_contour_attachment_does_not_move_button():
    original = _frame()
    attached = _frame(attachment=True)
    assert find_option_buttons(attached) == find_option_buttons(original)
    assert is_same_question(original, attached)


@pytest.mark.parametrize("offset", [-8, 8])
def test_click_guard_allows_eight_pixels_of_vertical_jitter(offset):
    original = _frame()
    fresh = _frame(offset)
    assert not is_question_stable(original, fresh)
    assert is_same_question(original, fresh)


@pytest.mark.parametrize("changes", [
    {"offset": 9}, {"offset": 8, "changed_option": True},
    {"offset": 8, "changed_stem": True},
])
def test_click_guard_rejects_larger_motion_or_changed_text(changes):
    assert not is_same_question(_frame(), _frame(**changes))
