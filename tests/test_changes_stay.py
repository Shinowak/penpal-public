"""What the teacher changed in an assessment is decided in one place (#190) and stays when it is assessed again – unless
the teacher asks for everything new. Tested through the real assessing job; only the AI's answers are given."""
import copy

import pytest
from PIL import Image

from penpal import assess, chat, library, photos, pipeline


def _ai(pid, tag):
    if pid == "A1":
        checks = [{"expectation": e, "status": s, "ai_status": s, "quote": "", "note": ""} for e, s in
                  (("Kern", "full"), ("Membran", "full"), ("Wand", "missing"))]
        return {"mode": "checklist", "checks": checks, "extra": "", "points": 4, "ai_points": 4, "comment": tag,
                "ai_comment": tag, "positives": ["Kern", "Membran"], "negatives": ["Wand"]}
    return {"points": 5, "ai_points": 5, "comment": tag, "ai_comment": tag, "positives": ["gut"], "negatives": ["knapp"]}


@pytest.fixture
def w(sandbox, tmp_path, monkeypatch):
    from penpal.app import Api
    asked = []
    monkeypatch.setattr(library, "snapshot", lambda *a, **k: None)
    monkeypatch.setattr(photos, "for_ai", lambda *a, **k: "x")
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    monkeypatch.setattr(assess, "assess_part", lambda m, part, *a, **k: (asked.append(part["id"]), _ai(part["id"], "KI"))[1])
    monkeypatch.setattr(assess, "language_errors", lambda *a, **k: [
        {"quote": q, "correction": q + "!", "mark": "R", "note": ""} for q in ("eins", "zwei")])
    monkeypatch.setattr(assess, "overall_feedback", lambda *a, **k: {
        "overall": "KI-Text", "strengths": ["s"], "development": ["d"], "language": {}, "ai": {"overall": "KI-Text"}})
    monkeypatch.setattr(assess, "assess_language_scored", lambda *a, **k: {"L1": {"ai_grade": 3, "grade": 3, "comment": "ok"}})
    c = library.create_class("7a", "english_l2", "7", "de-1-6", ["Pupil One"])
    sid = c["students"][0]["id"]
    tpl = {"teacher_focus": "streng", "language": {"mark_errors": True, "influence": "deduction", "max_deduction": 2}, "blocks": [
        {"id": "b", "kind": "parts", "weight": 50, "name": {"en": "C", "de": "I"}, "parts": [
            {"id": "A1", "title": "Zelle", "max": 6, "task": "t", "expectations": "• Kern\n• Membran\n• Wand"},
            {"id": "A2", "title": "Blatt", "max": 10, "task": "t", "expectations": ""}]},
        {"id": "l", "kind": "grades", "weight": 50, "name": {"en": "L", "de": "S"}, "parts": [{"id": "L1", "title": "Wortschatz"}]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    img = tmp_path / "p.jpg"
    Image.new("RGB", (60, 60), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    page.update(student_id=sid, typed=True, text="eins zwei drei", status="read")
    library.submission(a, sid).update(pages=[page["id"]], transcript="eins zwei drei")
    library.save_assignment(a)
    api = Api()
    api._session.until = 1e12
    monkeypatch.setattr(api._runner, "submit", lambda kind, key, fn, *a, **k: (k.pop("background", None), fn(lambda **kw: None, *a, **k), "job")[-1])
    monkeypatch.setattr(api, "busy_assessing", lambda *a: False)
    world = type("W", (), {"api": api, "aid": a["id"], "sid": sid, "asked": asked, "cls": c})()
    world.sub = lambda: copy.deepcopy(library.get_assignment(world.aid)["submissions"][sid])
    world.edit = lambda patch: api.update_assessment(world.aid, sid, patch)
    world.edited = lambda: api.get_assignment(world.aid)["edited"].get(sid)
    api.assess(world.aid, [sid])
    asked.clear()
    return world


def _ticks(w):  # ✓ ✓ ✗ → ✗ ✓ ✓: the same sum
    w.api.set_check_status(w.aid, w.sid, "A1", 0, "missing")
    w.api.set_check_status(w.aid, w.sid, "A1", 2, "full")


def _a(s):
    return s["assessment"]


CHANGES = {
    "points": (lambda w: w.edit({"parts": {"A2": {"points": 7}}}), lambda s: _a(s)["parts"]["A2"]["points"] == 7, {"parts": {"A2": ["points"]}}),
    "comment": (lambda w: w.edit({"parts": {"A2": {"comment": "meiner"}}}), lambda s: _a(s)["parts"]["A2"]["comment"] == "meiner", {"parts": {"A2": ["comment"]}}),
    "ticks": (_ticks, lambda s: [c["status"] for c in _a(s)["parts"]["A1"]["checks"]] == ["missing", "full", "full"], {"parts": {"A1": ["ticks"]}}),
    "lists": (lambda w: w.edit({"parts": {"A2": {"positives": ["mein Lob"]}}}), lambda s: _a(s)["parts"]["A2"]["positives"] == ["mein Lob"], {"parts": {"A2": ["lists"]}}),
    "language": (lambda w: w.edit({"language_scores": {"L1": {"grade": 1}}}), lambda s: _a(s)["language_scores"]["L1"]["grade"] == 1, {"language": ["L1"]}),
    "deduction": (lambda w: w.edit({"deduction": 0.5}), lambda s: _a(s)["deduction"] == 0.5, {"deduction": True}),
    "feedback": (lambda w: w.edit({"feedback": {"overall": "mein Text"}}), lambda s: _a(s)["feedback"]["overall"] == "mein Text", {"feedback": ["overall"]}),
    "strengths": (lambda w: w.edit({"feedback": {"strengths": ["fleißig"]}}), lambda s: _a(s)["feedback"]["strengths"] == ["fleißig"], {"feedback": ["strengths"]}),
    "errors": (lambda w: w.api.remove_error(w.aid, w.sid, 0), lambda s: [e["quote"] for e in s["errors"]] == ["zwei"], {"errors": 1}),
}
each = pytest.mark.parametrize("kind", CHANGES)


def test_an_untouched_assessment_counts_as_unchanged(w):
    assert w.edited() is None


@each
def test_a_change_is_recognised_and_stays_when_assessed_again(w, kind):
    change, there, what = CHANGES[kind]
    change(w)
    assert there(w.sub()) and w.edited() == what
    w.api.assess(w.aid, [w.sid])
    assert there(w.sub()) and w.edited() == what      # still known as the teacher's
    w.api.reassess_all(w.aid)
    assert there(w.sub())


@each
def test_everything_new_replaces_it(w, kind):
    change, there, _ = CHANGES[kind]
    change(w)
    w.api.assess(w.aid, [w.sid], False)
    assert not there(w.sub()) and w.edited() is None


def test_a_kept_task_is_not_asked_again_and_the_count_of_errors_fits(w):
    w.edit({"parts": {"A2": {"points": 7}}})
    w.api.remove_error(w.aid, w.sid, 0)
    w.api.assess(w.aid, [w.sid])
    assert w.asked == ["A1"] and _a(w.sub())["error_stats"]["total"] == 1


def test_the_own_feedback_text_stays_when_criteria_change_and_the_teacher_is_asked_to_check(w):
    w.edit({"feedback": {"overall": "mein Text"}})
    with library.editing(w.aid) as a:
        library.parts(a["template"])[0]["expectations"] += "\n• Plasma"
    w.api._runner.refresh_assessments(lambda **k: None, w.aid)
    s = w.sub()
    assert w.asked == ["A1"] and _a(s)["feedback"]["overall"] == "mein Text" and _a(s)["feedback"]["check"]
    assert any(e["key"] == "act_feedback_kept" and e["p"] == {"n": 1} for e in library.get_assignment(w.aid)["ai_log"])
    w.edit({"confirmed": True})
    assert "check" not in _a(w.sub())["feedback"]


def test_a_new_maximum_is_applied_unless_the_teacher_typed_the_points(w):
    _ticks(w)
    w.edit({"parts": {"A2": {"points": 7}}})
    with library.editing(w.aid) as a:
        for p in library.parts(a["template"]):
            p["max"] = {"A1": 12, "A2": 6}[p["id"]]
    w.api._runner.refresh_assessments(lambda **k: None, w.aid)
    parts = _a(w.sub())["parts"]
    assert parts["A1"]["points"] == 8 and [c["status"] for c in parts["A1"]["checks"]] == ["missing", "full", "full"]
    assert parts["A2"]["points"] == 6  # the teacher's own, only capped


def test_the_assistant_learns_what_was_changed(w):
    w.edit({"parts": {"A2": {"points": 7, "comment": "meiner"}}, "feedback": {"overall": "mein Text"}})
    a = library.get_assignment(w.aid)
    text = chat._pupil_work(a, w.cls, w.sid, "P1", "de")
    assert "A2: 7 of 10 BE (changed by the teacher: points, comment)" in text
    assert "OVERALL FEEDBACK (changed by the teacher): mein Text" in text and "A1: 4 of 6 BE;" in text


def _chat_reassess(w):
    with library.editing(w.aid) as a:
        a.setdefault("chat", []).append({"role": "assistant", "content": "", "changes": [
            {"id": "c1", "sid": w.sid, "kind": "assess", "status": "open", "reason": "r", "confirmed": False}]})
    assert w.api.chat_apply(w.aid, "c1")["ok"]


def test_chat_undo_brings_the_whole_state_back(w):
    w.edit({"parts": {"A2": {"points": 7}}, "final_override": "2"})
    w.api.remove_error(w.aid, w.sid, 0)
    before = w.sub()
    _chat_reassess(w)
    assert _a(w.sub())["created"] != _a(before)["created"]
    assert w.api.chat_undo(w.aid, "c1")["ok"]
    after = w.sub()
    for k in ("assessment", "errors", "removed_errors", "final_override", "confirmed"):
        assert (after.get(k) or None) == (before.get(k) or None), k


@pytest.mark.parametrize("later", [
    lambda w: w.edit({"parts": {"A2": {"points": 9}}}), lambda w: w.edit({"confirmed": True}),
    lambda w: w.edit({"final_override": "2"}), lambda w: w.api.remove_error(w.aid, w.sid, 0),
    lambda w: w.api.assess(w.aid, [w.sid])], ids=["points", "confirmed", "grade", "error", "assessed again"])
def test_chat_undo_refuses_after_a_later_change(w, later):
    _chat_reassess(w)
    later(w)
    now = w.sub()
    r = w.api.chat_undo(w.aid, "c1")
    assert (r["ok"], r["key"]) == (False, "ch_stale_undo_work") and w.sub() == now


def _new_criteria(w):
    with library.editing(w.aid) as a:
        library.parts(a["template"])[0]["expectations"] += "\n• Plasma"
    w.api._runner.refresh_assessments(lambda **k: None, w.aid)


def test_an_error_the_teacher_left_in_stays_although_the_same_word_was_removed_once(w, monkeypatch):
    twice = [{"quote": "eins", "correction": c, "mark": "R", "note": ""} for c in ("eins!", "Eins")]
    monkeypatch.setattr(assess, "language_errors", lambda *a, **k: copy.deepcopy(twice))
    w.api.assess(w.aid, [w.sid])
    w.api.remove_error(w.aid, w.sid, 0)
    _new_criteria(w)
    assert [e["correction"] for e in w.sub()["errors"]] == ["Eins"]
    w.api.assess(w.aid, [w.sid])
    assert [e["correction"] for e in w.sub()["errors"]] == ["Eins"]


def test_an_own_language_comment_does_not_pin_the_ais_old_grade(w, monkeypatch):
    w.edit({"language_scores": {"L1": {"comment": "meiner"}}})
    monkeypatch.setattr(assess, "assess_language_scored", lambda *a, **k: {"L1": {"ai_grade": 2, "grade": 2, "comment": "ok"}})
    w.api.assess(w.aid, [w.sid])
    s = _a(w.sub())["language_scores"]["L1"]
    assert (s["grade"], s["comment"]) == (2, "meiner")


def test_older_assessments_cannot_tell_every_change_and_the_teacher_is_told(w):
    with library.editing(w.aid) as a:  # as saved before #190: only the overall text of the AI was kept
        fb = a["submissions"][w.sid]["assessment"]["feedback"]
        fb["ai"] = {"overall": fb["overall"]}
    _new_criteria(w)
    log = {e["key"]: e["p"] for e in library.get_assignment(w.aid)["ai_log"]}
    assert log["act_older_texts"] == {"n": 1}
    _new_criteria(w)
    assert sum(e["key"] == "act_older_texts" for e in library.get_assignment(w.aid)["ai_log"]) == 1


def test_chat_undo_of_points_refuses_once_the_work_is_confirmed(w):
    with library.editing(w.aid) as a:
        a["chat"] = [{"role": "assistant", "content": "", "changes": [{"id": "c1", "sid": w.sid, "kind": "points", "task": "A2",
                      "before": 5, "after": 8, "status": "open", "reason": "r", "confirmed": False}]}]
    assert w.api.chat_apply(w.aid, "c1")["ok"]
    w.edit({"confirmed": True})
    r = w.api.chat_undo(w.aid, "c1")
    assert (r["ok"], r["key"]) == (False, "ch_stale_undo_work") and _a(w.sub())["parts"]["A2"]["points"] == 8


def test_the_assistant_hears_of_deduction_and_the_other_feedback_texts(w):
    w.edit({"deduction": 0.5, "feedback": {"strengths": ["fleißig"]}})
    text = chat._pupil_work(library.get_assignment(w.aid), w.cls, w.sid, "P1", "de")
    assert "ALSO CHANGED BY THE TEACHER: deduction for language, strengths" in text


def test_a_kept_task_that_was_deleted_from_the_work_is_gone_after_assessing_again(w):
    w.edit({"parts": {"A2": {"points": 7}}})
    with library.editing(w.aid) as a:
        b = a["template"]["blocks"][0]
        b["parts"] = [p for p in b["parts"] if p["id"] != "A2"]
    w.api.assess(w.aid, [w.sid])
    assert set(_a(w.sub())["parts"]) == {"A1"}


# ------------------------------------------------------------------ changed after asking, while the job still waits (#202)

def _waits(w, monkeypatch, ask, change):
    """ask() is queued, the teacher changes something while it waits (or is paused), then it runs. Returns the notices."""
    import threading

    from penpal import ollama
    said, r = [], w.api._runner
    monkeypatch.setattr(ollama, "notice", lambda key, **p: said.append((key, p.get("tasks"))))
    waiting, run = [], r.submit
    r.submit = lambda kind, key, fn, *a, **k: (waiting.append(r._task("t", kind, key, fn, a)), "job")[1]
    ask()
    r.submit = run
    change()
    w.asked.clear()
    [t] = waiting
    r._running[threading.get_ident()] = t
    try:
        t["fn"](lambda **k: None, *t["args"])
    finally:
        r._running.clear()
    return [x for x in said if x[0].endswith("_meanwhile")]


def _points(w, **tasks):
    w.edit({"parts": {k: {"points": v} for k, v in tasks.items()}})


def _now(w):
    return {k: r["points"] for k, r in _a(w.sub())["parts"].items()}


def test_a_task_changed_after_asking_for_a_fresh_proposal_keeps_the_new_change(w, monkeypatch):
    _points(w, A2=7)
    said = _waits(w, monkeypatch, lambda: w.api.reassess_parts(w.aid, w.sid, ["A1", "A2"]), lambda: _points(w, A2=9))
    assert _now(w)["A2"] == 9 and w.asked == ["A1"] and said == [("nt_changed_meanwhile", "A2")]


def test_without_a_later_change_the_old_one_is_replaced_as_asked(w, monkeypatch):
    _points(w, A2=7)
    assert not _waits(w, monkeypatch, lambda: w.api.reassess_parts(w.aid, w.sid, ["A2"]), lambda: None) and _now(w)["A2"] == 5
    _points(w, A2=7)
    assert not _waits(w, monkeypatch, lambda: w.api.assess(w.aid, [w.sid], False), lambda: None) and _now(w)["A2"] == 5


def test_nothing_is_asked_when_every_named_task_was_changed_meanwhile(w, monkeypatch):
    said = _waits(w, monkeypatch, lambda: w.api.reassess_parts(w.aid, w.sid, ["A2"]), lambda: _points(w, A2=9))
    assert w.asked == [] and _now(w)["A2"] == 9 and said == [("nt_changed_meanwhile", "A2")]


def test_everything_new_keeps_only_what_was_changed_after_asking(w, monkeypatch):
    _points(w, A1=1)
    said = _waits(w, monkeypatch, lambda: w.api.assess(w.aid, [w.sid], False), lambda: _points(w, A2=9))
    assert _now(w) == {"A1": 4, "A2": 9} and said == [("nt_changed_meanwhile", "A2")]


def test_a_change_back_to_the_ais_value_is_a_change_too(w, monkeypatch):
    _points(w, A2=7)
    _waits(w, monkeypatch, lambda: w.api.assess(w.aid, [w.sid], False), lambda: _points(w, A2=5))
    assert w.asked == ["A1"]


def test_texts_grades_and_errors_changed_after_asking_stay_with_everything_new(w, monkeypatch):
    def change():
        w.edit({"feedback": {"overall": "neu getippt"}, "language_scores": {"L1": {"grade": 1}}, "deduction": 0.5})
        w.api.remove_error(w.aid, w.sid, 0)
    said = _waits(w, monkeypatch, lambda: w.api.assess(w.aid, [w.sid], False), change)
    s = w.sub()
    assert (_a(s)["feedback"]["overall"], _a(s)["language_scores"]["L1"]["grade"], _a(s)["deduction"]) == ("neu getippt", 1, 0.5)
    assert [e["quote"] for e in s["errors"]] == ["zwei"] and said == [("nt_texts_changed_meanwhile", None)]


@pytest.mark.parametrize("ask", [lambda w: w.api.assess(w.aid, [w.sid], False), lambda w: w.api.assess(w.aid, [w.sid]),
                                 lambda w: w.api.reassess_parts(w.aid, w.sid, ["A2"])], ids=["everything new", "changes kept", "one task"])
def test_a_work_confirmed_after_asking_is_left_alone(w, monkeypatch, ask):
    said = _waits(w, monkeypatch, lambda: ask(w), lambda: w.edit({"confirmed": True}))
    assert w.sub()["confirmed"] and w.asked == [] and [k for k, _ in said] == ["nt_confirmed_meanwhile"]


def test_what_penpal_changed_meanwhile_is_not_taken_for_the_teachers(w, monkeypatch):
    def another_job():
        with library.editing(w.aid) as a:
            ass = a["submissions"][w.sid]["assessment"]
            ass["parts"]["A2"]["points"] = ass["parts"]["A2"]["ai_points"] = 8
            ass["deviation"] = {"summary": "x"}
    assert not _waits(w, monkeypatch, lambda: w.api.reassess_parts(w.aid, w.sid, ["A2"]), another_job) and _now(w)["A2"] == 5


def test_named_tasks_asked_for_in_the_chat_keep_a_later_change_too(w, monkeypatch):
    with library.editing(w.aid) as a:
        a["chat"] = [{"role": "assistant", "content": "", "changes": [
            {"id": "c1", "sid": w.sid, "kind": "assess", "tasks": ["A2"], "status": "open", "reason": "r", "confirmed": False}]}]
    _waits(w, monkeypatch, lambda: w.api.chat_apply(w.aid, "c1"), lambda: _points(w, A2=9))
    assert _now(w)["A2"] == 9


def test_the_moment_of_the_click_survives_a_pause_and_the_same_request_twice_is_still_one(w, monkeypatch):
    r = w.api._runner
    t = r._task("t", "assess", "assess", r.assess_students, (w.aid, [w.sid], None, False), asked=1000.0)
    r.paused, put = [r._record(t)], []
    monkeypatch.setattr(r.q, "put", put.append)
    r.resume()
    assert put[0]["asked"] == 1000.0 and put[0]["args"] == t["args"]


def test_a_changed_language_comment_leaves_the_others_as_they_are(w):
    w.edit({"feedback": {"language": {"c1": "Satzbau", "c2": "Wortwahl"}}})
    w.edit({"feedback": {"language": {"c2": "neu"}}})  # the window sends only the field typed in (#246)
    assert w.sub()["assessment"]["feedback"]["language"] == {"c1": "Satzbau", "c2": "neu"}


def test_saving_lines_answers_with_the_new_text(w):
    page = library.get_assignment(w.aid)["pages"][0]["id"]
    a = w.api.save_lines(w.aid, page, [{"text": "eins", "box": None}, {"text": "vier", "box": None}])
    assert a["submissions"][w.sid]["transcript"] == "eins\nvier"  # the window shows it without asking again (#246)


def _pair(w, exp="Wand", mine="missing", other="full"):
    """'Check consistency' found this pupil and another one judged differently."""
    with library.editing(w.aid) as a:
        a["consistency"] = {"flags": [{"part": "A1", "expectation": exp, "a": {"sid": w.sid, "status": mine, "quote": ""},
                                       "b": {"sid": "x", "status": other, "quote": ""}}]}
        r = _ai("A1", "KI")
        next(c for c in r["checks"] if c["expectation"] == exp)["status"] = other
        a["pages"].append(a["pages"][0] | {"id": "px", "student_id": "x"})
        a["submissions"]["x"] = {"pages": ["px"], "transcript": "eins zwei drei", "assessment": {"parts": {"A1": r}}}


def _statuses(w, sid=None):
    return [c["status"] for c in library.get_assignment(w.aid)["submissions"][sid or w.sid]["assessment"]["parts"]["A1"]["checks"]]


def test_a_tick_set_after_asking_for_everything_new_stays(w, monkeypatch):
    said = _waits(w, monkeypatch, lambda: w.api.assess(w.aid, [w.sid], False), lambda: w.api.set_check_status(w.aid, w.sid, "A1", 2, "full"))
    assert _statuses(w) == ["full", "full", "full"] and w.asked == ["A2"] and said == [("nt_changed_meanwhile", "A1")]


def test_a_consistency_decision_after_asking_for_everything_new_stays(w, monkeypatch):
    _pair(w)
    said = _waits(w, monkeypatch, lambda: w.api.assess(w.aid, [w.sid], False), lambda: w.api.resolve_consistency(w.aid, 0, "b"))
    assert _statuses(w) == ["full", "full", "full"] and said == [("nt_changed_meanwhile", "A1")]


def test_both_as_a_pupil_means_as_judged_now_not_when_the_check_ran(w):
    _pair(w, "Kern", "full", "missing")
    w.api.set_check_status(w.aid, w.sid, "A1", 0, "partial")
    f = w.api.get_assignment(w.aid)["consistency"]["flags"][0]
    assert (f["a"]["status"], f["b"]["status"]) == ("partial", "missing")   # the case shows what the decision will do
    w.api.resolve_consistency(w.aid, 0, "a")
    assert _statuses(w)[0] == "partial" and _statuses(w, "x")[0] == "partial"


# ------------------------------------------------------------------ worked out anew only where nothing of the teacher's is lost (#237)

def _new_max(w, **mx):
    with library.editing(w.aid) as a:
        for p in library.parts(a["template"]):
            p["max"] = mx.get(p["id"], p["max"])
    w.api._runner.refresh_assessments(lambda **k: None, w.aid)
    return _a(w.sub())["parts"]


def test_a_new_maximum_counts_for_ticks_the_teacher_changed(w):
    w.api.set_check_status(w.aid, w.sid, "A1", 2, "full")   # all three fulfilled: 6 of 6
    r = _new_max(w, A1=12)["A1"]
    assert (r["points"], r["ai_points"]) == (12, 8)         # the AI's own two of three are 8 of 12
    assert w.edited()["parts"] == {"A1": ["points", "ticks"]}


def test_points_typed_beside_changed_ticks_stay_with_a_new_maximum(w):
    w.api.set_check_status(w.aid, w.sid, "A1", 2, "full")
    w.edit({"parts": {"A1": {"points": 5}}})
    assert _new_max(w, A1=12)["A1"]["points"] == 5
    assert _new_max(w, A1=3)["A1"]["points"] == 3           # only capped


def test_one_task_again_does_not_hide_that_the_others_rest_on_the_old_guidance(w):
    w.edit({"confirmed": True})
    with library.editing(w.aid) as a:
        a["template"]["teacher_focus"] = "ganz anders"
    assert w.api.get_assignment(w.aid)["criteria_changed"][w.sid]["all"]
    w.api.reassess_parts(w.aid, w.sid, ["A2"])
    assert w.api.get_assignment(w.aid)["criteria_changed"][w.sid]["all"]
    w.api.assess(w.aid, [w.sid])
    assert w.sid not in w.api.get_assignment(w.aid)["criteria_changed"]


def _deduction(w):
    return _a(w.sub())["deduction"], _a(w.sub())["deduction_ai"]


def test_the_proposed_deduction_follows_the_errors_the_teacher_removes(w):
    w.api.update_class(w.cls["id"], {"scale_id": "de-np15-he"})
    assert _deduction(w) == (2, 2)
    w.api.remove_error(w.aid, w.sid, 0)
    assert _deduction(w) == (2, 2)     # one error in three words is still far above 6 per 100
    w.api.remove_error(w.aid, w.sid, 0)
    assert _deduction(w) == (0, 0) and not w.api.get_assignment(w.aid)["results"][w.sid]["deduction"]
    assert "deduction" not in w.edited()


def test_the_teachers_own_deduction_stays_when_errors_are_removed(w):
    w.edit({"deduction": 0.5})
    w.api.remove_error(w.aid, w.sid, 0)
    w.api.remove_error(w.aid, w.sid, 0)
    assert _deduction(w)[0] == 0.5 and w.edited()["deduction"]


def test_a_case_closes_when_the_teacher_judged_both_the_same(w):
    _pair(w)
    w.api.set_check_status(w.aid, w.sid, "A1", 2, "full")
    f = lambda: w.api.get_assignment(w.aid)["consistency"]["flags"][0]  # noqa: E731
    assert f()["closed"] == "equal"
    w.api.set_check_status(w.aid, w.sid, "A1", 2, "partial")
    assert "closed" not in f()


def _maximum(w, mx, **more):
    """The maximum of A1 is changed – and more in the same edit; nothing is worked out yet."""
    with library.editing(w.aid) as a:
        library.parts(a["template"])[0].update(max=mx, **{k: v for k, v in more.items() if k != "focus"})
        a["template"]["teacher_focus"] = more.get("focus", a["template"]["teacher_focus"])


def _refresh(w):
    w.api._runner.refresh_assessments(lambda **k: None, w.aid)


@pytest.mark.parametrize("more, run", [
    ({}, lambda w: w.api.assess(w.aid, [w.sid])), ({}, lambda w: w.api.reassess_parts(w.aid, w.sid, ["A2"])),
    ({"focus": "ganz anders"}, _refresh), ({"expectations": "• Kern\n• Membran\n• Wand\n• Plasma"}, _refresh)],
    ids=["assessed again", "another task again", "with new guidance", "with new expectations"])
def test_a_new_maximum_counts_for_changed_ticks_on_every_way(w, more, run):
    w.api.set_check_status(w.aid, w.sid, "A1", 2, "full")
    _maximum(w, 12, **more)
    run(w)
    r = _a(w.sub())["parts"]["A1"]
    assert (r["points"], [c["status"] for c in r["checks"]]) == (12, ["full"] * 3) and "A1" not in w.asked


def test_typed_points_that_equal_the_ais_are_typed_all_the_same(w):
    w.edit({"parts": {"A1": {"points": 4}}})
    assert _new_max(w, A1=12)["A1"]["points"] == 4


def test_typed_points_stay_typed_when_the_maximum_goes_down_and_up_again(w):
    w.edit({"parts": {"A1": {"points": 5}}})
    assert [_new_max(w, A1=m)["A1"]["points"] for m in (3, 6)] == [3, 3]
    w.api.set_check_status(w.aid, w.sid, "A1", 2, "full")   # a click on the checklist: the points follow it again
    assert _new_max(w, A1=12)["A1"]["points"] == 12


def test_an_undone_proposal_of_the_assistant_leaves_no_typed_points(w):
    with library.editing(w.aid) as a:
        a["chat"] = [{"role": "assistant", "content": "", "changes": [{"id": "c1", "sid": w.sid, "kind": "points", "task": "A1",
                      "before": 4, "after": 6, "status": "open", "reason": "r", "confirmed": False}]}]
    assert w.api.chat_apply(w.aid, "c1")["ok"] and w.api.chat_undo(w.aid, "c1")["ok"]
    assert _new_max(w, A1=12)["A1"]["points"] == 8


def test_the_teacher_is_told_when_removing_an_error_changes_the_deduction(w):
    w.edit({"confirmed": True})
    assert w.api.remove_error(w.aid, w.sid, 0)["deduction_changed"] is None
    assert w.api.remove_error(w.aid, w.sid, 0)["deduction_changed"] == [2, 0]
    assert w.sub()["confirmed"]


# ---------------------------------------------------------------- the text changes while it is being assessed (#244)

def _while_assessing(monkeypatch, then):
    real = assess.overall_feedback
    monkeypatch.setattr(assess, "overall_feedback", lambda *a, **k: (then(), real(*a, **k))[1])


def test_a_text_corrected_while_it_is_being_assessed_is_shown_as_changed(w, monkeypatch):
    page = library.get_assignment(w.aid)["pages"][0]
    _while_assessing(monkeypatch, lambda: w.api.save_lines(w.aid, page["id"], [{"text": "ganz anderer Text", "box": [0, 0, 1, .1]}]))
    w.api.reassess_all(w.aid)
    assert w.sub()["transcript"] == "ganz anderer Text"
    assert w.api.get_assignment(w.aid)["text_changed"] == [w.sid]


def test_pages_that_come_while_the_text_is_being_assessed_are_shown_as_changed(w, monkeypatch, tmp_path):
    def second_page():
        with library.editing(w.aid) as a:
            p = library.add_page(a, tmp_path / "p2.jpg", (tmp_path / "p.jpg").read_bytes())
            p.update(text="Seite zwei", status="read")
        w.api.assign_page(w.aid, p["id"], w.sid)
    _while_assessing(monkeypatch, second_page)
    w.api.reassess_all(w.aid)
    assert "Seite zwei" in w.sub()["transcript"] and w.sub()["pages_changed"]


def test_no_assessment_is_saved_for_a_text_whose_pages_were_taken_away_meanwhile(w, monkeypatch):
    with library.editing(w.aid) as a:
        a["submissions"][w.sid]["assessment"] = None  # the first assessment
    page = library.get_assignment(w.aid)["pages"][0]
    told = []
    monkeypatch.setattr("penpal.ollama.notice", lambda key, **p: told.append(key))
    _while_assessing(monkeypatch, lambda: w.api.assign_page(w.aid, page["id"], None))
    w.api.reassess_all(w.aid)
    assert not w.sub()["transcript"] and not w.sub()["assessment"] and "nt_kept_teacher" in told
