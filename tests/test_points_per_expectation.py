"""Points per expectation from the marking scheme count (#156): '(3 P)' weighs three times '(1 P)'."""
from penpal import assess, ollama

PART = {"id": "A1", "title": "Aufgabe 1", "max": 4, "task": "Erkläre",
        "expectations": "• Kondome verhindern eine Schwangerschaft (1 P)\n• Kondome schützen vor HIV und anderen Infektionen (3 P)"}
TEXT = "Kondome schützen vor HIV und anderen Infektionen."


def _assess(monkeypatch, part, statuses):
    items = [{"n": i + 1, "status": s, "quote": TEXT if s != "missing" else "", "note": ""} for i, s in enumerate(statuses)]
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **kw: {"items": items, "extra": "", "comment": "ok"})
    return assess.assess_part("m", part, assess.Context(TEXT, "", [], "de", "du"))


def test_the_points_of_a_line_count(monkeypatch):
    r = _assess(monkeypatch, PART, ["missing", "full"])
    assert r["points"] == 3.0  # equal shares gave 2


def test_partial_gives_half_the_points_of_its_line(monkeypatch):
    r = _assess(monkeypatch, PART, ["full", "partial"])
    assert r["points"] == 2.5


def test_lines_without_points_share_what_is_left(monkeypatch):
    part = dict(PART, max=6, expectations="• Zellkern: Steuerzentrale (2 BE)\n• Mitochondrium: Energie\n• Zellmembran: Kontrolle")
    r = _assess(monkeypatch, part, ["missing", "full", "full"])
    assert r["points"] == 4.0  # 2 + 2 of 6


def test_without_any_points_every_line_weighs_the_same(monkeypatch):
    part = dict(PART, expectations="• Kondome verhindern eine Schwangerschaft\n• Kondome schützen vor HIV")
    r = _assess(monkeypatch, part, ["missing", "full"])
    assert r["points"] == 2.0


def test_stated_points_above_the_maximum_are_scaled_to_it(monkeypatch):
    part = dict(PART, max=2)  # 1 P + 3 P stated, the task is worth 2
    r = _assess(monkeypatch, part, ["missing", "full"])
    assert r["points"] == 1.5


def test_a_changed_status_and_a_changed_maximum_use_the_same_points(monkeypatch):
    r = _assess(monkeypatch, PART, ["full", "missing"])
    assert r["points"] == 1.0
    r["checks"][1]["status"] = "full"
    r["checks"][0]["status"] = "missing"
    assert assess.rederive(PART, r)["points"] == 3.0
    assert assess.rescore(dict(PART, max=8), assess.rederive(PART, r))["points"] == 6.0


def test_points_as_a_number_of_aspects_are_no_points_of_the_line(monkeypatch):
    assert assess.expectation_points("Nennt 3 Punkte, die für Kondome sprechen") is None
    assert assess.expectation_points("Zellkern richtig zugeordnet 2 BE") == 2.0
    assert assess.expectation_points("Regel 1 T = 2 P eingehalten") is None


def test_when_the_stated_points_make_the_maximum_a_line_without_points_gives_none(monkeypatch):
    part = dict(PART, max=4, expectations="• Kondome verhindern eine Schwangerschaft (4 P)\n• Nicht gewertet: Aufpassen")
    r = _assess(monkeypatch, part, ["full", "missing"])
    assert r["points"] == 4.0


def test_the_teacher_is_told_when_the_points_of_the_lines_do_not_add_up_to_the_maximum(monkeypatch):
    told = []
    monkeypatch.setattr(ollama, "notice", lambda key, **p: told.append((key, p)))
    _assess(monkeypatch, dict(PART, max=2), ["missing", "full"])
    assert told == [("nt_points_scaled", {"part": "A1", "sum": 4.0, "max": 2})]
    told.clear()
    _assess(monkeypatch, PART, ["missing", "full"])  # 1 P + 3 P = 4 = max
    assert told == []
