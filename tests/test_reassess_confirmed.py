"""'Klasse neu bewerten' with confirmed assessments included: every pupil assessed again needs the teacher's check
again – confirmed becomes a proposal, and the teacher's own grade stays but is to be checked once more (#151)."""
import pytest
from PIL import Image

from penpal import library

TPL = {"language": {"mark_errors": False},
       "blocks": [{"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "Content", "de": "Inhalt"},
                   "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10, "task": "Erkläre.", "expectations": "- Grund"},
                             {"id": "A2", "title": "Aufgabe 2", "max": 10, "task": "Nenne.", "expectations": "- Beispiel"}]}]}


@pytest.fixture
def klasse(sandbox, tmp_path, monkeypatch):
    from penpal import ollama, pipeline
    from penpal.app import Api
    c = library.create_class("S5", "history", "S5", "es-s4-6", ["Anna Berg", "Ben Kurz", "Cem Lind"])
    a = library.create_assignment(c["id"], "Klima", "", TPL)
    a["template"]["guidance"] = {"text": "Achte auf Fachbegriffe."}
    img = tmp_path / "p.jpg"
    Image.new("RGB", (300, 400), "white").save(img)
    for s in c["students"]:
        page = library.add_page(a, img, img.read_bytes())
        text = f"Das Klima ist warm. {s['id']}"
        page.update(student_id=s["id"], text=text, status="read", lines=[{"text": text, "box": [0, 0, 1, .1]}])
        library.submission(a, s["id"]).update(pages=[page["id"]], transcript=text, transcript_status="checked")
    library.save_assignment(a)

    def ai(model, messages, schema=None, **kw):
        return {"items": [{"n": 1, "status": "full", "quote": "warm", "note": ""}], "overall": "Gut.", "summary": "s",
                "points": [], "parts": []}
    monkeypatch.setattr(ollama, "chat_json", ai)
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    api = Api()
    monkeypatch.setattr(api, "has_guidance", lambda a: True)
    # the job runs at once, as the queue would run it
    monkeypatch.setattr(api._runner, "submit", lambda kind, label, fn, *args, **kw: fn(lambda **k: None, *args) or "job")
    api._runner.assess_students(lambda **k: None, a["id"], [s["id"] for s in c["students"]])   # first proposals
    return api, a["id"], [s["id"] for s in c["students"]]


def _confirm_all(aid, sids, edit=None):
    a = library.get_assignment(aid)
    for sid in sids:
        sub = a["submissions"][sid]
        for pid in (edit or {}).get(sid, []):
            sub["assessment"]["parts"][pid]["points"] = (sub["assessment"]["parts"][pid].get("ai_points") or 0) + 1
        sub["confirmed"] = True
    library.save_assignment(a)


@pytest.mark.parametrize("keep_edits", [True, False])
@pytest.mark.parametrize("edit", [None, "one part", "all parts"])
def test_reassessing_the_class_with_confirmed_ones_asks_for_the_teachers_check_again(klasse, keep_edits, edit):
    api, aid, sids = klasse
    edits = {None: None, "one part": {sids[0]: ["A1"]}, "all parts": {sids[0]: ["A1", "A2"]}}[edit]
    _confirm_all(aid, sids, edits)
    r = api.reassess_all(aid, include_confirmed=True, keep_edits=keep_edits)
    assert r == {"ok": True, "n": 3}
    a = library.get_assignment(aid)
    still = [sid for sid in sids if a["submissions"][sid].get("confirmed")]
    assert still == [], f"still confirmed after re-assessing: {still}"


@pytest.mark.parametrize("keep_edits", [True, False])
def test_the_window_refreshing_while_the_class_is_reassessed_does_not_keep_old_confirmations(klasse, monkeypatch, keep_edits):
    """The open window asks for the assignment again and again while PenPal works (status bar, list)."""
    from penpal import ollama
    api, aid, sids = klasse
    _confirm_all(aid, sids, {sids[0]: ["A1"]})
    real = ollama.chat_json

    def ai_with_window(*a, **kw):
        api.get_assignment(aid)                      # the window refreshes
        return real(*a, **kw)
    monkeypatch.setattr(ollama, "chat_json", ai_with_window)
    api.reassess_all(aid, include_confirmed=True, keep_edits=keep_edits)
    a = library.get_assignment(aid)
    assert [sid for sid in sids if a["submissions"][sid].get("confirmed")] == []


def test_a_pupil_with_the_teachers_own_grade_needs_the_check_again_after_reassessing(klasse):
    """Reported: Till was assessed again, the 'You ✓' in the pupil list stayed – Till had the teacher's own grade."""
    api, aid, sids = klasse
    _confirm_all(aid, sids)
    api.update_assessment(aid, sids[1], {"final_override": "7.5"})        # the teacher's own grade for one pupil
    api.reassess_all(aid, include_confirmed=True, keep_edits=True)
    got = api.get_assignment(aid)
    assert [sid for sid in sids if got["results"][sid]["steps"]["teacher"]] == []
    assert got["submissions"][sids[1]]["final_override"] == "7.5"              # the teacher's grade stays


def test_after_reassessing_confirming_or_a_new_own_grade_is_the_teachers_check(klasse):
    api, aid, sids = klasse
    _confirm_all(aid, sids)
    for sid in sids[:2]:
        api.update_assessment(aid, sid, {"final_override": "7.5"})
    api.reassess_all(aid, include_confirmed=True, keep_edits=True)
    api.update_assessment(aid, sids[0], {"confirmed": True})                   # looked at and confirmed
    got = api.update_assessment(aid, sids[1], {"final_override": "8.0"})      # a grade entered again
    assert [got["results"][sid]["steps"]["teacher"] for sid in sids] == [True, True, False]
    assert got["submissions"][sids[0]]["final_override"] == "7.5"


def test_undo_brings_back_the_checked_own_grade(klasse):
    """Undo after the re-assessment: the state before (own grade, checked) comes back – the window keeps UNDO_KEYS."""
    from penpal.app import Api
    api, aid, sids = klasse
    _confirm_all(aid, sids)
    api.update_assessment(aid, sids[0], {"confirmed": False, "final_override": "7.5"})   # the own grade alone is the check
    before = {k: library.get_assignment(aid)["submissions"][sids[0]].get(k) for k in Api.UNDO_KEYS}
    api.reassess_all(aid, include_confirmed=True, keep_edits=True)
    got = api.restore_assessment(aid, sids[0], before)
    assert got["results"][sids[0]]["steps"]["teacher"] is True


def test_a_first_impression_grade_stays_the_teachers_check_when_the_first_proposal_arrives(sandbox, tmp_path, monkeypatch, klasse):
    """Only a re-assessment asks again: the grade the teacher gave as first impression, before any proposal, stays ✓."""
    api, aid, sids = klasse
    a = library.get_assignment(aid)
    a["submissions"][sids[0]].update(assessment=None, confirmed=False)
    library.save_assignment(a)
    api.set_first_impression(aid, sids[0], "7.5", "")
    api.assess(aid, [sids[0]])
    assert api.get_assignment(aid)["results"][sids[0]]["steps"]["teacher"] is True


def test_a_grade_given_as_first_impression_after_reassessing_is_the_teachers_check(klasse):
    api, aid, sids = klasse
    _confirm_all(aid, sids)
    api.update_assessment(aid, sids[0], {"final_override": None})              # 'take the AI's grade'
    api.reassess_all(aid, include_confirmed=True, keep_edits=True)
    api.set_first_impression(aid, sids[0], "6.0", "")
    assert api.get_assignment(aid)["results"][sids[0]]["steps"]["teacher"] is True
