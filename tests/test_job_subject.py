"""Every job says what it is about (#195): queue, bell, log and chat read that instead of guessing it from the position of
the arguments – and the chat always answers from the present state."""
import inspect
import re
from pathlib import Path

import pytest
from PIL import Image

from penpal import jobs, library, ollama, pipeline


@pytest.fixture
def w(sandbox, tmp_path):
    from penpal.app import Api
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Lena Schmidt", "Tom Weber"])
    sids = [s["id"] for s in c["students"]]
    tpl = {"teacher_focus": "streng", "blocks": [{"id": "b", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [
        {"id": "A1", "title": "Zelle", "max": 4, "task": "t", "expectations": "• Kern\n• Wand"}]}]}
    a = library.create_assignment(c["id"], "Zellen", "", tpl)
    pages = []
    for i, sid in enumerate(sids):
        img = tmp_path / f"{i}.png"
        Image.new("RGB", (60 + i, 60), "white").save(img)
        p = library.add_page(a, img, img.read_bytes())
        p.update(student_id=sid, text="Text", status="read")
        pages.append(p["id"])
        library.submission(a, sid).update(pages=[p["id"]], transcript="Text", assessment={"parts": {
            "A1": {"points": 2, "ai_points": 2, "comment": "k", "ai_comment": "k"}}})
    library.save_assignment(a)
    api = Api()
    api._session.until = 1e12
    return type("W", (), {"api": api, "r": api._runner, "aid": a["id"], "cid": c["id"], "lena": sids[0], "tom": sids[1],
                          "pages": pages, "cls": library.get_class(c["id"])})()


def task(w, fn, *args, kind="assess"):
    return w.r._task("t1", kind, kind, getattr(w.r, fn), args)


def test_every_job_that_is_queued_says_what_it_is_about():
    src = "".join((Path(pipeline.__file__).parent / f).read_text(encoding="utf-8") for f in ("app.py", "pipeline.py"))
    names = set(re.findall(r'submit\("\w+", "\w+", self(?:\._runner)?\.(\w+)', src))
    assert len(names) > 25
    for n in sorted(names):
        job = getattr(pipeline.Runner, n)
        assert hasattr(job, "about"), n
        given = inspect.signature(job).parameters
        for param, role in (("assignment_id", "assignment"), ("class_id", "cls"), ("student_id", "pupil"), ("student_ids", "pupils")):
            assert param not in given or job.about["roles"].get(role) == param, f"{n} does not name its {param}"


def test_a_name_that_is_no_parameter_of_the_job_is_refused_at_once():
    with pytest.raises(TypeError):
        @jobs.about(assignment="assignmentid")
        def job(self, report, assignment_id): ...
    with pytest.raises(TypeError):
        jobs.about(assesses="listd")


@pytest.mark.parametrize("fn, args, who, count", [
    ("assess_students", lambda w: (w.aid, [w.lena], None, True), "Lena Schmidt", 1),
    ("assess_students", lambda w: (w.aid, [w.lena, w.tom]), None, 2),
    ("transcribe_pages", lambda w: (w.aid, [w.pages[1]], True), "Tom Weber", 1),
    ("transcribe_pages", lambda w: (w.aid,), None, None),
    ("read_line", lambda w: (w.aid, w.pages[0], 3), "Lena Schmidt", None),
    ("import_photos", lambda w: (w.aid, ["/x/1.jpg", "/x/2.jpg"], w.tom, None), "Tom Weber", 2),
    ("second_read", lambda w: (w.aid, w.lena), "Lena Schmidt", None),
    ("quickcheck", lambda w: (w.aid, ["/x/1.jpg"]), None, 1),
    ("export_all", lambda w: (w.aid, ["feedback"]), None, None)])
def test_a_job_names_assignment_pupil_and_count(w, fn, args, who, count):
    t = task(w, fn, *args(w))
    assert (t["context"], (t["who"] or {}).get("name"), t["count"], t["about"]["aid"]) == ("7a · Zellen", who, count, w.aid)


