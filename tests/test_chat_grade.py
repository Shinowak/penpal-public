"""The chat knows as much as the window shows (ADR 0015, #73): with the grade suggestion off an unconfirmed work
reaches the AI with its points but no grade – no final grade, no criterion level – and the AI is told not to name
or estimate one; otherwise the short form of the shown grade."""
import pytest

from penpal import chat

TPL = {"blocks": [{"id": "b", "kind": "parts", "parts": [
    {"id": "A1", "title": "Aufgabe 1", "max": 10, "criteria": ["1"]},
    {"id": "A2", "title": "Aufgabe 2", "max": 10, "criteria": ["1"]}]}],
    "criteria": [{"id": "1", "code": {"en": "AO1"}, "name": {"en": "Knowledge"}}]}
FULL = {"parts": {"A1": {"points": 8}, "A2": {"points": 7}}}   # 15 / 20 → 7.5 on S4–S6


def told(sub, suggest, scale_id="es-s4-6"):
    cls = {"id": "c1", "name": "S5", "subject": "history", "scale_id": scale_id, "students": [{"id": "s1", "name": "Johanna Klein"}],
           "curricula": []}
    a = {"title": "Test", "template": TPL, "grade_suggestion": suggest,
         "submissions": {"s1": {"transcript": "Text"} | sub}}
    return chat._tool("pupil_work", {"pupil": "Johanna Klein"}, a, cls, "de", False)


def test_a_withheld_grade_reaches_the_ai_as_points_only(sandbox):
    text = told({"assessment": FULL}, suggest=False)
    assert "15 / 20 BE" in text and "8 of 10 BE" in text
    assert "no grade yet" in text and "do not name or estimate a grade" in text
    for grade in ("7.5", "· C", "level"):  # no grade, no criterion level
        assert grade not in text, grade


def test_a_shown_grade_brings_the_criterion_level_along(sandbox):
    """The other side of the test above: the level is there once the grade is shown – so its absence means hidden."""
    assert any(line.startswith("AO1 Knowledge:") and line.endswith(", level 7.5") for line in told({"assessment": FULL}, suggest=True).splitlines())


@pytest.mark.parametrize("sub, suggest, scale_id, line", [
    ({"assessment": FULL}, True, "es-s4-6", "GRADE: 7.5"),
    ({"assessment": FULL, "confirmed": True}, False, "es-s4-6", "GRADE: 7.5"),
    ({"assessment": FULL, "final_override": "13"}, False, "de-np15-he", "GRADE: 13 NP (set by the teacher)"),
])
def test_a_shown_grade_reaches_the_ai_in_the_short_form(sandbox, sub, suggest, scale_id, line):
    assert line in told(sub, suggest, scale_id).splitlines()


def test_the_chat_overview_has_the_numbers_of_the_window(sandbox):
    import json
    cls = {"id": "c1", "name": "S5", "subject": "history", "scale_id": "es-s4-6", "curricula": [],
           "students": [{"id": "s1", "name": "Johanna Klein"}, {"id": "s2", "name": "Max Weber"}]}
    a = {"title": "Test", "template": TPL, "grade_suggestion": False,
         "submissions": {"s1": {"assessment": FULL}, "s2": {"assessment": FULL, "confirmed": True}}}
    ov = json.loads(chat._tool("overview", {}, a, cls, "de", False))
    assert (ov["n"], ov["confirmed"], ov["without_grade"]) == (1, 1, 1)


def test_the_chat_overview_says_how_many_works_the_points_count(sandbox):
    import json
    cls = {"id": "c1", "name": "S5", "subject": "history", "scale_id": "es-s4-6", "curricula": [],
           "students": [{"id": "s1", "name": "Johanna Klein"}]}
    a = {"title": "Test", "template": TPL, "grade_suggestion": False, "submissions": {"s1": {"assessment": FULL}}}
    ov = json.loads(chat._tool("overview", {}, a, cls, "de", False))
    assert (ov["n"], ov["without_grade"], ov["points_n"]) == (0, 1, 1)
