"""The label of a task is changed after assessing (#237): everything about it follows the new label – nothing is assessed
again, nothing counts as changed. As the window does it: it sends the template with the changed label."""
import copy
# ruff: noqa: F811 – the fixture w is imported

import pytest

from penpal import assess, edits, library
from test_changes_stay import _a, _pair, _points, _waits, w  # noqa: F401 – the world with one assessed pupil


@pytest.fixture(autouse=True)
def refreshed(w, monkeypatch):
    """'Criteria changed, assess again' is noted, not run – it waits 15 s for the teacher to stop typing."""
    jobs, run = [], w.api._runner.submit
    monkeypatch.setattr(w.api._runner, "submit", lambda kind, *a, **k: jobs.append(kind) if kind == "refresh" else run(kind, *a, **k))
    return jobs


def _rename(w, **to):
    tpl = w.api.get_assignment(w.aid)["template"]
    base = copy.deepcopy(tpl)
    for p in library.parts(tpl):
        p["id"] = to.get(p["id"], p["id"])
    return w.api.update_assignment(w.aid, {"template": tpl, "template_base": base})


def _kept(w):
    """What the window keeps for an undo step: the pupil's state and which task each label stands for."""
    s = w.sub()
    return {k: s.get(k) for k in w.api.UNDO_KEYS}, edits.labels(library.get_assignment(w.aid))


def _change(w, change):
    """One edit in the window: the template before (for undo) and after."""
    tpl = w.api.get_assignment(w.aid)["template"]
    base = copy.deepcopy(tpl)
    change(tpl["blocks"][0]["parts"])
    got = w.api.update_assignment(w.aid, {"template": tpl, "template_base": copy.deepcopy(base)})
    return base, copy.deepcopy(got["template"])


def _take_over(w):
    """A1 is deleted, A2 gets its label."""
    return _change(w, lambda ps: ps.pop(0)), _change(w, lambda ps: ps[0].update(id="A1"))


def _undo(w, step):
    w.api.update_assignment(w.aid, {"template": copy.deepcopy(step[0]), "template_base": copy.deepcopy(step[1])})


def _pts(w):
    return {k: r["points"] for k, r in _a(w.sub())["parts"].items()}


def test_the_teachers_points_follow_and_nothing_is_assessed_again(w, refreshed):
    _points(w, A2=7)
    got = _rename(w, A2="2b")
    assert _pts(w) == {"A1": 4, "2b": 7} and refreshed == [] and not got["criteria_changed"]
    assert w.edited() == {"parts": {"2b": ["points"]}}


def test_a_confirmed_work_keeps_its_result_and_stays_confirmed(w):
    _points(w, A2=7)
    w.edit({"confirmed": True})
    before = w.api.get_assignment(w.aid)["results"][w.sid]["total"]
    got = _rename(w, A2="2b")
    assert got["results"][w.sid]["total"] == before and w.sub()["confirmed"]


def test_an_untouched_assessment_still_counts_as_unchanged(w):
    _rename(w, A1="1", A2="2")
    assert w.edited() is None and _pts(w) == {"1": 4, "2": 5}


def test_two_labels_can_change_places(w, refreshed):
    _points(w, A2=7)
    got = _rename(w, A1="A2", A2="A1")
    assert _pts(w) == {"A2": 4, "A1": 7} and refreshed == [] and not got["criteria_changed"]
    assert len(_a(w.sub())["parts"]["A2"]["checks"]) == 3


def test_a_label_changed_twice_and_back(w):
    _points(w, A2=7)
    for a, b in (("A2", "A"), ("A", "A23"), ("A23", "A2")):
        _rename(w, **{a: b})
    assert _pts(w) == {"A1": 4, "A2": 7}