def test_jobs_of_a_class_and_of_nothing_in_particular(w):
    t = task(w, "add_curriculum", w.cid, "/x/lp.pdf", "LP")
    assert (t["context"], t["about"]["aid"], t["about"]["cid"]) == ("7a", None, w.cid)
    t = task(w, "read_inbox", ["p1", "p2"])
    assert (t["context"], t["who"], t["count"]) == ("", None, 2)


def test_a_job_paused_before_the_change_goes_on_with_its_details(w, monkeypatch):
    w.r.paused = [{"kind": "assess", "label": "assess", "fn": "assess_students", "args": [w.aid, [w.lena], None, {}], "done": []}]
    put = []
    monkeypatch.setattr(w.r.q, "put", put.append)
    assert w.r.resume()
    assert put[0]["about"]["pupils"] == [w.lena] and put[0]["who"]["name"] == "Lena Schmidt"


def _stale(w, sid):
    from penpal import assess
    with library.editing(w.aid) as a:
        for s in a["submissions"].values():
            s["assessment"]["basis"] = assess.basis(a["template"])
        a["submissions"][sid]["assessment"]["basis"]["A1"] = "older"


@pytest.mark.parametrize("fn, args, lena, tom", [
    ("assess_students", lambda w: (w.aid, [w.lena]), True, False), ("refresh_assessments", lambda w: (w.aid,), True, False),
    ("quickcheck", lambda w: (w.aid, ["/x/1.jpg"]), True, True), ("export_all", lambda w: (w.aid, []), False, False)])
def test_the_chat_waits_while_the_work_is_being_assessed(w, fn, args, lena, tom):
    _stale(w, w.lena)
    w.r.current = task(w, fn, *args(w), kind="x")
    try:
        assert (w.api.busy_assessing(w.aid, w.lena), w.api.busy_assessing(w.aid, w.tom)) == (lena, tom)
    finally:
        w.r.current = None


# ------------------------------------------------------------------ the chat and the present state

@pytest.fixture
def talk(w, monkeypatch):
    """ask(question, *steps): the model first takes each step (a function that may change things, or a tool call), then
    answers. Returns everything it was sent."""
    import time
    sent = []
    monkeypatch.setattr(ollama, "start", lambda *a, **k: None)
    monkeypatch.setattr(pipeline.config, "effective_models", lambda s: {r: ("m", "k") for r in ("chat", "assess", "read", "read_fix")})

    def ask(question, *steps):
        sent.clear()
        todo = list(steps)

        def stream(model, messages, tools=None, cancel=None):
            sent.append("\n".join(m.get("content") or "" for m in messages))
            while todo and callable(todo[0]):
                todo.pop(0)()
            if todo:
                name, args = todo.pop(0)
                yield "tools", [{"function": {"name": name, "arguments": args}}]
            else:
                yield "text", "Gut."
        monkeypatch.setattr(ollama, "stream_chat", stream)
        assert w.api.chat_send(w.aid, question)
        end = time.time() + 5
        while w.api._chatting and time.time() < end:
            time.sleep(0.01)
        assert "error" not in library.get_assignment(w.aid)["chat"][-1]
        return sent
    return ask


def _label(w, sid):
    from penpal import privacy
    return privacy.label(privacy.pseudonyms(w.cls)[sid])


def test_a_look_up_sees_what_changed_while_the_answer_was_being_written(w, talk):
    sent = talk("Wie steht Lena?", lambda: w.api.update_assessment(w.aid, w.lena, {"parts": {"A1": {"points": 4}}}),
                ("pupil_work", {"pupil": _label(w, w.lena)}))
    assert "A1: 4 of 4 BE" in sent[-1]


def test_the_state_is_read_after_the_ai_has_started_not_before(w, talk, monkeypatch):
    def start(*a, **k):
        w.api.update_assessment(w.aid, w.lena, {"confirmed": True})
    monkeypatch.setattr(ollama, "start", start)
    assert "1 confirmed" in talk("Wie weit sind wir?")[0]


