"""From S4 the European Schools grade is the number, never a letter (General Rules Art. 59.1; the teacher, #111):
'7,5', on the sheet '7,5 – Gut' – the letters A–FX belong to S1–S3 only."""
from penpal import grading, scales

ONE = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "A1", "max": 20}]}]}


def _shown(scale_id, sub):
    s = scales.get(scale_id, None)
    return grading.shown_grade(sub, grading.compute(ONE, sub.get("assessment"), s), s, True, "de")


def test_s4_to_s7_write_the_number_and_its_indicator():
    for sid in ("es-s4-6", "es-s7-pre", "es-s7-half", "es-s7-final"):
        g = _shown(sid, {"assessment": {"parts": {"A1": {"points": 15}}}})
        assert "·" not in g["short"] and not any(f" {b}" in g["long"] for b in ("A", "B", "C", "D", "E", "F", "FX"))
        assert g["long"].endswith("– Gut")


def test_the_teachers_own_grade_has_its_indicator_too():
    g = _shown("es-s4-6", {"assessment": {"parts": {"A1": {"points": 15}}}, "final_override": "6.5"})
    assert (g["short"], g["long"]) == ("6,5", "6,5 – Befriedigend")


def test_s1_to_s3_keep_their_letters():
    g = _shown("es-s1-3", {"assessment": {"parts": {"A1": {"points": 15}}}})
    assert g["short"] in ("C", "C (vorläufig)")
