"""A language grade stands for the middle of its step in the class's key (#44): on 0–15 NP (Hesse key) 05 NP
means 45–50 %, so its percentage is 47.5 % – not 33 % as a straight line from 0 to 15 gives. (On NP the final grade
is combined in grade points, so this changes the percentage shown, e.g. '48 % → 05 NP', not the grade.)"""
from penpal import grading, scales

NP = scales.get("de-np15-he", None)
TPL = {"blocks": [{"id": "b", "kind": "parts", "weight": 50, "parts": [{"id": "A1", "max": 20}]},
                  {"id": "l", "kind": "grades", "weight": 50, "parts": [{"id": "L1"}]}]}


def test_05_np_language_counts_as_the_middle_of_its_step():
    r = grading.compute(TPL, {"parts": {"A1": {"points": 9.5}}, "language_scores": {"L1": {"grade": 5}}}, NP)
    assert r["blocks"]["l"]["percent"] == 48            # 47.5 % rounded


def test_15_and_00_stay_at_the_ends():
    for g, pct in ((15, 98), (0, 10)):
        r = grading.compute(TPL, {"parts": {"A1": {"points": 10}}, "language_scores": {"L1": {"grade": g}}}, NP)
        assert r["blocks"]["l"]["percent"] == pct
