"""Grades as the official tables have them (#23, #40). Expected values come from the documents, not from PenPal:
European Schools – Guidelines 2017-05-D-29 ch. 2 / General Rules 2014-03-D-14 Art. 59 (A 9–10, B 8, C 7, D 6, E 5,
F 3–4.9, FX 0–2.9, pass from 5; German names in 2017-05-D-29-de-9); upper secondary points – KMK key (05 NP = 4 is the
lowest pass, 04 NP = 4–). Source notes: docs/recherche/notensystem-europaeische-schulen.md."""
import pytest

from penpal import assess, grading, scales

ONE_PART = {"blocks": [{"id": "b1", "kind": "parts", "weight": 100, "parts": [{"id": "A1", "max": 10}]}]}


def final(tpl, ass, scale_id):
    return grading.compute(tpl, ass, scales.get(scale_id))["final"]


@pytest.mark.parametrize("points, letter, passed", [
    (10, "A", True), (9, "A", True), (8, "B", True), (7, "C", True), (6, "D", True), (5, "E", True),
    (4.5, "F", False), (3, "F", False), (2.5, "FX", False), (0, "FX", False)])
def test_european_schools_bands(points, letter, passed):
    f = final(ONE_PART, {"parts": {"A1": {"points": points}}}, "es-s4-6")
    assert (f["letter"], f["passed"]) == (letter, passed)


def test_a_language_deduction_below_the_pass_mark_fails_on_the_european_scale():
    """5/10 is an E (pass); minus 1 for language is 4.0 – band F, not passed (it used to keep 'E, passed')."""
    f = final(ONE_PART, {"parts": {"A1": {"points": 5}}, "deduction": 1}, "es-s4-6")
    assert f["value"] == 4.0 and f["before"] == "5.0"
    assert (f["letter"], f["passed"], f["band_de"]) == ("F", False, "Nicht bestanden (Schwach)")


def test_a_language_deduction_below_05_points_fails_in_upper_secondary():
    """45 % = 05 NP (pass, Hesse key); minus 1 = 04 NP = 4– – not passed in upper secondary."""
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "weight": 100, "parts": [{"id": "A1", "max": 100}]}]}
    f = final(tpl, {"parts": {"A1": {"points": 45}}, "deduction": 1}, "de-np15-he")
    assert (f["label"], f["aside"], f["passed"]) == ("04", "4-", False)


def test_the_official_german_names_of_the_european_bands():
    assert scales.ES_BAND_DE["F"] == "Nicht bestanden (Schwach)"
    assert scales.ES_BAND_DE["FX"] == "Nicht bestanden (Sehr schwach)"
    assert scales.ES_BAND_DE["E"] == "Ausreichend"


def test_a_final_from_several_blocks_gets_its_band_on_the_european_scale():
    """Content 7/10 (40 %) and language 8 (60 %): 0.4·7 + 0.6·8 = 7.6 → half marks 7.5 → C, passed."""
    tpl = {"blocks": [{"id": "c", "kind": "parts", "weight": 40, "parts": [{"id": "A1", "max": 10}]},
                      {"id": "l", "kind": "grades", "weight": 60, "parts": [{"id": "L1"}]}]}
    f = final(tpl, {"parts": {"A1": {"points": 7}}, "language_scores": {"L1": {"grade": 8}}}, "es-s4-6")
    assert (f["value"], f["letter"], f["passed"]) == (7.5, "C", True)


def test_all_weights_zero_give_no_grade_instead_of_the_worst():
    tpl = {"blocks": [{"id": "c", "kind": "parts", "weight": 0, "parts": [{"id": "A1", "max": 10}]},
                      {"id": "l", "kind": "grades", "weight": 0, "parts": [{"id": "L1"}]}]}
    out = grading.compute(tpl, {"parts": {"A1": {"points": 10}}, "language_scores": {"L1": {"grade": 15}}},
                          scales.get("de-np15-he"))
    assert out["final"] is None and out["no_weights"] is True


def test_s7_report_scale_with_half_marks():
    """S7 mid-semester reports: whole and half marks (Guidelines 2017-05-D-29 ch. 2), bands as everywhere."""
    s = scales.get("es-s7-half")
    assert s["id"] == "es-s7-half" and s["step"] == 0.5
    f = final(ONE_PART, {"parts": {"A1": {"points": 6.5}}}, "es-s7-half")
    assert (f["value"], f["letter"]) == (6.5, "D")


def test_new_maximum_keeps_the_points_of_a_part_marked_without_a_checklist():
    """Marked freely (no expectations): a new maximum caps the points, it never wipes them."""
    assert assess.rescore({"max": 20}, {"points": 12, "ai_points": 12})["points"] == 12
    assert assess.rescore({"max": 8}, {"points": 12, "ai_points": 12})["points"] == 8
    with_checks = {"points": 5, "checks": [{"status": "full"}, {"status": "partial"}]}
    assert assess.rescore({"max": 20}, with_checks)["points"] == 15          # 1.5 of 2 expectations · 20


# every boundary of a key: exactly on it the grade counts, one point below it is the next worse one. The European Schools
# have official bands but no official percentages: bands × 10 is PenPal's own start value, held here against slips
HESSE = {95: "15", 90: "14", 85: "13", 80: "12", 75: "11", 70: "10", 65: "09", 60: "08", 55: "07", 50: "06", 45: "05",
         40: "04", 33: "03", 27: "02", 20: "01", 0: "00"}                       # OAVO Hesse, annex 9a (whole percent, 95 … 20)
IHK = {92: "1", 81: "2", 67: "3", 50: "4", 30: "5", 0: "6"}                      # chamber of commerce, 100-point key
ES_LETTERS = {90: "A", 80: "B", 70: "C", 60: "D", 50: "E", 30: "F", 0: "FX"}     # not official as percentages


@pytest.mark.parametrize("scale_id, key", [("de-np15-he", HESSE), ("de-ihk100", IHK), ("es-s1-3", ES_LETTERS)])
def test_every_number_of_points_out_of_100_gives_the_grade_of_the_key(scale_id, key):
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "weight": 100, "parts": [{"id": "A1", "max": 100}]}]}
    for points in range(101):
        want = key[max(m for m in key if m <= points)]
        got = final(tpl, {"parts": {"A1": {"points": points}}}, scale_id)["label"]
        assert got == want, f"{points} of 100"


@pytest.mark.parametrize("scale_id, label, passed", [
    ("de-np15-he", "10", True), ("de-1-6-tend", "2-", True),     # 34 of 47 = 72.3 %: 10 NP from 70 %, 11 NP from 75 %
    ("de-1-6", "3", True), ("pct", "72%", None), ("es-s1-3", "C", True), ("es-s4-6", "7.0", True), ("es-s7-pre", "7.2", True),
    ("es-s7-final", "7.23", True)])
def test_34_of_47_points_on_every_scale(scale_id, label, passed):
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "weight": 100, "parts": [{"id": "A1", "max": 20}, {"id": "A2", "max": 27}]}]}
    f = final(tpl, {"parts": {"A1": {"points": 15}, "A2": {"points": 19}}}, scale_id)
    assert f["label"] == label
    if passed is not None:
        assert f["passed"] is passed
