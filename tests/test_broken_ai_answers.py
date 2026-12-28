"""Broken answers of the AI are reported, never silently turned into points (#27). Only the AI engine itself is replaced, by
a small server on this computer that answers like Ollama; everything else is real."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from penpal import library, ollama, photos, pipeline

CHECK = "• Zellkern steuert die Zelle\n• Membran schützt die Zelle"
OVERALL = {"overall": "gut", "strengths": [], "development": [], "language": {}}
GOOD = {"items": [{"n": 1, "quote": "", "note": "", "status": "full", "points": 2}, {"n": 2, "quote": "", "note": "", "status": "full", "points": 2}],
        "extra": "", "points_reason": "", "comment": "c"}
OPEN = {"positives": ["g"], "negatives": [], "evidence": [], "points_reason": "", "points": 3, "comment": "c"}


@pytest.fixture
def ai(monkeypatch):
    """ai.task = what the AI answers about the task: an object, or a raw text (cut off, nonsense); ai.cut = the
    connection ends before the answer is complete."""
    class Engine:
        task, cut, asked = GOOD, False, 0
    e = Engine()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            props = (body.get("format") or {}).get("properties", {})
            about_task = "items" in props or "positives" in props
            e.asked += about_task
            answer = e.task if about_task else OVERALL
            text = answer if isinstance(answer, str) else json.dumps(answer)
            self.send_response(200)
            self.end_headers()
            for i in range(0, len(text), 40):
                self.wfile.write(json.dumps({"message": {"content": text[i:i + 40]}, "done": False}).encode() + b"\n")
            if not (about_task and e.cut):
                self.wfile.write(json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"}).encode() + b"\n")
    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    monkeypatch.setattr(ollama, "OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    yield e
    server.shutdown()


@pytest.fixture
def assess_one(sandbox, tmp_path, monkeypatch, ai):
    """assess_one(expectations) → (the task's result or None, what the teacher is told, the error of the job or None)"""
    said = []
    monkeypatch.setattr(ollama, "_trace", lambda ev: said.append(ev["key"]) if ev.get("ev") == "note" else None)
    monkeypatch.setattr(photos, "for_ai", lambda *a, **k: "")
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Eins"])
    sid = c["students"][0]["id"]

    def run(expectations, maximum=4):
        a = library.create_assignment(c["id"], "KA", "", {"teacher_focus": "streng", "language": {"mark_errors": False}, "image_analysis": False,
                                      "blocks": [{"id": "b", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [
                                          {"id": "A1", "title": "", "max": maximum, "task": "t", "expectations": expectations}]}]})
        img = tmp_path / "p.png"
        Image.new("RGB", (60, 60), "white").save(img)
        p = library.add_page(a, img, img.read_bytes())
        p.update(student_id=sid, text="eins zwei", status="read")
        library.submission(a, sid).update(pages=[p["id"]], transcript="eins zwei")
        library.save_assignment(a)
        err = None
        try:
            pipeline.Runner(lambda e: None).assess_students(lambda **k: None, a["id"], [sid])
        except ollama.OllamaError as e:
            err = e.key
        ass = library.get_assignment(a["id"])["submissions"][sid].get("assessment") or {}
        return (ass.get("parts") or {}).get("A1"), said, err
    return run


def test_a_complete_answer_gives_points_and_no_warning(ai, assess_one):
    r, said, err = assess_one(CHECK)
    assert r["points"] == 4 and not said and err is None


NO_JSON = {"nonsense": "Der Schüler war gut.", "cut off": json.dumps(GOOD)[:60], "empty": "", "a list": "[1, 2]", "a number": "3"}


@pytest.mark.parametrize("answer", NO_JSON.values(), ids=NO_JSON)
@pytest.mark.parametrize("expectations", [CHECK, ""], ids=["checklist", "open"])
def test_an_unreadable_answer_ends_in_an_error_not_in_points(ai, assess_one, answer, expectations):
    ai.task = answer
    r, said, err = assess_one(expectations)
    assert r is None and err == "err_ollama"


INCOMPLETE = {
    "checklist without items": (CHECK, GOOD | {"items": []}),
    "checklist with one expectation left out": (CHECK, GOOD | {"items": GOOD["items"][:1]}),
    "checklist with numbers that do not exist": (CHECK, GOOD | {"items": [dict(i, n=i["n"] + 7) for i in GOOD["items"]]}),
    "checklist with a status that does not exist": (CHECK, GOOD | {"items": [GOOD["items"][0], dict(GOOD["items"][1], status="super")]}),
    "checklist without its field": (CHECK, {"comment": "c"}),
    "checklist judging an expectation twice, differently": (CHECK, GOOD | {"items": [*GOOD["items"], dict(GOOD["items"][0], status="missing")]}),
    "open with true instead of points": ("", OPEN | {"points": True}),
    "open without points": ("", {k: v for k, v in OPEN.items() if k != "points"}),
    "open with points as words": ("", OPEN | {"points": "viele"}),
    "open with points that are no number": ("", OPEN | {"points": None}),
}


@pytest.mark.parametrize("expectations, answer", INCOMPLETE.values(), ids=INCOMPLETE)
def test_an_incomplete_answer_gives_no_points_and_the_teacher_is_told(ai, assess_one, expectations, answer):
    ai.task = answer
    r, said, err = assess_one(expectations)
    assert err is None and r["points"] is None and r["ai_points"] is None and "nt_incomplete" in said


def test_an_answer_whose_connection_broke_off_is_not_used(ai, assess_one):
    ai.task, ai.cut = json.dumps(GOOD)[:-1], True
    r, said, err = assess_one(CHECK)
    assert r is None and err == "err_ollama"


def test_nothing_later_turns_an_incomplete_checklist_into_points(ai, assess_one):
    """A new maximum, a comparison of the class or the teacher's standard must not take unjudged lines for missing ones."""
    from penpal import assess
    ai.task = GOOD | {"items": GOOD["items"][:1]}
    r, _, _ = assess_one(CHECK)
    part = {"id": "A1", "max": 6, "expectations": CHECK}
    assert assess.rescore(part, r)["points"] is None and assess.rescore(part, r)["ai_points"] is None
    works = {"submissions": {s: {"confirmed": True, "assessment": {"parts": {"A1": r}}} for s in ("s1", "s2")}}
    assert assess.teacher_examples(works, "A1", "s3", []) == []


def test_what_the_ai_did_say_about_an_open_question_stays(ai, assess_one):
    ai.task = {k: v for k, v in OPEN.items() if k != "points"}
    r, _, _ = assess_one("")
    assert r["positives"] == ["g"] and r["comment"] == "c" and r["points"] is None


def _language(answer, labels=None):
    from penpal import assess
    block = {"id": "l", "kind": "grades", "name": {"de": "Sprache"}, "parts": [{"id": "V", "title": "Wortschatz"}, {"id": "G", "title": "Grammatik"}]}
    return assess.assess_language_scored("fake", block, "Text", [], None, "0–15", 0, 15, "de", "du", labels=labels)


@pytest.mark.parametrize("labels, grade", [(None, 11), (["1", "2", "3"], "2")], ids=["numbers", "grades"])
def test_a_language_category_the_ai_left_out_stays_open(monkeypatch, labels, grade):
    said = []
    monkeypatch.setattr(ollama, "notice", lambda key, **p: said.append((key, p["part"])))
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **k: {"categories": [{"id": "V", "grade": grade, "comment": "ok"}]})
    r = _language(None, labels)
    assert r["V"]["grade"] == grade and r["G"]["grade"] is None and r["G"]["ai_grade"] is None and said == [("nt_incomplete", "Grammatik")]