def test_a_new_task_with_the_freed_label_starts_without_an_assessment(w):
    _points(w, A2=7)
    _rename(w, A2="2b")
    tpl = w.api.get_assignment(w.aid)["template"]
    base = copy.deepcopy(tpl)
    tpl["blocks"][0]["parts"].append({"id": "A2", "title": "", "max": 3, "unit": "BE", "task": "", "expectations": ""})
    w.api.update_assignment(w.aid, {"template": tpl, "template_base": base})
    keys = [p["key"] for p in library.parts(library.get_assignment(w.aid)["template"])]
    assert len(set(keys)) == 3 and _pts(w)["2b"] == 7


def test_a_deleted_task_and_a_new_one_are_no_renaming(w):
    _points(w, A2=7)
    tpl = w.api.get_assignment(w.aid)["template"]
    base = copy.deepcopy(tpl)
    tpl["blocks"][0]["parts"][1] = {"id": "B1", "title": "", "max": 3, "unit": "BE", "task": "", "expectations": ""}
    w.api.update_assignment(w.aid, {"template": tpl, "template_base": base})
    assert _pts(w).get("B1") != 7


def test_what_the_background_wrote_meanwhile_stays_with_the_renamed_task(w):
    tpl = w.api.get_assignment(w.aid)["template"]
    base = copy.deepcopy(tpl)
    with library.editing(w.aid) as a:
        library.parts(a["template"])[1]["expectations"] = "• vom KI-Entwurf"
    tpl["blocks"][0]["parts"][1]["id"] = "2b"
    w.api.update_assignment(w.aid, {"template": tpl, "template_base": base})
    parts = library.parts(library.get_assignment(w.aid)["template"])
    assert [(p["id"], p["expectations"]) for p in parts][1:] == [("2b", "• vom KI-Entwurf")]


def test_consistency_cases_and_proposals_of_the_assistant_follow(w):
    _pair(w)
    with library.editing(w.aid) as a:
        a["chat"] = [{"role": "assistant", "content": "", "changes": [
            {"id": "c1", "sid": w.sid, "kind": "points", "task": "A2", "before": 5, "after": 8, "status": "open", "reason": "r", "confirmed": False},
            {"id": "c2", "sid": w.sid, "kind": "assess", "tasks": ["A2"], "status": "open", "reason": "r", "confirmed": False}]}]
    _rename(w, A1="1a", A2="2b")
    assert w.api.chat_apply(w.aid, "c1")["ok"] and _pts(w)["2b"] == 8
    assert w.api.chat_apply(w.aid, "c2")["ok"] and w.asked == ["2b"]
    w.api.resolve_consistency(w.aid, 0, "b")
    assert _a(w.sub())["parts"]["1a"]["points"] == 6


def test_an_applied_proposal_can_still_be_undone(w):
    _points(w, A2=7)
    with library.editing(w.aid) as a:
        a["chat"] = [{"role": "assistant", "content": "", "changes": [
            {"id": "c1", "sid": w.sid, "kind": "assess", "tasks": ["A2"], "status": "open", "reason": "r", "confirmed": False}]}]
    assert w.api.chat_apply(w.aid, "c1")["ok"] and _pts(w)["A2"] == 5
    _rename(w, A2="2b")
    assert w.api.chat_undo(w.aid, "c1")["ok"] and _pts(w) == {"A1": 4, "2b": 7}


def test_undo_in_the_window_brings_a_state_from_before_the_renaming_back_under_the_new_label(w):
    state, keys = _kept(w)
    _points(w, A2=7)
    _rename(w, A2="2b")
    w.api.restore_assessment(w.aid, w.sid, state, keys)
    assert _pts(w) == {"A1": 4, "2b": 5}


def test_undo_of_a_consistency_decision_from_before_the_renaming(w):
    _pair(w)
    cons = library.get_assignment(w.aid)["consistency"]
    _rename(w, A1="1a")
    got = w.api.update_assignment(w.aid, {"consistency": cons})
    assert got["consistency"]["flags"][0]["part"] == "1a"


def test_a_named_task_asked_for_before_the_renaming_is_assessed_under_its_new_label(w, monkeypatch):
    _waits(w, monkeypatch, lambda: w.api.reassess_parts(w.aid, w.sid, ["A2"]), lambda: _rename(w, A1="A2", A2="A1"))
    assert w.asked == ["A1"]


