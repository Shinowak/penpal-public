"""Checklist assessment: guards that do not depend on the AI being right."""
from penpal import assess, ollama

PART = {"id": "A3", "title": "Aufgabe 3", "max": 4, "task": "Definiere: Mitose, Stammzelle",
        "expectations": "Mitose: Zellkernteilung mit vorheriger DNA-Verdopplung\nStammzelle: unspezialisierte und teilungsfähige Zelle"}
TEXT = "Aufgabe 3\nMitose:\n\nStammzelle:\nEine Stammzelle ist eine Zelle die noch teilfähig ist."


def _fake(items):
    return lambda *a, **kw: {"items": items, "extra": "", "comment": "ok"}


def test_a_heading_alone_is_no_evidence(monkeypatch):
    # what the 9B model did in our test: empty answer, the printed heading quoted, still "partial"
    monkeypatch.setattr(ollama, "chat_json", _fake([
        {"n": 1, "status": "partial", "quote": "Mitose:", "note": "Begriff wurde nicht definiert"},
        {"n": 2, "status": "partial", "quote": "eine Zelle die noch teilfähig ist", "note": "teilungsfähig ja"}]))
    r = assess.assess_part("m", PART, assess.Context(TEXT, "", [], "de", "du"))
    assert [c["status"] for c in r["checks"]] == ["missing", "partial"]
    assert r["points"] == 1.0
    assert "Überschrift" in r["checks"][0]["note"]


def test_a_real_answer_after_the_heading_counts(monkeypatch):
    text = "Mitose: Zellkernteilung, vorher wird die DNA verdoppelt.\nStammzelle:"
    monkeypatch.setattr(ollama, "chat_json", _fake([
        {"n": 1, "status": "full", "quote": "Mitose: Zellkernteilung, vorher wird die DNA verdoppelt", "note": ""},
        {"n": 2, "status": "missing", "quote": "", "note": ""}]))
    r = assess.assess_part("m", PART, assess.Context(text, "", [], "de", "du"))
    assert [c["status"] for c in r["checks"]] == ["full", "missing"]


def test_feedback_blocks_are_asked_for_and_read_back(monkeypatch):
    from penpal import assess, feedback_blocks, ollama
    seen = {}

    def fake(model, messages, schema, **kw):
        seen["schema"], seen["prompt"] = schema, messages[-1]["content"]
        return {"overall": "Gut.", "strengths": ["a"], "development": ["b"], "language": {},
                "goal": " Mehr Fachbegriffe. ", "stars_wish": {"stars": ["x", "y", ""], "wish": "z"}}
    monkeypatch.setattr(ollama, "chat_json", fake)
    fb = assess.overall_feedback("m", "Text", {}, [], {"blocks": []}, "de", "du", blocks=["goal", "stars_wish"])
    assert "goal" in seen["schema"]["properties"] and "stars_wish:" in seen["prompt"]
    assert fb["goal"] == "Mehr Fachbegriffe." and fb["stars_wish"] == {"stars": ["x", "y"], "wish": "z"}
    assert feedback_blocks.ai_blocks([{"id": "goal", "on": True}, {"id": "traffic", "on": True}, {"id": "question", "on": False}]) == ["goal"]
