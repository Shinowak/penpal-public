"""The shown grade of a submission is decided in one place (ADR 0015): the teacher's own grade, else the checklist
grade – with 'grade suggestion off' only once the assessment is confirmed; provisional while a task is unassessed."""
from penpal import grading, scales

TPL = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "1", "max": 10}, {"id": "2", "max": 10}]}]}
FULL = {"parts": {"1": {"points": 8}, "2": {"points": 7}}}
HALF = {"parts": {"1": {"points": 8}}}


def shown(scale_id, sub, suggest=True, lang="de"):
    scale = scales.get(scale_id, None)
    return grading.shown_grade(sub, grading.compute(TPL, sub.get("assessment"), scale), scale, suggest, lang)


def test_the_teachers_own_grade_wins_and_is_never_provisional():
    g = shown("de-np15-he", {"assessment": HALF, "final_override": "13"}, suggest=False)
    assert (g["state"], g["short"], g["long"]) == ("teacher", "13 NP", "13 NP")


def test_with_the_suggestion_off_the_grade_waits_for_the_confirmation_and_shows_the_points():
    assert shown("de-np15-he", {"assessment": FULL}, suggest=False) == {"state": "withheld", "label": None, "short": "15 / 20 BE",
                                                                        "long": "15 / 20 BE"}
    assert shown("de-np15-he", {"assessment": FULL, "confirmed": True}, suggest=False)["short"] == "11 NP (2)"


def test_withheld_points_count_every_task_and_say_when_one_is_missing():
    assert shown("de-np15-he", {"assessment": {"parts": {"1": {"points": 7.5}}}}, suggest=False)["short"] \
        == "7,5 / 20 BE (vorläufig)"


def test_a_missing_task_makes_the_grade_provisional():
    g = shown("de-np15-he", {"assessment": HALF})
    assert (g["state"], g["short"]) == ("provisional", "12 NP (2+) (vorläufig)")


def test_short_and_long_form_in_the_language_asked_for():
    g = shown("es-s4-6", {"assessment": FULL})
    assert (g["state"], g["short"], g["long"]) == ("final", "7,5", "7,5 – Gut")  # comma in German (#78)
    assert shown("es-s4-6", {"assessment": FULL}, lang="en")["long"] == "7.5 – Good"
    assert shown("es-s1-3", {"assessment": HALF}, lang="en")["long"] == "B – Very good (provisional – not all tasks assessed)"


def test_without_an_assessment_there_is_no_grade():
    assert shown("es-s1-3", {}) is None


def _work(sandbox, suggest):
    from PIL import Image
    from penpal import library
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", ["Johanna Klein"])
    sid = c["students"][0]["id"]
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"},
                       "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10, "expectations": ""},
                                 {"id": "A2", "title": "Aufgabe 2", "max": 10, "expectations": ""}]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    a["grade_suggestion"] = suggest
    img = sandbox["library"] / "p.jpg"
    Image.new("RGB", (100, 100), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    page.update(student_id=sid, text="Text", status="read")
    library.submission(a, sid).update(pages=[page["id"]], transcript="Text",
                                      assessment={"parts": {"A1": {"points": 6, "ai_points": 6}}})
    library.save_assignment(a)
    return Api(), a["id"], sid


def test_the_window_gets_the_shown_grade_in_its_language(sandbox):
    api, aid, sid = _work(sandbox, suggest=True)
    r = api.get_assignment(aid)["results"][sid]
    assert r["shown"] == {"state": "provisional", "label": "3", "short": "3 (vorläufig)",
                         "long": "3 (vorläufig – nicht alle Aufgaben bewertet)", "compact": "3 *"}
    assert r["checklist"] == {"label": "3", "text": "3 (vorläufig)"} and r["parts"]["A1"]["text"] == "3"
    assert (r["mark"], r["sheet_result"], r["missing"]) == ("3", "60 % → 3 (vorläufig – nicht alle Aufgaben bewertet)", ["A2"])
    assert r["next_grade"] is None  # A2 is open: how many points are missing is not known yet (#236)


def test_with_the_suggestion_off_the_window_gets_no_grade_until_confirmed(sandbox):
    api, aid, sid = _work(sandbox, suggest=False)
    r = api.get_assignment(aid)["results"][sid]
    assert r["shown"]["short"] == "6 / 20 BE (vorläufig)" and r["withheld"]
    # nothing that would give the grade away reaches the window: no grade, no task grade, no marked step
    assert (r["final"], r["mark"], r["next_grade"], "grade" in r["parts"]["A1"]) == (None, None, None, False)
    assert r["missing"] == ["A2"]                                        # the confirm question still names it
    assert r["checklist"] == {"label": "3", "text": "3 (vorläufig)"}     # for the first-impression card (ADR 0015)
    r = api.update_assessment(aid, sid, {"confirmed": True})["results"][sid]
    assert (r["shown"]["short"], r["parts"]["A1"]["text"], r["withheld"]) == ("3 (vorläufig)", "3", False)
    r = api.update_assessment(aid, sid, {"confirmed": False})["results"][sid]   # confirmation undone
    assert r["withheld"] and r["final"] is None


def test_the_teachers_grade_is_marked_and_shown_without_a_deduction_line(sandbox):
    api, aid, sid = _work(sandbox, suggest=False)
    r = api.update_assessment(aid, sid, {"final_override": "2"})["results"][sid]
    assert (r["shown"]["state"], r["mark"], r["sheet_result"]) == ("teacher", "2", "2")


def test_the_deduction_line_belongs_to_the_checklist_grade_only():
    scale = scales.get("de-np15-he", None)
    ass = FULL | {"deduction": 1}
    res = grading.compute(TPL, ass, scale)
    assert grading.for_window({"assessment": ass}, res, scale, True, "de")["deduction"] == {"before": "11", "points": 1}
    assert grading.for_window({"assessment": ass, "final_override": "13"}, res, scale, True, "de")["deduction"] is None
    assert grading.for_window({"assessment": ass}, res, scale, False, "de")["deduction"] is None


def test_the_window_notenspiegel_counts_a_withheld_grade_as_without_grade(sandbox):
    api, aid, sid = _work(sandbox, suggest=False)
    ov = api.overview(aid)
    assert (ov["n"], ov["without_grade"], ov["distribution"][2][1]["proposed"]) == (0, 1, 0)
    assert ov["part_stats"][0]["n"] == 1                       # the points still count every work
    api.update_assessment(aid, sid, {"confirmed": True})
    ov = api.overview(aid)
    assert (ov["n"], ov["confirmed"], ov["without_grade"]) == (1, 1, 0)


def test_narrow_lists_get_a_short_provisional_mark_instead_of_the_word():
    """#106: '8.5 · B (vorläufig)' squeezed the names – narrow lists show '8,5 · B *', the word on hover."""
    g = shown("es-s4-6", {"assessment": HALF})
    assert g["state"] == "provisional" and g["compact"].endswith(" *") and "vorläufig" not in g["compact"]
    assert shown("es-s4-6", {"assessment": FULL})["compact"] == shown("es-s4-6", {"assessment": FULL})["short"]
