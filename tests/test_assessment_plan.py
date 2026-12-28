"""Duration, progress and the requests of an assessment come from one list (#198). Compared with the requests the real job
makes; only the AI's answers are given."""
import pytest
from PIL import Image

from penpal import assess, library, ollama, photos, pipeline, plan

CHECK = "• Zellkern steuert die Zelle\n• Membran schützt die Zelle"
MISSES = "• Membran (andere Variante)\n• Kern (andere Variante)"


@pytest.fixture
def w(sandbox, tmp_path, monkeypatch):
    calls, events = [], []

    def chat_json(model, messages, schema=None, think=None, **kw):
        props = (schema or {}).get("properties", {})
        kind = ("errors" if "errors" in props else "checklist" if "items" in props else "open" if "positives" in props
                else "language" if "categories" in props else "overall" if "overall" in props else "deviation")
        calls.append((kind, think))
        status = "na" if "andere Variante" in messages[-1]["content"] else "full"
        return {"errors": [], "items": [{"n": n, "status": status, "quote": "", "note": ""} for n in (1, 2)], "positives": ["g"],
                "negatives": [], "evidence": [], "comment": "c", "points": [] if kind == "deviation" else 3, "overall": "o",
                "strengths": [], "development": [], "language": {}, "categories": [], "summary": "s"}
    monkeypatch.setattr(ollama, "chat_json", chat_json)
    monkeypatch.setattr(photos, "for_ai", lambda *a, **k: "x")
    monkeypatch.setattr(library, "snapshot", lambda *a, **k: None)
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Eins", "Zwei"])
    sids = [s["id"] for s in c["students"]]

    class W:
        def make(self, expectations, blocks=(), pupils=1, **sub):
            tpl = {"teacher_focus": "streng", "language": {"mark_errors": True}, "blocks": [
                {"id": "b", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [
                    {"id": f"A{i}", "title": "", "max": 4, "task": "t", "expectations": e} | ({"thorough": True} if t else {})
                    for i, (e, t) in enumerate(expectations, 1)]}, *blocks]}
            a = library.create_assignment(c["id"], "KA", "", tpl)
            for sid in sids[:pupils]:
                img = tmp_path / f"{sid}.png"
                Image.new("RGB", (60, 60), "white").save(img)
                p = library.add_page(a, img, img.read_bytes() + sid.encode())
                p.update(student_id=sid, text="eins zwei", status="read", typed=True)
                library.submission(a, sid).update(pages=[p["id"]], transcript="eins zwei", **sub)
            a["curriculum_refs"] = [{"code": "1", "title": "Zelle", "doc": "LP", "page": 1}]
            library.save_assignment(a)
            self.aid, self.sids = a["id"], sids[:pupils]
            return self

        def run(self, **kw):
            calls.clear()
            events.clear()
            pipeline.Runner(lambda e: None).assess_students(lambda **k: events.append(k), self.aid, self.sids, **kw)
            return list(calls)

        def planned(self, only=None, keep=True):
            a = library.get_assignment(self.aid)
            return [(("open" if r.how in ("open", "grid") else "checklist") if r.kind == "part" else r.kind, r.think)
                    for r in plan.requests(a["template"], a["submissions"][self.sids[0]], only, keep)]

        def shares(self):
            return [e["share"] for e in events if "share" in e]

        def etas(self):
            return [e["eta"] for e in events if e.get("step") == "assess"]
        events = property(lambda self: events)
    return W()


FULL = [("errors", "medium"), ("checklist", "medium"), ("checklist", "high"), ("open", "high"), ("overall", None)]
MIXED = [(CHECK, False), (CHECK, True), ("", False)]


def test_everything_anew(w):
    w.make(MIXED)
    assert w.planned() == FULL == w.run()


def test_only_one_task_again(w):
    w.make(MIXED).run()
    only = {w.sids[0]: ["A2"]}
    assert w.planned(only=["A2"]) == [("checklist", "high"), ("overall", None)] == w.run(only=only)


