"""Mouse side buttons on Linux (#4): GTK's buttons 8/9 go back/forward like PenPal's own buttons; others are left
to the page."""
from penpal.__main__ import side_button_step


def test_side_buttons_go_back_and_forward():
    assert (side_button_step(8), side_button_step(9)) == (-1, 1)
    assert side_button_step(1) is None and side_button_step(3) is None
