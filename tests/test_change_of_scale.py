"""After a change of the class's scale (#236) a grade beyond the new scale is not counted: a language grade counts as not
given, the teacher's own grade is to be checked again. What does not count is not printed either."""
import docx
import openpyxl
import pytest

from penpal import chat, export, grading, library, scales
from penpal.app import Api

LANG = {"blocks": [{"id": "l", "kind": "grades", "weight": 100, "name": {"en": "Language", "de": "Sprache"},
                    "parts": [{"id": "L1", "title": "Grammar"}, {"id": "L2", "title": "Style"}]}]}
ES, NP, DEC = scales.get("es-s4-6"), scales.get("de-np15-he"), scales.get("de-dec")


@pytest.mark.parametrize("scale, given, counts", [(ES, 12, None), (DEC, 0, None), (scales.get("de-1-6"), 80, None),
                                                  (ES, 10, 10), (NP, 15, 15), (DEC, 6, 6)])
def test_a_language_grade_beyond_the_scale_counts_as_not_given(scale, given, counts):
    assert grading.language_value(given, scale) == counts


def _work(sandbox, scale_id, sub, names=("Test Eins",)):
    c = library.create_class("5a", "english_l2", "S5", scale_id, list(names))
    a = library.create_assignment(c["id"], "Test", "", LANG)
    sid = c["students"][0]["id"]
    library.submission(a, sid).update({"free_text": True, "transcript": "Text", "assessment": {"parts": {}}} | sub)
    library.save_assignment(a)
    api = Api()
    api._session.until = 1e12  # names visible, as in the window
    return api, c, a["id"], sid


def test_a_language_grade_that_does_not_count_is_not_printed(sandbox, tmp_path):
    scores = {"L1": {"grade": None, "comment": ""}, "L2": {"grade": "FX", "comment": ""}}  # cleared · of another scale
    _, c, aid, sid = _work(sandbox, "es-s4-6", {"assessment": {"parts": {}, "language_scores": scores | {"L3": {"grade": 7}}}})
    a = library.get_assignment(aid)
    a["template"]["blocks"][0]["parts"].append({"id": "L3", "title": "Words"})
    a["template"]["sheet"] = [{"id": f, "on": True, "w": "full"} for f in ("result", "language")]
    d = docx.Document(str(export.feedback_doc(tmp_path / "s.docx", c, a, c["students"][0], a["submissions"][sid], ES, "de")))
    text = "\n".join(x.text for t in d.tables for r in t.rows for x in r.cells)
    assert "None" not in text and "FX" not in text
    assert "Grammar –, Style –, Words 7" in text and "Grammar: –" in text
    row = [x.value for x in openpyxl.load_workbook(export.overview_xlsx(tmp_path / "k.xlsx", c, a, ES, "de")).worksheets[0][3]]
    assert row[1:4] == [None, None, 7]
    seen = chat._pupil_work(a, c, sid, "P1", "en")
    assert "LANGUAGE L1: not given" in seen and "FX" not in seen


def test_a_typed_language_grade_lands_on_the_scale(sandbox):
    api, _, aid, sid = _work(sandbox, "es-s4-6", {})
    assert api.get_assignment(aid)["language_range"] == {"min": 0, "max": 10, "step": 0.5}
    a = api.update_assessment(aid, sid, {"language_scores": {"L1": {"grade": 12}, "L2": {"grade": None, "comment": "x"}}})
    scores = a["submissions"][sid]["assessment"]["language_scores"]
    assert (scores["L1"]["grade"], scores["L2"]["grade"]) == (10, None)


def _own(aid, sid):
    s = library.get_assignment(aid)["submissions"][sid]
    return s["final_override"], grading.teacher_confirmed(s)