def test_renamed_while_the_pupil_is_being_assessed(w, monkeypatch):
    _points(w, A2=7)
    real, done = assess.overall_feedback, []

    def feedback(*a, **k):  # the last step: the teacher changes the label now
        if not done:
            done.append(_rename(w, A1="1a", A2="2b"))
        return real(*a, **k)
    monkeypatch.setattr(assess, "overall_feedback", feedback)
    before = _a(w.sub())["created"]
    w.api.assess(w.aid, [w.sid])
    assert _pts(w) == {"1a": 4, "2b": 7} and _a(w.sub())["created"] != before
    assert not w.api.get_assignment(w.aid)["criteria_changed"]


@pytest.mark.parametrize("fresh", [True, False], ids=["first assessment", "own points"])
def test_renamed_while_an_earlier_pupil_is_being_assessed(w, monkeypatch, fresh):
    c = library.get_class(w.cls["id"])
    c["students"].append({"id": "s2", "name": "Pupil Two"})
    library.save_class(c)
    with library.editing(w.aid) as a:
        a["pages"].append(a["pages"][0] | {"id": "p2", "student_id": "s2"})
        old = {} if fresh else {"assessment": copy.deepcopy(a["submissions"][w.sid]["assessment"])}
        a["submissions"]["s2"] = {"pages": ["p2"], "transcript": "eins zwei drei", "transcript_status": "checked"} | old
        if not fresh:
            a["submissions"]["s2"]["assessment"]["parts"]["A2"]["points"] = 9
    real, done = assess.overall_feedback, []
    monkeypatch.setattr(assess, "overall_feedback", lambda *a, **k: (done or done.append(_rename(w, A2="2b")), real(*a, **k))[1])
    w.api.assess(w.aid, [w.sid, "s2"])
    parts = library.get_assignment(w.aid)["submissions"]["s2"]["assessment"]["parts"]
    assert {k: r["points"] for k, r in parts.items()} == {"A1": 4, "2b": 5 if fresh else 9}


# ------------------------------------------------------------------ a task is deleted, its label goes to another one

def test_a_deleted_task_comes_back_with_its_assessment(w):
    _points(w, A1=6, A2=7)
    w.edit({"confirmed": True})
    delete, rename = _take_over(w)
    assert _pts(w) == {"A1": 7}
    _undo(w, rename)
    _undo(w, delete)
    got = w.api.get_assignment(w.aid)
    assert _pts(w) == {"A1": 6, "A2": 7} and got["results"][w.sid]["total"]["points"] == 13 and w.sub()["confirmed"]
    assert not got["criteria_changed"]


def test_a_text_corrected_while_the_task_was_away_is_noticed(w, refreshed):
    delete = _change(w, lambda ps: ps.pop(0))
    with library.editing(w.aid) as a:
        a["submissions"][w.sid]["transcript"] = "ein anderer Text"
    w.api.assess(w.aid, [w.sid])
    _undo(w, delete)
    assert w.api.get_assignment(w.aid)["criteria_changed"][w.sid]["parts"] == ["A1"] and refreshed[-1] == "refresh"


def test_a_new_task_with_the_label_of_a_deleted_one_starts_empty(w):
    _points(w, A2=7)
    _change(w, lambda ps: ps.__setitem__(1, {"id": "A2", "title": "neu", "max": 10, "unit": "BE", "task": "", "expectations": ""}))
    assert _pts(w) == {"A1": 4}


@pytest.mark.parametrize("change", [{"kind": "points", "task": "A1", "before": 4, "after": 6}, {"kind": "assess", "tasks": ["A1"]}])
def test_a_card_for_a_deleted_task_does_not_hit_the_one_that_got_its_label(w, change):
    _points(w, A2=4)
    with library.editing(w.aid) as a:
        a["chat"] = [{"role": "assistant", "content": "", "changes": [
            {"id": "c1", "sid": w.sid, "status": "open", "reason": "r", "confirmed": False} | change]}]
    _take_over(w)
    r = w.api.chat_apply(w.aid, "c1")
    assert (r["ok"], r["key"]) == (False, "ch_task_gone") and _pts(w) == {"A1": 4} and w.asked == []