def test_an_answer_without_the_list_of_errors_does_not_mean_there_are_none(monkeypatch):
    from penpal import assess
    said = []
    monkeypatch.setattr(ollama, "notice", lambda key, **p: said.append(key))
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **k: {})
    assert assess.language_errors("fake", "eins zwei", None, "biology", "de") == [] and said == ["nt_errors_incomplete"]


def test_a_cut_off_list_is_an_unreadable_answer_not_a_crash(monkeypatch):
    monkeypatch.setattr(ollama, "chat", lambda *a, **k: ('[[1], [2], [3', {}))
    with pytest.raises(ollama.OllamaError):
        ollama.chat_json("fake", [], {}, salvage=True)


# ------------------------------------------------------------------ tasks without points (#269)

@pytest.mark.parametrize("points", [400, -5])
def test_points_the_task_cannot_have_are_said_as_such(ai, assess_one, points):
    ai.task = OPEN | {"points": points}
    r, said, err = assess_one("")
    assert err is None and r["points"] is None and r["ai_points"] is None and r["positives"] == ["g"]
    assert "nt_points_outside" in said and "nt_incomplete" not in said


@pytest.mark.parametrize("expectations, answer", [(CHECK, GOOD), ("", OPEN)], ids=["checklist", "open"])
def test_a_task_without_a_maximum_is_judged_without_points_and_the_reason_is_true(ai, assess_one, expectations, answer):
    ai.task = answer
    r, said, err = assess_one(expectations, 0)
    assert err is None and r["points"] is None and r["ai_points"] is None and not r.get("incomplete")
    assert r["positives"] and r["comment"] == "c" and "Höchstpunkte" in r["points_reason"]
    assert said == ["nt_no_maximum"]


def test_a_maximum_entered_later_gives_the_points_of_the_ticks(ai, assess_one):
    from penpal import assess
    r, _, _ = assess_one(CHECK, 0)
    new = assess.rescore({"id": "A1", "max": 6, "expectations": CHECK}, r)
    assert (new["points"], new["ai_points"]) == (6, 6)


def test_a_task_without_a_maximum_leaves_the_grade_of_the_others_final():
    from penpal import grading, scales
    part = lambda i, m: {"id": i, "title": "", "max": m, "task": "t", "expectations": ""}  # noqa: E731
    tpl = {"blocks": [{"id": "b", "kind": "parts", "weight": 100, "parts": [part("A1", 4), part("A2", 0)]}]}
    out = grading.compute(tpl, {"parts": {"A1": {"points": 4}, "A2": {"points": None}}}, scales.get("de-1-6", None))
    assert out["final"]["percent"] == 100 and not out["final"].get("missing")
