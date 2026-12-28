"""'Check consistency' compares the sessions of a class with the reasons of every judgement (#230, ADR 0017). Invented names."""
import pytest

from penpal import config, library, ollama, pipeline

FIRST = "Zyxa"


def check(status, note, exp="Grund genannt"):
    return {"expectation": exp, "status": status, "ai_status": status, "quote": f"{FIRST} meint warm" if status != "missing" else "", "note": note}


@pytest.fixture
def w(sandbox, monkeypatch):
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", [f"{FIRST} Quorbel", "Brimo Talvek", "Cemo Lind"])
    ids = [s["id"] for s in c["students"]]
    tpl = {"teacher_focus": "streng", "language": {"mark_errors": False}, "blocks": [
        {"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [
            {"id": "A1", "title": "Klima", "max": 4, "task": "Erkläre.", "expectations": "- Grund genannt\n- Folge genannt"},
            {"id": "A2", "title": "Urteil", "max": 10, "task": f"Beurteile {FIRST}s Karte.", "expectations": ""}]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    for sid, status, note, points in zip(ids, ("full", "missing", "full"), ("steht da", f"{FIRST} nennt den Grund klar", "steht da"), (8, 4, 8)):
        library.submission(a, sid).update(transcript="Text", free_text=True, assessment={"created": 1, "parts": {
            "A1": {"points": 2, "ai_points": 2, "checks": [check(status, note)]},
            "A2": {"points": points, "ai_points": 8, "positives": ["klares Urteil"], "negatives": [], "comment": "Gut."}}})
    a["submissions"][ids[0]]["confirmed"] = True
    library.save_assignment(a)
    config.update(model="fake", setup_done=True)
    sent = []

    def answer(model, messages, schema=None, **kw):
        q = messages[0]["content"]
        sent.append(q)
        if "CONTRADICT" in q:
            return {"flags": [{"n": 2, "reason": "Grund steht da."}] if "'missing'" in q and "| pupil" in q else []}
        return {"flags": [{"a": 1, "b": 2, "reason": "gleich", "favor": "x", "against": "y", "middle": "z", "recommend": "favor"}]}
    monkeypatch.setattr(ollama, "chat_json", answer)
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    api = Api()
    api._session.until = 1e12
    events = []
    x = type("W", (), {"api": api, "aid": a["id"], "ids": ids, "sent": sent, "events": events})()
    x.run = lambda: pipeline.Runner(lambda e: None).check_consistency(lambda **kw: events.append(kw), x.aid)
    x.flags = lambda: api.get_assignment(x.aid)["consistency"]["flags"]
    x.part = lambda i, p: library.get_assignment(x.aid)["submissions"][ids[i]]["assessment"]["parts"][p]
    return x


def test_the_request_holds_reasons_and_who_judged_and_no_name(w):
    before = [w.part(i, p) for i in range(3) for p in ("A1", "A2")]
    w.run()
    pair = next(q for q in w.sent if "Expectation in a marking scheme" in q)
    assert "reason: ▇▇▇ nennt den Grund klar (AI)" in pair and "(AI, confirmed by the teacher)" in pair
    points = next(q for q in w.sent if "points given" in q)
    assert "2. [4 of 10] – reason: ✓ klares Urteil Gut. (changed by the teacher)" in points and "Beurteile ▇▇▇ Karte" in points
    assert FIRST not in str(w.sent)
    assert [w.part(i, p) for i in range(3) for p in ("A1", "A2")] == before               # nothing changed by the check


def test_the_three_kinds_of_findings_are_shown_with_their_reasons(w):
    w.run()
    pair, points, reason = w.flags()
    assert (pair["a"]["note"], pair["b"]["note"]) == ("steht da", "▇▇▇ nennt den Grund klar")
    assert (points["kind"], points["a"]["points"], points["b"]["points"]) == ("points", 8, 4)
    assert (reason["kind"], reason["a"]["sid"], reason["a"]["status"], reason.get("b")) == ("reason", w.ids[1], "missing", None)


def test_points_are_adjusted_by_the_teachers_decision_and_a_contradiction_is_left(w):
    w.run()
    assert w.api.resolve_consistency(w.aid, 1, "b", True)["reopened"] == 1                # the confirmed one is a proposal again
    assert [w.part(i, "A2")["points"] for i in range(3)] == [4, 4, 8]
    w.api.resolve_consistency(w.aid, 2, "keep")
    assert w.flags()[2]["resolved"] == "keep" and w.part(1, "A1")["checks"][0]["status"] == "missing"


def test_a_case_says_when_a_submission_changed_since_the_check(w):
    w.run()
    assert not any(f.get("outdated") for f in w.flags())
    w.api.save_transcript(w.aid, w.ids[1], "Ganz neuer Text", False)
    assert [bool(f.get("outdated")) for f in w.flags()] == [True, True, True]
    w.api.update_assessment(w.aid, w.ids[1], {"parts": {"A2": {"points": 8}}})
    assert w.flags()[1]["closed"] == "equal"


def test_a_stopped_check_says_how_far_it_came(w, monkeypatch):
    monkeypatch.setattr(pipeline.Runner, "cancelled", lambda self: len(w.sent) >= 2)
    w.run()
    assert library.get_assignment(w.aid)["consistency"]["stopped"] == [1, 4]
    assert (w.events[-1]["done"], w.events[-1]["of"]) == (1, 4)