def test_tasks_the_teacher_changed_are_not_asked_again_unless_everything_is_to_be_new(w):
    w.make(MIXED).run()
    with library.editing(w.aid) as a:
        for p in ("A1", "A3"):
            a["submissions"][w.sids[0]]["assessment"]["parts"][p]["points"] = 1
    assert w.planned() == [("errors", "medium"), ("checklist", "high"), ("overall", None)] == w.run()
    assert w.planned(keep=False) == FULL == w.run(keep=False)


def test_the_teachers_first_impression_is_one_more(w):
    w.make(MIXED, teacher_first={"grade": "2", "note": "gut"})
    assert w.planned() == [*FULL, ("deviation", None)] == w.run()


def test_a_language_block_and_a_grid(w):
    w.make([(CHECK, False)], blocks=[
        {"id": "l", "kind": "grades", "weight": 50, "name": {"en": "L", "de": "S"}, "parts": [{"id": "V", "title": "Wortschatz"}]},
        {"id": "g", "kind": "parts", "grid": True, "task": "Schreibe", "weight": 50, "name": {"en": "G", "de": "G"}, "parts": [
            {"id": "content", "title": "Content", "max": 10, "expectations": CHECK, "levels": [[10, "gut"], [0, "nichts"]]}]}])
    assert w.planned() == [("errors", "medium"), ("checklist", "medium"), ("open", "high"), ("language", "high"), ("overall", None)] == w.run()


def test_the_bar_moves_by_duration_and_ends_full(w):
    w.make(MIXED, pupils=2).run()
    s = w.shares()
    assert s[0] == 0 and s == sorted(s) and s[-1] == 1
    # errors 1, checklist 1, thorough 2.5, open 2.5, overall 1 = 8 per pupil, 16 for both
    assert s[:6] == pytest.approx([0, 1 / 16, 2 / 16, 4.5 / 16, 7 / 16, .5])


def test_the_bar_ends_full_when_only_a_part_is_redone(w):
    w.make(MIXED).run()
    w.run(only={w.sids[0]: ["A2"]})
    assert w.shares() == pytest.approx([0, 2.5 / 3.5, 1])


def test_when_the_curriculum_steps_in_the_time_goes_up_with_the_reason_and_the_bar_never_goes_back(w):
    w.make([(MISSES, False), (CHECK, False)])
    assert w.run() == [("errors", "medium"), ("checklist", "medium"), ("open", "high"), ("checklist", "medium"), ("overall", None)]
    s = w.shares()
    assert s == sorted(s) and s[-1] == 1
    ticks = [e for e in w.events if e.get("step") == "assess"]
    i = next(i for i, e in enumerate(ticks) if e["what"] == "curriculum")
    assert ticks[i]["part"] == "A1" and ticks[i]["eta"] > ticks[i - 1]["eta"]


def test_the_remaining_time_follows_the_list_and_the_measured_speed(w):
    from penpal import config
    config.update(assess_step_secs={"fake": 10})
    w.make(MIXED, pupils=2).run()
    assert w.etas()[:2] == [160, 150]  # 16 steps of 10 s, then 15
    assert 0 < config.load()["assess_step_secs"]["fake"] < 10  # measured: the stand-in answers at once


def test_a_pause_leaves_only_the_open_requests(w, monkeypatch):
    w.make(MIXED)
    asked = []
    real = assess.assess_part
    with monkeypatch.context() as m:
        m.setattr(assess, "assess_part", lambda *a, **k: (real(*a, **k), asked.append(1))[0])
        m.setattr(pipeline.Runner, "cancelled", lambda self: len(asked) == 2)  # stopped during the second task
        w.run()
    assert w.run() == [("checklist", "high"), ("open", "high"), ("overall", None)]
    assert w.shares() == pytest.approx([0, 2.5 / 6, 5 / 6, 1])