def test_a_case_of_a_deleted_task_is_closed_and_changes_nothing(w):
    _pair(w)
    steps = _take_over(w)
    f = w.api.get_assignment(w.aid)["consistency"]["flags"][0]
    before = w.sub()
    w.api.resolve_consistency(w.aid, 0, "b")
    assert f["closed"] == "gone" and not any(f["preview"].values()) and w.sub() == before
    _undo(w, steps[1])
    _undo(w, steps[0])
    assert "closed" not in w.api.get_assignment(w.aid)["consistency"]["flags"][0]


def test_a_waiting_job_leaves_a_deleted_task_out_and_says_so(w, monkeypatch):
    from penpal import ollama
    _points(w, A2=7)
    said = []
    _waits(w, monkeypatch, lambda: w.api.reassess_parts(w.aid, w.sid, ["A1"]),
           lambda: (_take_over(w), monkeypatch.setattr(ollama, "notice", lambda key, **p: said.append(key))))
    assert w.asked == [] and _pts(w) == {"A1": 7} and said == ["nt_task_gone"]


def test_undo_in_the_window_after_a_saved_state_was_put_back(w):
    old = library.get_assignment(w.aid)
    _rename(w, A2="2b")
    _points(w, **{"2b": 7})
    state, keys = _kept(w)
    library.save_assignment(old)
    w.api.restore_assessment(w.aid, w.sid, state, keys)
    assert _pts(w) == {"A1": 4, "A2": 7}


def test_undo_of_points_keeps_a_task_that_came_back_since(w):
    _points(w, A1=6)
    delete = _change(w, lambda ps: ps.pop(0))
    state, keys = _kept(w)
    _points(w, A2=7)
    _undo(w, delete)
    w.api.restore_assessment(w.aid, w.sid, state, keys)
    assert _pts(w) == {"A1": 6, "A2": 5} and not w.api.get_assignment(w.aid)["criteria_changed"]


def test_renamed_while_the_assistant_answers(w, monkeypatch):
    from penpal import chat, config, ollama

    def answer(m, a, cls, text, lang, private, tab, vision=None, act=None, **k):
        act("change_points", w.sid, {"task": "A2", "points": 8, "reason": "r"})
        act("assess_again", w.sid, {"tasks": ["a2"], "reason": "r"})
        _rename(w, A1="A2", A2="2b")
        assert "does not exist" in act("change_points", w.sid, {"task": "A2", "points": 1, "reason": "r"})  # another task by now
        return {"role": "assistant", "content": "ok", "tools": []}
    monkeypatch.setattr(chat, "answer", answer)
    monkeypatch.setattr(config, "effective_models", lambda *a: {"chat": ["fake"], "assess": ["fake"]})
    monkeypatch.setattr(ollama, "start", lambda *a: None)
    monkeypatch.setattr("threading.Thread", lambda target, daemon=None: type("T", (), {"start": lambda self: target()})())
    assert w.api.chat_send(w.aid, "Frage")
    [c1, c2] = library.get_assignment(w.aid)["chat"][-1]["changes"]
    assert c1["task"] == "2b" and c2["tasks"] == ["2b"]
    assert w.api.chat_apply(w.aid, c1["id"])["ok"] and _pts(w) == {"A2": 4, "2b": 8}


def test_the_teacher_is_told_when_no_model_can_answer(w, monkeypatch):
    from penpal import ollama

    def start(*a):
        raise ollama.OllamaError("err_not_installed", "")
    monkeypatch.setattr(ollama, "start", start)
    monkeypatch.setattr("threading.Thread", lambda target, daemon=None: type("T", (), {"start": lambda self: target()})())
    w.api.chat_send(w.aid, "Frage")
    assert library.get_assignment(w.aid)["chat"][-1]["error"]["key"] == "err_not_installed"
