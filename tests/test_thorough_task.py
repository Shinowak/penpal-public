"""A task marked 'gründlich' (thorough) is assessed at the high thinking level even with a checklist (#163)."""
from penpal import assess, ollama

PART = {"id": "A1", "title": "Aufgabe 1", "max": 4, "task": "Erkläre",
        "expectations": "• Kondome verhindern eine Schwangerschaft\n• Kondome schützen vor HIV"}


def _think(monkeypatch, part):
    seen = {}

    def chat_json(model, messages, schema, think=None, **kw):
        seen["think"] = think
        return {"items": [{"n": 1, "status": "full", "quote": "", "note": ""}], "extra": "", "comment": "",
                "points_reason": ""}
    monkeypatch.setattr(ollama, "chat_json", chat_json)
    assess.assess_part("m", part, assess.Context("Text", "", [], "de", "du"))
    return seen["think"]


def test_a_thorough_checklist_task_thinks_at_high(monkeypatch):
    assert _think(monkeypatch, dict(PART, thorough=True)) == "high"


def test_other_checklist_tasks_think_at_medium(monkeypatch):
    assert _think(monkeypatch, PART) == "medium"


def test_marking_a_task_thorough_makes_only_that_task_out_of_date():
    tpl = {"blocks": [{"kind": "parts", "parts": [dict(PART), dict(PART, id="A2")]}]}
    before = {"basis": assess.basis(tpl)}
    tpl["blocks"][0]["parts"][0]["thorough"] = True
    stale = assess.stale_parts(tpl, before)
    assert stale["parts"] == ["A1"] and not stale["all"]
