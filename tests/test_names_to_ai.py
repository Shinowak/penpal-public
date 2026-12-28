"""The teacher's own words reach the AI without names (#59): the first impression's note and the guidance for the
test go one way to the AI and are masked there – in assessing, the overall feedback, the comparison with the first
impression and working out the tasks. Stored they stay as the teacher wrote them. A probe AI records every request."""
import json

import pytest
from PIL import Image

from penpal import library

FIRST, LAST = "Zyxa", "Quorbel"          # invented, so they cannot occur by chance
NOTE = f"{FIRST} hat sich verbessert, aber {LAST} vergisst die Quelle."
FOCUS = f"Bei {FIRST} {LAST} besonders auf die Quellenarbeit achten."


def _leaks(sent) -> list[str]:
    s = json.dumps(sent, ensure_ascii=False).lower()
    return [p for p in (FIRST, LAST) if p.lower() in s]


@pytest.fixture
def world(sandbox, tmp_path, monkeypatch):
    from penpal import ollama, pipeline
    c = library.create_class("S5", "history", "S5", "es-s4-6", [f"{FIRST} {LAST}", "Brimo Talvek"])
    sid = c["students"][0]["id"]
    tpl = {"teacher_focus": FOCUS, "language": {"mark_errors": False},
           "blocks": [{"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "Content", "de": "Inhalt"},
                       "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10, "task": "Erkläre.", "expectations": "- Grund"}]}]}
    a = library.create_assignment(c["id"], "Klima", "", tpl)
    img = tmp_path / "p.jpg"
    Image.new("RGB", (300, 400), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    text = "Das Klima ist warm."
    page.update(student_id=sid, text=text, status="read", lines=[{"text": text, "box": [0, 0, 1, .1]}])
    library.submission(a, sid).update(pages=[page["id"]], transcript=text, teacher_first={"grade": "6.0", "note": NOTE})
    library.save_assignment(a)
    sent = []

    def probe(model, messages, schema=None, **kw):
        sent.append([m.get("content", "") for m in messages])
        return {"items": [{"n": 1, "status": "full", "quote": "warm", "note": ""},
                          {"n": 2, "status": "full", "quote": "warm", "note": ""}], "overall": "Gut.", "summary": "s",
                "points": [], "parts": []}
    monkeypatch.setattr(ollama, "chat_json", probe)
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    return {"aid": a["id"], "sid": sid, "sent": sent, "runner": pipeline.Runner(lambda e: None)}


def _arrives(sent, text: str) -> bool:
    """The teacher's words reach the AI – masked, not left out."""
    return text in json.dumps(sent, ensure_ascii=False)


def test_assessing_with_a_named_note_and_guidance_sends_no_name(world):
    world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    assert len(world["sent"]) >= 3, "checklist, overall feedback and comparison were asked"
    assert _leaks(world["sent"]) == []
    assert _arrives(world["sent"], "▇▇▇ hat sich verbessert") and _arrives(world["sent"], "besonders auf die Quellenarbeit")
    sub = library.get_assignment(world["aid"])["submissions"][world["sid"]]
    assert sub["teacher_first"]["note"] == NOTE                                   # kept as written
    assert library.get_assignment(world["aid"])["template"]["teacher_focus"] == FOCUS
    assert sub["assessment"]["deviation"]["for"] == ["6.0", NOTE]                 # the teacher reads her own words


def test_the_comparison_entered_afterwards_sends_no_name_and_is_kept(world):
    world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    with library.editing(world["aid"]) as a:
        library.submission(a, world["sid"])["teacher_first"] = {"grade": "5.0", "note": NOTE + " Neu."}
    world["sent"].clear()
    world["runner"].explain_deviation(lambda **kw: None, world["aid"], world["sid"])
    assert world["sent"] and _leaks(world["sent"]) == []
    dev = library.get_assignment(world["aid"])["submissions"][world["sid"]]["assessment"]["deviation"]
    assert dev["for"] == ["5.0", NOTE + " Neu."]                                  # saved, with the note as written


def test_working_out_the_tasks_sends_no_name_from_the_guidance(world):
    with library.editing(world["aid"]) as a:
        a["template"]["blocks"][0]["parts"] = [{"id": "A1", "title": "Aufgabe 1", "max": 10}]   # no task known yet
    world["runner"].quickcheck(lambda **kw: None, world["aid"], [])
    assert world["sent"] and _leaks(world["sent"]) == []


def test_a_first_impression_entered_while_assessing_sends_no_name(world):
    """The teacher types the first impression while the AI is at work: the comparison made for it is masked too."""
    from penpal import ollama
    probe = ollama.chat_json
    with library.editing(world["aid"]) as a:
        library.submission(a, world["sid"]).pop("teacher_first")

    def typing_meanwhile(model, messages, schema=None, **kw):
        a = library.get_assignment(world["aid"])
        if not a["submissions"][world["sid"]].get("teacher_first"):
            with library.editing(world["aid"]) as a:
                library.submission(a, world["sid"])["teacher_first"] = {"grade": "6.0", "note": NOTE}
        return probe(model, messages, schema, **kw)
    ollama.chat_json = typing_meanwhile
    try:
        world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    finally:
        ollama.chat_json = probe
    dev = library.get_assignment(world["aid"])["submissions"][world["sid"]]["assessment"]["deviation"]
    assert dev["for"] == ["6.0", NOTE]
    assert _leaks(world["sent"]) == [] and _arrives(world["sent"], "▇▇▇ hat sich verbessert")


def test_feedback_blocks_and_the_scheme_draft_send_no_name_from_the_guidance(world):
    world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    with library.editing(world["aid"]) as a:
        a["template"]["sheet"] = [{"id": "goal", "on": True, "w": "full"}]   # a block written by the AI
    world["sent"].clear()
    world["runner"].write_feedback_blocks(lambda **kw: None, world["aid"])
    world["runner"].draft_scheme(lambda **kw: None, world["aid"], True)
    assert len(world["sent"]) >= 2, "feedback block and scheme draft were asked"
    assert _leaks(world["sent"]) == [] and _arrives(world["sent"], "besonders auf die Quellenarbeit")


def test_an_own_rule_with_a_name_of_any_class_sends_no_name(world):
    """A rule applies to every class: the name of a pupil in another class is hidden as well (#242)."""
    from penpal import learning
    library.create_class("S6", "history", "S6", "es-s4-6", ["Vuxo Lerbin"])
    for area in learning.AREAS:
        learning.save_rule({"text": f"Bei {FIRST} und Vuxo kurze Sätze schreiben.", "area": area})
    world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    assert _arrives(world["sent"], "Bei ▇▇▇ und ▇▇▇ kurze Sätze")
    assert _leaks(world["sent"]) == [] and "Vuxo" not in str(world["sent"])
    assert FIRST in learning.rules()[0]["text"]                                    # kept as written


def test_learning_sends_no_name_from_an_own_rule(world):
    from penpal import learning
    learning.save_rule({"text": f"Bei {FIRST} kurze Sätze schreiben.", "area": "feedback"})
    learning.note(library.get_class(library.get_assignment(world["aid"])["class_id"]), {"area": "feedback", "kind": "x", "ai": "a", "teacher": "b"})
    world["runner"].learn(lambda **kw: None)
    assert world["sent"] and _leaks(world["sent"]) == []


def test_own_strengths_with_a_name_send_no_name(world):
    """What the teacher typed at ✓ and ✗ goes along to the comparison, the feedback blocks and the overall feedback (#242)."""
    run, aid, sid = world["runner"], world["aid"], world["sid"]
    run.assess_students(lambda **kw: None, aid, [sid])
    with library.editing(aid) as a:
        r = library.submission(a, sid)["assessment"]["parts"]["A1"]
        r.update(positives=[f"{FIRST} nennt den Grund"], negatives=[f"{LAST} vergisst die Quelle"])
        a["template"]["sheet"] = [{"id": "goal", "on": True, "w": "full"}]
        a["template"]["blocks"][0]["parts"].append({"id": "A2", "key": "A2", "title": "Aufgabe 2", "max": 5, "task": "Nenne.", "expectations": "- Zahl"})
    for go in (lambda: run.explain_deviation(lambda **kw: None, aid, sid), lambda: run.write_feedback_blocks(lambda **kw: None, aid),
               lambda: run.assess_students(lambda **kw: None, aid, [sid], {sid: ["A2"]})):
        world["sent"].clear()
        go()
        assert _arrives(world["sent"], "▇▇▇ nennt den Grund") and _leaks(world["sent"]) == []
    assert library.get_assignment(aid)["submissions"][sid]["assessment"]["parts"]["A1"]["positives"] == [f"{FIRST} nennt den Grund"]


def test_a_name_in_a_task_is_hidden_from_the_ai_and_kept_in_the_result(world):
    """The teacher names a pupil in the task and its expectations (#260): the AI reads ▇▇▇, the teacher their own words."""
    with library.editing(world["aid"]) as a:
        a["template"]["blocks"][0]["parts"][0].update(title=f"Text von {FIRST}", task=f"Erkläre {FIRST}s Karte.",
                                                      expectations=f"- Fehler von {LAST} gefunden\n- Grund")
    world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    assert _leaks(world["sent"]) == [] and _arrives(world["sent"], "Fehler von ▇▇▇ gefunden")
    ass = library.get_assignment(world["aid"])["submissions"][world["sid"]]["assessment"]
    assert ass["parts"]["A1"]["checks"][0]["expectation"] == f"Fehler von {LAST} gefunden"
    with library.editing(world["aid"]) as a:   # an open question goes another way
        a["template"]["blocks"][0]["parts"][0]["expectations"] = f"Was {FIRST} meint"
    world["sent"].clear()
    world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    world["runner"].draft_scheme(lambda **kw: None, world["aid"], True)
    assert world["sent"] and _leaks(world["sent"]) == []