def test_the_window_gets_the_duration_for_each_work_kept_or_anew(w):
    from penpal import config
    from penpal.app import Api
    w.make(MIXED).run()
    config.update(assess_step_secs={})
    with library.editing(w.aid) as a:
        a["submissions"][w.sids[0]]["assessment"]["parts"]["A2"]["points"] = 1
    api = Api()
    assert api.get_assignment(w.aid)["assess_secs"] == {w.sids[0]: {"keep": round(5.5 * 60), "new": 8 * 60}}


def test_a_first_impression_that_agrees_is_not_asked_about_and_not_measured(w, monkeypatch):
    from penpal import grading
    monkeypatch.setattr(grading, "grade_gap", lambda *a: 0)
    w.make(MIXED, teacher_first={"grade": "2", "note": ""})
    ended = []
    real = plan.Progress.end
    monkeypatch.setattr(plan.Progress, "end", lambda self, secs=None: (real(self, secs), ended.append(self.spent))[0])
    assert w.run() == FULL and ended == [8] and w.shares()[-1] == 1


def test_a_first_impression_entered_meanwhile_is_a_step_too(w, monkeypatch):
    w.make([(CHECK, False)])
    real = assess.overall_feedback

    def typed_meanwhile(*a, **k):
        with library.editing(w.aid) as x:
            x["submissions"][w.sids[0]]["teacher_first"] = {"grade": "2", "note": "gut"}
        return real(*a, **k)
    monkeypatch.setattr(assess, "overall_feedback", typed_meanwhile)
    assert w.run()[-1] == ("deviation", None)
    assert [e["what"] for e in w.events if e.get("step") == "assess"][-1] == "deviation" and w.shares()[-1] == 1


@pytest.mark.parametrize("during, change", [
    (1, {"transcript": "", "pages": []}),                         # the second pupil's text vanishes before their turn
    (2, {"assessment": {"parts": {}}, "confirmed": True})],       # the teacher confirms them while they are assessed
    ids=["text gone", "confirmed by the teacher"])
def test_the_bar_ends_full_although_the_last_pupil_is_left_out(w, monkeypatch, during, change):
    w.make([(CHECK, False)], pupils=2)
    real, n = assess.overall_feedback, []

    def changes(*a, **k):
        n.append(1)
        if len(n) == during:
            with library.editing(w.aid) as x:
                x["submissions"][w.sids[1]].update(change)
        return real(*a, **k)
    monkeypatch.setattr(assess, "overall_feedback", changes)
    w.run()
    assert w.shares()[-1] == 1


def test_another_thinking_choice_counts_from_the_next_task_on_and_the_time_follows(w, monkeypatch):
    from penpal import config
    config.update(assess_step_secs={"fake": 10})
    w.make([("", False), ("", False), ("", False)])
    real = assess.assess_part

    def switch_after_the_first(model, part, *a, **k):
        got = real(model, part, *a, **k)
        config.update(assess_thinking="medium")
        return got
    monkeypatch.setattr(assess, "assess_part", switch_after_the_first)
    assert w.run() == [("errors", "medium"), ("open", "high"), ("open", "medium"), ("open", "medium"), ("overall", None)]
    assert w.etas() == [95, 85, 30, 20, 10]  # 1 + 3 × 2.5 + 1 steps of 10 s; after the switch three steps are left
    assert w.shares() == sorted(w.shares()) and w.shares()[-1] == 1


def test_a_switch_while_a_task_is_assessed_does_not_change_what_that_task_counts(w):
    from penpal import config
    w.make([("", False)])
    a = library.get_assignment(w.aid)
    reqs = plan.requests(a["template"], a["submissions"][w.sids[0]])
    run = plan.Progress({"s": reqs}, 10)
    run.pupil("s", reqs)
    run.next("errors")
    run.next("part", "A1")                      # asked at high …
    config.update(assess_thinking="none")       # … and switched before the answer is there
    run.next("overall")
    assert run.spent == 1 + 2.5                 # the measured speed rests on what was really asked
