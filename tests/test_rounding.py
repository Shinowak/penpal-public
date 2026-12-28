"""Rounding chosen per class (#42, the teacher's wish Q47): one rule for one block, several blocks and grades typed
by hand. Officially only S7 oral marks are fixed (up to half points) – docs/recherche/notensystem-europaeische-schulen.md."""
import pytest

from penpal import grading, scales

ONE = {"blocks": [{"id": "b1", "kind": "parts", "weight": 100, "parts": [{"id": "A1", "max": 100}]}]}
TWO = {"blocks": [{"id": "b1", "kind": "parts", "weight": 50, "parts": [{"id": "A1", "max": 100}]},
                  {"id": "b2", "kind": "parts", "weight": 50, "parts": [{"id": "A2", "max": 100}]}]}


def scale(rounding, sid="es-s4-6"):
    # one decimal exists only in S7 (#63) – the decimal cases use the S7 report scale
    return scales.for_class({"scale_id": "es-s7-half" if rounding == "decimal" else sid, "rounding": rounding})


@pytest.mark.parametrize("rounding, pct, value", [
    (None, 67, 6.5), (None, 74, 7.0), (None, 72, 7.0), (None, 49, 4.5),   # default S4–S6: down to half marks (#63)
    ("half", 67, 6.5), ("half", 74, 7.5), ("half", 72.5, 7.5),
    ("half_down", 67, 6.5), ("half_down", 74, 7.0), ("half_down", 49, 4.5),
    ("decimal", 67, 6.7), ("decimal", 74, 7.4), ("decimal", 72.45, 7.2)])
def test_one_block(rounding, pct, value):
    f = grading.compute(ONE, {"parts": {"A1": {"points": pct}}}, scale(rounding))["final"]
    assert f["value"] == value


@pytest.mark.parametrize("rounding, value", [("half", 6.5), ("half_down", 6.0), ("decimal", 6.4)])
def test_several_blocks_follow_the_same_rule(rounding, value):
    """60 % and 68 % → 6.0 and 7.0 (half) / 6.0 and 6.5 (down) / 6.0 and 6.8 (decimal), then averaged and rounded
    by the same rule."""
    ass = {"parts": {"A1": {"points": 60}, "A2": {"points": 68}}}
    f = grading.compute(TWO, ass, scale(rounding))["final"]
    assert f["value"] == value


def test_a_band_follows_the_rounded_value():
    """4.9 rounds to 5.0 (E, passed) with half marks; rounded down it stays 4.5 (F)."""
    ass = {"parts": {"A1": {"points": 49}}}
    assert grading.compute(ONE, ass, scale("half"))["final"]["letter"] == "E"
    assert grading.compute(ONE, ass, scale("half_down"))["final"]["letter"] == "F"


@pytest.mark.parametrize("rounding, typed, label", [
    ("half", "7,3", "7.5"), ("half", "7,2", "7.0"), ("half_down", "7,4", "7.0"), ("decimal", "7,34", "7.3"),
    ("half", "11", "10.0")])
def test_a_grade_typed_by_hand_lands_on_the_steps(rounding, typed, label):
    assert grading.normalise_label(typed, scale(rounding)) == label


def test_other_scales_are_left_alone():
    s = scales.for_class({"scale_id": "de-np15-he", "rounding": "decimal"})
    assert s is scales.get("de-np15-he") and not scales.offers_rounding(s)
    assert scales.offers_rounding(scales.get("es-s7-pre"))


def test_round_half_up_is_not_python_round():
    """Python's round(0.25, 1) gives 0.2 (round half to even); grades go up at .x5."""
    assert scales.round_half_up(6.25, 1) == 6.3 and scales.round_half_up(6.35, 1) == 6.4


def test_s4_6_rounds_down_unless_the_class_chose_up():
    """Official conversion tables: 4.9 is still F (#63, ADR 0013). A class that saved 'half' (up) keeps it."""
    ass = {"parts": {"A1": {"points": 49}}}
    f = grading.compute(ONE, ass, scales.for_class({"scale_id": "es-s4-6"}))["final"]
    assert (f["label"], f["letter"], f["passed"]) == ("4.5", "F", False)
    assert grading.compute(ONE, ass, scale("half"))["final"]["label"] == "5.0"


def test_which_roundings_each_scale_offers():
    assert scales.roundings(scales.get("es-s4-6")) == ["half_down", "half"]           # no one decimal in S4–S6
    assert scales.roundings(scales.get("es-s7-half")) == ["half_down", "half", "decimal"]
    assert scales.roundings(scales.get("es-s7-final")) == []                           # two decimals, no choice
    assert scales.roundings(scales.get("de-np15-he")) == []


def test_s7_final_keeps_two_decimals_whatever_was_saved():
    f = grading.compute(ONE, {"parts": {"A1": {"points": 72.37}}}, scales.for_class({"scale_id": "es-s7-final", "rounding": "decimal"}))["final"]
    assert f["label"] == "7.24"
