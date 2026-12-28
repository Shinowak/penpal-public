"""'x more points for the next grade' and the grading key on the sheet (#236): exact points, a promise only where more
points really give the next grade, and a key without gaps in the spelling of the language."""
import docx
import pytest

from penpal import export, grading, scales


def _tpl(*maxima, **more):
    return {"blocks": [{"id": "content", "kind": "parts", "weight": 100, "name": {"en": "Content", "de": "Inhalt"},
                        "parts": [{"id": f"A{i}", "title": "", "max": m} for i, m in enumerate(maxima, 1)]}], **more}


def _next(points, *maxima, scale="de-np15-he", **ass):
    sub = {"confirmed": True, "assessment": {"parts": {f"A{i}": {"points": p} for i, p in enumerate(points, 1)}} | ass}
    r = grading.shown_result({"template": _tpl(*maxima)}, sub, scales.get(scale), "de")
    return r["next_grade"] and (r["next_grade"]["text"], r["next_grade"]["points_text"])


@pytest.mark.parametrize("points, maximum, want", [
    (44.5, 47, ("15", "0,5")),   # 94.68 % is 14 NP, shown as 95 %: 15 NP from 44.65 points
    (41, 75, ("07", "0,5")),     # 54.67 % is 06 NP: 07 from 41.25
    (10, 20, ("07", "1")),       # exactly 06 NP: 07 from 11 points, no half point more
])
def test_the_next_grade_goes_by_the_exact_points(points, maximum, want):
    assert _next([points], maximum) == want


def test_no_next_grade_with_a_language_deduction_or_an_open_task():
    assert _next([72], 100) and _next([72], 100, deduction=2) is None   # 3 more points would not give 11 NP
    assert _next([10], 20, 20) is None                                  # A2 is not assessed yet


def _key(tmp_path, scale, lang="de"):
    tpl = _tpl(100, sheet=[{"id": "key", "on": True, "w": "full"}])
    cls = {"name": "10a", "subject": "history", "year": "10", "students": [{"id": "s1", "name": "Test Person"}]}
    sub = {"confirmed": True, "assessment": {"parts": {"A1": {"points": 96}}}}
    f = export.feedback_doc(tmp_path / "s.docx", cls, {"title": "T", "template": tpl, "submissions": {"s1": sub}}, cls["students"][0],
                            sub, scales.get(scale), lang)
    t = next(t for t in docx.Document(str(f)).tables if t.cell(0, 0).text == scales.labels(scales.get(scale))[0])
    return {c.text: v.text for c, v in zip(t.rows[0].cells, t.rows[1].cells)}


def test_the_key_with_decimals_has_no_gaps_and_the_comma_of_the_language(tmp_path):
    k = _key(tmp_path, "de-np15-lin")
    assert (k["15"], k["14"], k["13"], k["00"]) == ("96,7–100", "90–96,6", "83,4–89,9", "0–3,3")
    assert _key(tmp_path, "de-np15-lin", "en")["14"] == "90–96.6"


def test_a_key_of_whole_percentages_stays_as_it_is(tmp_path):
    k = _key(tmp_path, "de-np15-he")
    assert (k["15"], k["14"], k["00"]) == ("95–100", "90–94", "0–19")
