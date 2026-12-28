"""One order of the grades for every scale (#236): average, median, best and weakest grade, passing and the grade
distribution go by the place of a grade on its scale – with + and –, in-between grades, percent and verbal levels too."""
import pytest

from penpal import grading, scales

TPL = {"blocks": [{"id": "content", "kind": "parts", "weight": 100, "name": {"en": "Content", "de": "Inhalt"},
                   "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 100}]}]}


def overview(scale_id, points, own=(), lang="de"):
    """The key figures of a class: one confirmed work per number of points (of 100), then one per own grade."""
    subs = {f"s{i}": {"confirmed": True, "assessment": {"parts": {"A1": {"points": p}}}} for i, p in enumerate(points)}
    subs |= {f"o{i}": {"assessment": {"parts": {"A1": {"points": 50}}}, "final_override": g} for i, g in enumerate(own)}
    return grading.class_overview(TPL, subs, [{"id": s} for s in subs], scales.get(scale_id), lang=lang)


@pytest.mark.parametrize("scale_id, points, average, median", [
    ("de-1-6-tend", [96, 21, 21, 75], "3-", "4+"),    # 1+, 5-, 5-, 2: places 1, 15, 15, 5 of 16 → average 9, middle 10
    ("de-1-6-tend", [96, 5], "3-", "3-"),             # 1+ and 6: the median lies between the two, not on the weaker
    ("de-1-6-half", [80, 35, 25], "4", "5"),           # 2, 5, 5–6: places 3, 9, 10 of 11 → place 7.3
])
def test_the_average_counts_grades_with_a_tendency_and_in_between_grades(scale_id, points, average, median):
    ov = overview(scale_id, points)
    assert (ov["average_text"], ov["median_text"]) == (average, median)


@pytest.mark.parametrize("scale_id, points, best, weakest, average", [
    ("pct", [100, 55, 80, 5], "100%", "5%", "60%"),   # was sorted as text, without an average
    ("de-dec", [100, 10], "1,0", "5,5", "3,25"),      # 1,0 is the best
])
def test_best_weakest_and_average_on_number_scales(scale_id, points, best, weakest, average):
    ov = overview(scale_id, points)
    assert (ov["best_text"], ov["weakest_text"], ov["average_text"]) == (best, weakest, average)


def test_the_teachers_own_percent_grade_is_the_same_grade_as_penpals():
    pct = scales.get("pct")
    assert grading.normalise_label("80", pct) == "80%"
    ov = overview("pct", [80], own=["80", "80%"])  # '80' as an older version stored it
    assert [(d["text"], d["confirmed"]) for _, d in ov["distribution"]] == [("80%", 3)]
    assert grading.shown_grade({"final_override": "80"}, {}, pct, lang="de")["short"] == "80%"


def test_the_first_impression_is_compared_on_the_percent_scale():
    pct = scales.get("pct")
    assert grading.grade_gap("60", "90%", pct) == -6  # steps of 5 percent, the checklist is better


def test_verbal_levels_have_the_order_of_the_scale():
    ov = overview("de-levels4", [], own=["noch nicht erfüllt", "exceeded", "teilweise erfüllt"])  # one set in English
    assert [(l, d["confirmed"]) for l, d in ov["distribution"]] == [
        ("übertroffen", 1), ("voll erfüllt", 0), ("teilweise erfüllt", 1), ("noch nicht erfüllt", 1)]
    assert (ov["best"], ov["weakest"], ov["average_text"], ov["median_text"]) == (
        "übertroffen", "noch nicht erfüllt", "teilweise erfüllt", "teilweise erfüllt")
    assert (ov["passed"], ov["below_pass"]) == (2, 1)  # 'noch nicht erfüllt' is no pass


def test_a_grade_beyond_the_scale_has_its_column_but_counts_nowhere():
    ov = overview("es-s4-6", [80], own=["12"])  # the class had 0–15 NP before
    assert "12" in dict(ov["distribution"])
    assert (ov["average_text"], ov["best_text"], ov["weakest_text"], ov["passed"]) == ("8,0", "8,0", "8,0", 1)


def test_assessed_works_without_a_level_are_named_instead_of_no_assessment_yet(tmp_path):
    """On verbal levels no points become a grade: the teacher sets the level – the report says that."""
    import docx

    from penpal import classreport
    ov = overview("de-levels4", [40, 90])
    assert ov["no_grade_text"] == "2 Abgaben ohne Note: auf einer Skala mit Kompetenzstufen legt die Lehrkraft die Stufe fest."
    cls = {"name": "10a", "subject": "history", "year": "10", "students": [{"id": "s1", "name": "Test Eins"}]}
    a = {"title": "T", "template": TPL, "pages": [], "submissions": {"s1": {"confirmed": True, "assessment": {"parts": {"A1": {"points": 60}}}}}}
    d = docx.Document(str(classreport.overview_doc(tmp_path / "k.docx", cls, a, scales.get("de-levels4"), "de")))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "Noch keine Bewertung" not in text and "1 Abgabe ohne Note" in text
    cls["students"].append({"id": "s2", "name": "Test Zwei"})  # one with a level: the other is still named
    a["submissions"]["s2"] = a["submissions"]["s1"] | {"final_override": "voll erfüllt"}
    d = docx.Document(str(classreport.overview_doc(tmp_path / "k2.docx", cls, a, scales.get("de-levels4"), "de")))
    assert "1 Abgabe ohne Note" in "\n".join(p.text for p in d.paragraphs)