def test_the_chat_knows_what_penpal_is_doing_right_now(w, talk):
    w.r.current = task(w, "assess_students", w.aid, [w.lena])
    try:
        sent = talk("Wie steht Lena?", ("pupil_work", {"pupil": _label(w, w.lena)}))
    finally:
        w.r.current = None
    assert f"RIGHT NOW: assess students ({_label(w, w.lena)}) – running" in sent[0] and "Schmidt" not in sent[0]
    assert "being assessed again at this moment" in sent[-1]
    assert "RIGHT NOW: nothing is running" in talk("Und jetzt?")[0]


def test_the_chat_knows_what_became_of_its_proposals_and_what_was_finished_since(w, talk):
    talk("Gib Lena 4 Punkte", ("change_points", {"pupil": _label(w, w.lena), "task": "A1", "points": 4, "reason": "passt"}))
    cid = library.get_assignment(w.aid)["chat"][-1]["changes"][0]["id"]
    assert f"{_label(w, w.lena)} A1 points 2 → 4: not decided yet" in talk("Und?")[0]
    assert w.api.chat_apply(w.aid, cid)["ok"]
    library.log_ai(w.aid, "act_assess_done", "assess", n=2)
    first = talk("Und nun?")[0]
    assert f"{_label(w, w.lena)} A1 points 2 → 4: applied" in first and "assess done (n=2)" in first
    assert "earlier answers may be out of date" in first


def test_a_work_whose_changed_tasks_are_the_teachers_own_is_not_waited_for(w):
    _stale(w, w.lena)
    w.api.update_assessment(w.aid, w.lena, {"parts": {"A1": {"points": 4}}})  # PenPal will not redo this task
    w.r.current = task(w, "refresh_assessments", w.aid)
    try:
        assert not w.api.busy_assessing(w.aid, w.lena)
    finally:
        w.r.current = None


def test_what_finished_while_the_answer_was_written_is_told_the_next_time(w, talk):
    talk("Wie steht es?", lambda: library.log_ai(w.aid, "act_assess_done", "assess", n=2))
    assert "FINISHED SINCE YOUR LAST ANSWER: assess done (n=2)" in talk("Und jetzt?")[0]


def test_a_failed_answer_does_not_hide_what_was_finished(w, talk):
    talk("Hallo")
    library.log_ai(w.aid, "act_read_done", "texts", n=3)
    with library.editing(w.aid) as a:
        a["chat"].append({"role": "assistant", "content": "", "error": {"key": "err_ollama"}, "at": a["ai_log"][-1]["at"] + 1})
    assert "read done (n=3)" in talk("Und jetzt?")[0]


def test_paused_and_waiting_jobs_of_both_lanes_are_known_to_the_chat(w, talk):
    w.r.paused = [{"kind": "assess", "label": "assess", "fn": "assess_students", "args": [w.aid, [w.tom]], "done": []}]
    try:
        assert f"assess students ({_label(w, w.tom)}) – paused" in talk("Was läuft?")[0]
    finally:
        w.r.paused = []
    w.r.fast_q.queue.append(task(w, "import_fast", w.aid, ["/x/1.jpg"], w.lena, None) | {"lane": "fast"})  # the worker is not woken
    try:
        assert f"import fast ({_label(w, w.lena)}) – waiting" in talk("Was läuft?")[0]
    finally:
        w.r.fast_q.queue.clear()


def test_a_proposal_from_before_there_was_a_status_was_applied_at_once(w, talk):
    with library.editing(w.aid) as a:
        a["chat"] = [{"role": "assistant", "content": "ok", "at": 1, "changes": [
            {"kind": "points", "sid": w.lena, "task": "A1", "before": 2, "after": 3}]}]
    assert "points 2 → 3: applied" in talk("Und?")[0]


def test_a_pupil_whose_assessment_is_finished_is_free_while_the_class_goes_on(w):
    w.r.current = task(w, "assess_students", w.aid, [w.lena, w.tom])
    try:
        assert w.api.busy_assessing(w.aid, w.lena) and w.api.busy_assessing(w.aid, w.tom)
        w.r.current["done"].add(f"assess:{w.lena}")
        assert not w.api.busy_assessing(w.aid, w.lena) and w.api.busy_assessing(w.aid, w.tom)
    finally:
        w.r.current = None
