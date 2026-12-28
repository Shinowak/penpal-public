"""One rounding for every grade (#62, ADR 0013): after a language deduction and for a work with only a language
block, the grade comes onto the steps of the scale with the band and 'passed' of the shown value; in the criterion
profile grade and band never contradict. Expected values from the official table (S4–S6: whole and half marks;
D 6.0–6.5, E 5.0–5.5, F 3.0–4.5; passed from 5) – docs/recherche/notensystem-europaeische-schulen.md."""
from penpal import grading, scales

ES = scales.get("es-s4-6", None)


def test_a_deduction_lands_on_a_half_mark_with_the_band_of_the_new_value():
    tpl = {"blocks": [{"id": "content", "kind": "parts", "weight": 100, "parts": [{"id": "A1", "max": 100}]}]}
    f = grading.compute(tpl, {"parts": {"A1": {"points": 65}}, "deduction": 0.3}, ES)["final"]
    assert (f["label"], f["letter"], f["passed"]) == ("6.0", "D", True)   # 6.5 − 0.3 = 6.2 → 6.0, not 6.2
    f = grading.compute(tpl, {"parts": {"A1": {"points": 55}}, "deduction": 1}, ES)["final"]
    assert (f["label"], f["letter"], f["passed"]) == ("4.5", "F", False)  # 5.5 − 1 = 4.5: failed


def test_a_work_with_only_a_language_block_gets_a_rounded_grade_with_band_and_passed():
    tpl = {"blocks": [{"id": "language", "kind": "grades", "weight": 100, "parts": [{"id": "L1"}, {"id": "L2"}, {"id": "L3"}]}]}
    f = grading.compute(tpl, {"language_scores": {"L1": {"grade": 6}, "L2": {"grade": 7}, "L3": {"grade": 7}}}, ES)["final"]
    assert (f["label"], f["letter"], f["passed"]) == ("6.5", "D", True)   # mean 6.67 → 6.5


def test_in_the_criterion_profile_grade_and_band_never_contradict():
    tpl = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "A1", "max": 100, "criteria": ["1"]}]}],
           "criteria": [{"id": "1"}]}
    for pts in range(0, 101):
        c = grading.compute(tpl, {"parts": {"A1": {"points": pts}}}, ES)["criteria"]["1"]
        assert c["band"] == c["grade"]["letter"], (pts, c)


def test_a_deduction_is_never_lost_by_rounding_up():
    """0.5 NP off 10 NP gave 10 again (rounded half up) – the deduction is rounded towards the weaker grade."""
    np = scales.get("de-np15-he", None)
    tpl = {"blocks": [{"id": "content", "kind": "parts", "weight": 100, "parts": [{"id": "A1", "max": 100}]}]}
    f = grading.compute(tpl, {"parts": {"A1": {"points": 70}}, "deduction": 0.5}, np)["final"]
    assert int(f["value"]) == int(f["before"]) - 1


def test_the_notenspiegel_criterion_band_follows_its_grade():
    tpl = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "A1", "max": 100, "criteria": ["1"]}]}],
           "criteria": [{"id": "1"}]}
    up = scales.for_class({"scale_id": "es-s4-6", "rounding": "half"})
    ov = grading.class_overview(tpl, {"s1": {"assessment": {"parts": {"A1": {"points": 49}}}, "confirmed": True}},
                                [{"id": "s1"}], up)
    c = ov["criteria"]["1"]
    assert c["band"] == c["grade"]["letter"]
