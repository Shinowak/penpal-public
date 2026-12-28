"""Grades and scales: what the teacher sees as a result must be exactly right."""
from penpal import assess, grading, scales


def S(sid):
    return scales.get(sid, None)


def test_typed_grades_get_the_spelling_of_the_scale():
    assert grading.normalise_label("7", S("de-np15-he")) == "07"      # 0–15 NP: leading zero
    assert grading.normalise_label("7,5", S("es-s4-6")) == "7.5"      # comma → point
    assert grading.normalise_label("12", S("es-s4-6")) == "10.0"     # clamped to the range
    assert grading.normalise_label("B", S("es-s1-3")) == "B"
    assert grading.normalise_label(None, S("es-s1-3")) is None


def test_grade_gap_counts_steps_below_the_teacher():
    assert grading.grade_gap("B", "D", S("es-s1-3")) == 2             # checklist two letters lower
    assert grading.grade_gap("D", "B", S("es-s1-3")) == -2
    assert grading.grade_gap("B", "B", S("es-s1-3")) == 0
    assert grading.grade_gap("8", "7.0", S("es-s4-6")) == 2           # half steps on S4–S6
    assert grading.grade_gap("2,0", "3,0", S("de-dec")) == 1          # 1,0 is best: 3,0 is worse
    assert grading.grade_gap(None, "B", S("es-s1-3")) is None


def test_grade_range_knows_which_end_is_best():
    assert grading.grade_range(S("de-dec")) == (6.0, 1.0)
    assert grading.grade_range(S("es-s4-6")) == (0.0, 10.0)


def test_half_points_round_up_like_the_window():
    assert assess.half_up(2.25) == 2.5     # Python's round() would give 2.0 here
    assert assess.half_up(6.24) == 6.0
    assert assess.half_up(6.75) == 7.0


def _checks(*sts):
    return {"checks": [{"expectation": f"E{i}", "status": s, "note": ""} for i, s in enumerate(sts)], "extra": ""}


def test_checklist_points():
    part = {"max": 10}
    assert assess.rederive(part, _checks("full", "full", "partial", "missing"))["points"] == 6.5
    assert assess.rederive(part, _checks("full", "na", "missing"))["points"] == 5.0   # 'na' does not count


def test_nothing_applies_gives_no_points_not_zero():
    part = {"max": 10}
    assert assess.rederive(part, _checks("na", "na"))["points"] is None
    assert assess.rescore(part, _checks("na", "na"))["points"] is None


def test_guidance_line_contains_teacher_text_strictness_and_tone():
    g = assess.guidance({"teacher_focus": "Werte zählen", "strictness": "strict", "tone": "encouraging"})
    assert "Werte zählen" in g and "strict" in g and "encouraging" in g
    assert assess.guidance({}) == ""


def test_changing_guidance_makes_assessments_stale():
    tpl = {"teacher_focus": "a", "blocks": [{"kind": "parts", "parts": [{"id": "A1", "task": "t", "expectations": "", "max": 10}]}]}
    before = assess.basis(tpl)
    tpl["tone"] = "direct"
    assert assess.basis(tpl)["_g"] != before["_g"]


def test_class_average_fits_the_grades_given_also_set_by_hand():
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "parts": [{"id": "A1", "max": 10}]}]}
    sub = lambda pts, override=None: {"assessment": {"parts": {"A1": {"points": pts, "checks": []}}}, "final_override": override, "confirmed": True}
    students = [{"id": "s1"}, {"id": "s2"}]
    ov = grading.class_overview(tpl, {"s1": sub(6.0, "B"), "s2": sub(7.5)}, students, S("es-s1-3"))   # B (by hand) and C
    assert ov["average_label"] in ("B", "C")          # never D, which the average percentage (68 %) would give
    assert ov["best"] == "B" and ov["weakest"] == "C" and ov["passed"] == 2


def test_a_partly_assessed_test_gives_a_provisional_grade():
    """2 of 3 tasks assessed (full marks): the grade of those two must not look final."""
    tpl = {"blocks": [{"id": "content", "kind": "parts", "weight": 100, "parts": [
        {"id": "A1", "max": 10}, {"id": "A2", "max": 10}, {"id": "A3", "max": 10}]}]}
    part = {"A1": {"points": 10}, "A2": {"points": 10}}
    res = grading.compute(tpl, {"parts": part}, S("de-1-6"))
    assert res["final"]["complete"] is False and res["final"]["missing"] == ["A3"]
    assert "vorläufig" in grading.grade_text(res["final"], S("de-1-6"), "de", long=True)
    part["A3"] = {"points": 0}
    res = grading.compute(tpl, {"parts": part}, S("de-1-6"))
    assert "complete" not in res["final"] and "vorläufig" not in grading.grade_text(res["final"], S("de-1-6"), "de", long=True)


def _three_pupils():
    """s1 confirmed (4.0, below the pass mark), s2 the teacher's own grade 8.0, s3 not confirmed yet (9.0)."""
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "parts": [{"id": "A1", "max": 10}]}]}
    sub = lambda pts, **k: {"assessment": {"parts": {"A1": {"points": pts, "checks": []}}}} | k
    subs = {"s1": sub(4.0, confirmed=True), "s2": sub(7.0, final_override="8.0"), "s3": sub(9.0)}
    return tpl, subs, [{"id": "s1"}, {"id": "s2"}, {"id": "s3"}]


def test_with_the_grade_suggestion_off_the_notenspiegel_counts_only_grades_already_shown():
    tpl, subs, students = _three_pupils()
    ov = grading.class_overview(tpl, subs, students, S("es-s4-6"), suggest=False)
    assert ov["n"] == 2 and ov["confirmed"] == 2 and ov["without_grade"] == 1
    assert [l for l, c in ov["distribution"] if c["confirmed"] or c["proposed"]] == ["8.0", "4.0"]
    assert ov["average"] == 6.0 and ov["median"] == 6.0 and ov["best"] == "8.0" and ov["weakest"] == "4.0"
    assert ov["percent_avg"] == 55 and ov["below_pass"] == 1
    assert ov["part_stats"][0]["n"] == ov["points_n"] == 3   # points are shown in the window too: all three count


def test_with_the_grade_suggestion_on_proposals_are_counted_apart_as_before():
    tpl, subs, students = _three_pupils()
    ov = grading.class_overview(tpl, subs, students, S("es-s4-6"))
    assert ov["n"] == 3 and ov["confirmed"] == 2 and ov["without_grade"] == 0
    assert (dict(ov["distribution"])["9.0"]["confirmed"], dict(ov["distribution"])["9.0"]["proposed"]) == (0, 1)
    assert (dict(ov["distribution"])["8.0"]["confirmed"], dict(ov["distribution"])["8.0"]["proposed"]) == (1, 0)   # the teacher's own grade is no proposal