@pytest.mark.parametrize("before, own, after, stays", [
    ("de-np15-he", "12", "es-s4-6", False),    # beyond the scale
    ("de-np15-he", "07", "es-s4-6", False),    # 7 of 15 is not 7 of 10
    ("de-np15-he", "07", "de-np15-lin", True),  # the same grades with another key
    ("es-s4-6", "7.0", "es-s7-pre", True),
])
def test_an_own_grade_the_new_scale_does_not_have_is_to_be_checked_again(sandbox, before, own, after, stays):
    api, c, aid, sid = _work(sandbox, before, {"final_override": own, "confirmed": True})
    got = api.update_class(c["id"], {"scale_id": after})
    assert _own(aid, sid) == (own, stays)  # the grade itself stays the teacher's
    assert got["works_to_check"] == (0 if stays else 1)
    said = [(i["key"], i["p"], i["aid"], i["warn"]) for s in api.notices()["sessions"] for i in s["items"]]
    assert said == ([] if stays else [("act_scale_check", {"n": 1}, aid, True)])
    api.update_assessment(aid, sid, {"final_override": "8"})
    assert _own(aid, sid)[1]  # entered anew: checked


@pytest.mark.parametrize("before, given, after, counts", [
    ("es-s4-6", 9, "es-s1-3", False),       # 9 of 10 would read as 9 of 15 there: a D
    ("es-s4-6", 6, "de-dec", False),        # 6 of 10 is a pass, 6,0 the worst grade
    ("de-np15-he", 8, "es-s4-6", False),
    ("de-np15-he", 8, "de-1-6", False),
    ("es-s4-6", 12, "es-s7-pre", False),    # never counted: nothing changes for the work
    ("de-1-6", "2", "es-s1-3", False),
    ("de-1-6", "2", "de-1-6-tend", True),
    ("de-np15-he", 8, "de-np15-lin", True),
    ("es-s4-6", 9, "es-s7-pre", True),
])
def test_a_language_grade_that_means_something_else_on_the_new_scale_does_not_count(sandbox, before, given, after, counts):
    api, c, aid, sid = _work(sandbox, before, {"confirmed": True, "assessment": {"parts": {}, "language_scores": {
        "L1": {"grade": given, "ai_grade": given}, "L2": {"grade": given, "ai_grade": given}}}})
    counted = api.get_assignment(aid)["results"][sid]["final"] is not None
    got = api.update_class(c["id"], {"scale_id": after})
    a = api.get_assignment(aid)
    assert (a["results"][sid]["final"] is not None) == counts
    told = counted and not counts                              # the grade of a confirmed work never changes without a word
    assert a["submissions"][sid]["confirmed"] is (not told) and got["works_to_check"] == int(told)
    assert [i["p"] for s in api.notices()["sessions"] for i in s["items"]] == ([{"n": 1}] if told else [])
    assert a["submissions"][sid]["assessment"]["language_scores"]["L1"]["grade"] == given  # kept to look at
    if told:
        api.update_class(c["id"], {"scale_id": before})        # changed by mistake: it counts again
        assert api.get_assignment(aid)["results"][sid]["final"]


def test_a_language_grade_given_anew_on_the_new_scale_counts(sandbox):
    old = {"grade": 9, "ai_grade": 8}
    api, c, aid, sid = _work(sandbox, "es-s4-6", {"assessment": {"parts": {}, "language_scores": {"L1": dict(old), "L2": dict(old)}}})
    api.update_class(c["id"], {"scale_id": "de-np15-he"})
    a = api.update_assessment(aid, sid, {"language_scores": {"L1": {"grade": 9}}})
    assert a["results"][sid]["final"]["label"] == "09" and a["results"][sid]["missing"] == ["L2"]


def test_a_new_assessment_does_not_bring_a_grade_of_the_old_scale_back():
    from penpal import edits
    sub = {"assessment": {"language_scores": {"L1": {"grade": 9, "ai_grade": 8, "comment": "meiner", "ai_comment": "", "scale": "es-s4-6"}}}}
    new = {"language_scores": {"L1": {"grade": 13, "ai_grade": 13, "comment": "neu"}}}
    edits.carry_over(sub, new, True, edits.of(sub), set())
    assert (new["language_scores"]["L1"]["grade"], new["language_scores"]["L1"]["comment"]) == (13, "meiner")
