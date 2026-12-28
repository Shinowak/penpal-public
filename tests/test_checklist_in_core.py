"""Checklist points and the ✓/✗ lists are derived by the core only (#186): the window sends the status, the core sets
it, derives points and lists and stores them; the consistency preview comes from the core too."""
import pytest

from penpal import assess, library, ollama

PART = {"id": "A1", "title": "Aufgabe 1", "max": 4,
        "expectations": "• Kondome verhindern eine Schwangerschaft (1 P)\n• Kondome schützen vor HIV (3 P)"}


def _r(s1="full", s2="missing", points=None):
    checks = [{"expectation": "Kondome verhindern eine Schwangerschaft (1 P)", "status": s1, "ai_status": s1, "quote": "", "note": ""},
              {"expectation": "Kondome schützen vor HIV (3 P)", "status": s2, "ai_status": s2, "quote": "", "note": ""}]
    r = {"mode": "checklist", "checks": checks, "extra": "", "points": points, "ai_points": 1.0}
    return dict(r, points=assess.checklist_points(PART, checks) if points is None else points)


def test_setting_a_status_derives_points_and_lists():
    r = assess.set_check_status(PART, _r(), 1, "full")
    assert r["points"] == 4.0 and r["checks"][1]["status"] == "full"
    assert "Kondome schützen vor HIV (3 P)" in r["positives"] and not r["negatives"]


def test_a_partly_met_expectation_stands_once_with_its_own_mark():
    """Not under ✓ and again under ✗ (#303, the teacher's decision)."""
    from penpal import export
    before = _r()
    before["checks"][1]["note"] = "nur mit Beispiel"
    r = assess.set_check_status(PART, before, 1, "partial")
    assert r["positives"] == ["Kondome verhindern eine Schwangerschaft (1 P)"]
    assert r["negatives"] == ["½ Kondome schützen vor HIV (3 P) – nur mit Beispiel"]
    assert export._bullets(r["positives"], r["negatives"] + ["fehlt"]).split("\n") == [
        "✓ Kondome verhindern eine Schwangerschaft (1 P)", "½ Kondome schützen vor HIV (3 P) – nur mit Beispiel", "✗ fehlt"]
    assert assess.set_check_status(PART, _r(), 1, "partial")["negatives"] == ["½ Kondome schützen vor HIV (3 P)"]  # no note
    assert assess.marked(r) == [("✓", r["positives"]), ("½", ["Kondome schützen vor HIV (3 P) – nur mit Beispiel"])]


def test_the_saved_assessment_itself_is_not_changed():
    before = _r()
    assess.set_check_status(PART, before, 1, "full")
    assert before["checks"][1]["status"] == "missing"


def test_points_the_teacher_typed_are_reported_when_a_click_replaces_them():
    typed = _r(points=3.0)  # the checklist gives 1, the teacher typed 3
    new = assess.set_check_status(PART, typed, 0, "missing")
    assert assess.typed_points_replaced(PART, typed, new) == (3.0, 0.0)
    assert assess.typed_points_replaced(PART, _r(), assess.set_check_status(PART, _r(), 0, "missing")) is None


def test_the_preview_says_what_a_status_would_give():
    assert assess.points_if(PART, _r(), "Kondome schützen vor HIV (3 P)", "full") == 4.0
    assert assess.points_if(PART, _r(), "Kondome schützen vor HIV (3 P)", "na") == 4.0  # only the 1-P line counts, scaled to 4


@pytest.fixture
def w(sandbox, tmp_path):
    from PIL import Image
    from penpal.app import Api
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Lena Berg"])
    sid = c["students"][0]["id"]
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [PART]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    img = tmp_path / "p.jpg"
    Image.new("RGB", (100, 100), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    page.update(student_id=sid, text="Text", status="read")
    library.submission(a, sid).update(pages=[page["id"]], transcript="Text", assessment={"parts": {"A1": _r()}})
    library.save_assignment(a)
    api = Api()
    api._session.until = 1e12
    return api, a["id"], sid


def test_a_click_in_the_window_stores_what_the_core_derived(w):
    api, aid, sid = w
    res = api.set_check_status(aid, sid, "A1", 1, "partial")
    stored = library.get_assignment(aid)["submissions"][sid]["assessment"]["parts"]["A1"]
    assert stored["checks"][1]["status"] == "partial" and stored["points"] == 2.5
    assert not set(stored["positives"]) & set(stored["negatives"])
    assert res["replaced"] is None and res["a"]["submissions"][sid]["assessment"]["parts"]["A1"]["points"] == 2.5


def test_the_consistency_preview_comes_with_the_assignment(w):
    api, aid, sid = w
    with library.editing(aid) as a:
        a["consistency"] = {"flags": [{"part": "A1", "expectation": "Kondome schützen vor HIV (3 P)",
                                       "a": {"sid": sid, "status": "missing"}, "b": {"sid": sid, "status": "full"}}]}
    f = api.get_assignment(aid)["consistency"]["flags"][0]
    assert f["preview"][sid] == {"full": 4.0, "partial": 2.5, "missing": 1.0}


def test_points_nobody_typed_are_not_called_typed_after_the_maximum_changed():
    r = dict(_r(points=2.5), ai_points=2.5)  # the AI's own points, derived under another maximum
    assert assess.typed_points_replaced(PART, r, assess.set_check_status(PART, r, 1, "full")) is None


def test_public_mode_stores_the_lists_as_derived_even_if_a_note_holds_the_mask(w):
    api, aid, sid = w
    with library.editing(aid) as a:
        r = a["submissions"][sid]["assessment"]["parts"]["A1"]
        r["checks"][1].update(status="partial", note="▇▇▇ nennt HIV nicht")
        r.update(positives=["alt 1", "alt 2"], negatives=["alt 3", "alt 4"])
    assert api.set_pin("4711")["ok"]
    api._session.lock()
    assert not api._session.names_visible()
    api.set_check_status(aid, sid, "A1", 0, "missing")
    stored = library.get_assignment(aid)["submissions"][sid]["assessment"]["parts"]["A1"]
    want = assess.rederive(PART, stored)
    assert (stored["positives"], stored["negatives"]) == (want["positives"], want["negatives"])


def test_two_pupils_with_the_same_judgement_are_no_contradiction(monkeypatch):
    flag = {"reason": "x", "favor": "", "against": "", "middle": "", "recommend": "favor"}
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **k: {"flags": [flag | {"a": 1, "b": 2}, flag | {"a": 1, "b": 3}]})
    entries = [{"n": 1, "status": "full", "quote": "x"}, {"n": 2, "status": "full", "quote": "y"}, {"n": 3, "status": "missing", "quote": ""}]
    assert [(f["a"], f["b"]) for f in assess.consistency("m", "E", entries, "de")] == [(1, 3)]
