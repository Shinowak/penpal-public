"""A second model assesses the class after the first pass (#167, #168): it changes nothing, the teacher decides. Invented names."""
import pytest

from penpal import catalog, config, library, ollama, pipeline

FIRST = "Zyxa"
EXP = ["Grund genannt", "Folge genannt"]


@pytest.fixture
def w(sandbox, monkeypatch):
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", [f"{FIRST} Quorbel", "Brimo Talvek"])
    ids = [s["id"] for s in c["students"]]
    tpl = {"teacher_focus": "streng", "language": {"mark_errors": False}, "blocks": [
        {"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [
            {"id": "A1", "title": "Klima", "max": 4, "task": "Erkläre.", "expectations": "\n".join("- " + e for e in EXP)},
            {"id": "A2", "title": "Diagramm", "max": 4, "task": "Zeichne ein Diagramm.", "expectations": "- Achsen beschriftet\n- Kurve rot"},
            {"id": "A3", "title": "Urteil", "max": 4, "task": "Beurteile.", "expectations": ""}]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    text = f"{FIRST} schreibt: es regnet, weil warme Luft aufsteigt und sich dabei abkühlt. " * 4
    for sid in ids:
        library.submission(a, sid).update(transcript=text, free_text=True)
    library.save_assignment(a)
    config.update(model="first", model_key="qwen4-35b-s", opinion_model="second", opinion_model_key="gemma4-12b", setup_done=True)
    x = type("W", (), {})()
    x.sent, x.events, x.unloaded, x.fail, x.stop_after, x.log = [], [], [], False, None, []

    def answer(model, messages, schema=None, part=None, **kw):
        q = messages[-1]["content"] if isinstance(messages[-1]["content"], str) else str(messages[-1]["content"])
        x.sent.append((model, part, q))
        if model == "second" and x.fail:
            raise ollama.OllamaError("err_json", "broken")
        if x.stop_after and sum(m == "second" for m, *_ in x.sent) >= x.stop_after:
            x.stopped = True
        st = "missing" if model == "second" else "full"
        if "Expected content" in q:
            return {"items": [{"n": 1, "status": "full", "quote": "", "note": "steht da"}, {"n": 2, "status": st, "quote": "", "note": f"{model} meint"}],
                    "comment": "gut", "points_reason": "", "extra": ""}
        return {"points": 3, "strengths": ["klar"], "weaknesses": [], "positives": ["klar"], "negatives": [], "comment": "gut", "overall": "gut"}
    monkeypatch.setattr(ollama, "chat_json", answer)
    monkeypatch.setattr(ollama, "has_model", lambda n: n != "gone")
    monkeypatch.setattr(ollama, "unload", x.unloaded.append)
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "cancelled", lambda self: getattr(x, "stopped", False))
    x.api = Api()
    x.api._session.until = 1e12
    x.aid, x.ids, x.r = a["id"], ids, x.api._runner
    monkeypatch.setattr(x.r, "_hw", {"fake": True}, raising=False)
    monkeypatch.setattr(catalog, "recommend", lambda hw=None: [{"key": "gemma4-12b", "fit": x.fit}])
    x.fit, x.jobs = "ok", []
    monkeypatch.setattr(x.r, "submit", lambda kind, label, fn, *args, **kw: x.jobs.append((fn, args)) or "t")
    monkeypatch.setattr(x.r, "_log", lambda aid, key, *a, **p: x.log.append((key, p)))
    x.report = lambda **kw: x.events.append(kw)

    def run():
        x.r.assess_students(x.report, x.aid, ids)
        x.before = {sid: s["assessment"] for sid, s in library.get_assignment(x.aid)["submissions"].items()}
        for fn, args in x.jobs:
            fn(x.report, *args)
        x.jobs.clear()
    x.run = run
    x.view = lambda i=0: x.api.get_assignment(x.aid)["opinion"].get(ids[i]) or {}
    x.asked = lambda: [p for m, p, _ in x.sent if m == "second"]
    return x


def test_the_opinion_model_is_asked_once_per_checklist_task_without_a_photo_and_changes_nothing(w):
    w.run()
    assert w.asked() == ["A1", "A1"]                                         # after the class; no drawing, no open question
    assert [m for m, *_ in w.sent].index("second") > max(i for i, (m, *_) in enumerate(w.sent) if m == "first")
    assert {sid: s["assessment"] for sid, s in library.get_assignment(w.aid)["submissions"].items()} == w.before
    assert FIRST not in str([q for m, _, q in w.sent if m == "second"]) and w.unloaded == ["second"]


def test_the_difference_is_shown_until_the_teacher_decides(w):
    w.run()
    assert w.view()["open"] == {"A1": [{"i": 1, "status": "missing", "note": "second meint"}]}
    assert w.view()["none"] == {"A2": "photo", "A3": "open"}
    w.api.set_check_status(w.aid, w.ids[0], "A1", 1, "missing")              # taken over: like any click of the teacher
    assert not w.view()["open"] and library.get_assignment(w.aid)["submissions"][w.ids[0]]["assessment"]["parts"]["A1"]["points"] == 2
    w.api.keep_first_opinion(w.aid, w.ids[1], "A1", 1)
    assert not w.view(1)["open"] and library.get_assignment(w.aid)["submissions"][w.ids[1]]["assessment"]["parts"]["A1"]["points"] == 4


def test_a_confirmed_submission_keeps_its_open_difference(w):
    w.run()
    w.api.update_assessment(w.aid, w.ids[0], {"confirmed": True})
    assert w.view()["open"]


def test_assessed_again_the_old_second_opinion_is_gone(w):
    w.run()
    w.r.assess_students(w.report, w.aid, [w.ids[0]])
    assert not w.view() and w.view(1)["open"]


def test_a_renamed_task_keeps_its_second_opinion(w):
    w.run()
    a = w.api.get_assignment(w.aid)
    a["template"]["blocks"][0]["parts"][0]["id"] = "1a"
    w.api.update_assignment(w.aid, {"template": a["template"], "labels": a["labels"]})
    assert list(w.view()["open"]) == ["1a"]


@pytest.mark.parametrize("off", [{"opinion_model": None}, {"opinion_model": "first", "opinion_model_key": "qwen4-35b-s"}])
def test_switched_off_or_the_same_model_nobody_is_asked(w, off):
    config.update(**off)
    w.run()
    assert not w.asked() and not w.log[1:]


def test_a_model_that_is_gone_or_does_not_fit_is_told(w):
    config.update(opinion_model="gone")
    w.run()
    config.update(opinion_model="second")
    w.fit = "no"
    w.run()
    assert not w.asked()
    assert [k for k, _ in w.log if k.startswith("so_")] == ["so_missing", "so_no_fit"]


def test_a_failed_answer_and_a_stop_are_told(w):
    w.fail = True
    w.run()
    assert not w.view()["open"] and ("so_failed", {"n": 2}) in w.log and w.view()["none"]["A1"] == "failed"
    w.fail, w.stop_after = False, 3                                          # stopped while the first pupil is assessed
    w.api.second_opinion(w.aid)
    fn, args = w.jobs.pop()
    fn(w.report, *args)
    assert ("so_stopped", {"done": 0, "of": 2}) in w.log and w.unloaded[-1] == "second"


def test_the_assistant_knows_the_open_difference_and_the_words_of_the_window(w):
    w.run()
    from penpal import chat
    a = library.get_assignment(w.aid)
    cls = library.get_class(a["class_id"])
    told = chat._pupil_work(a, cls, w.ids[0], "S-01", "de")
    assert "[full] Folge genannt (first meint) – SECOND OPINION of another model, open: [missing] second meint" in told
    assert "'Übernehmen'" in chat.context(a, cls, "de", True) and "'Apply'" in chat.context(a, cls, "en", True)


def test_where_something_is_stands_in_every_question(w):
    """Asked for the output or the strictness, the AI invented a place (#279): the help is given, not looked up."""
    from penpal import chat
    a = library.get_assignment(w.aid)
    told = chat.context(a, library.get_class(a["class_id"]), "de", True)
    assert "5 Ausgeben & Drucken: Auswählen, dann „Ausgeben“ unten rechts: „Klassen-PDF“" in told \
        and "1 Arbeit & Kriterien: „Deine Vorgaben“ rechts: worauf es ankommt, „Strenge“" in told and "never guess" in told
