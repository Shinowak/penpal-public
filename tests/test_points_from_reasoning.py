"""Points follow the AI's reasoning (#173): its notes per expectation and its strengths/weaknesses come first, the
points last, with a one-line reason the teacher sees. 'partial' is weighed by the AI within the line's points."""
from penpal import assess, ollama

PART = {"id": "A1", "title": "Aufgabe 1", "max": 4, "task": "Erkläre",
        "expectations": "• Kondome verhindern eine Schwangerschaft (1 P)\n• Kondome schützen vor HIV und anderen Infektionen (3 P)"}
TEXT = "Kondome schützen vor HIV."


def _fake(monkeypatch, answer):
    seen = {}

    def chat_json(model, messages, schema, **kw):
        seen["schema"], seen["prompt"] = schema, messages[-1]["content"]
        return answer
    monkeypatch.setattr(ollama, "chat_json", chat_json)
    return seen


def _check(monkeypatch, items, reason="Folge nur angedeutet → 2 von 3"):
    return _fake(monkeypatch, {"items": items, "extra": "", "comment": "ok", "points_reason": reason})


def test_partial_gets_the_points_the_ai_weighed_for_the_line(monkeypatch):
    _check(monkeypatch, [{"n": 1, "status": "missing", "quote": "", "note": "fehlt"},
                         {"n": 2, "status": "partial", "quote": TEXT, "note": "nur HIV", "points": 2}])
    r = assess.assess_part("m", PART, assess.Context(TEXT, "", [], "de", "du"))
    assert r["points"] == 2.0  # 2 of the line's 3, not the half (1.5)
    assert r["points_reason"] == "Folge nur angedeutet → 2 von 3"


def test_partial_with_one_point_of_three(monkeypatch):
    _check(monkeypatch, [{"n": 1, "status": "full", "quote": TEXT, "note": ""},
                         {"n": 2, "status": "partial", "quote": TEXT, "note": "nur HIV", "points": 1}])
    assert assess.assess_part("m", PART, assess.Context(TEXT, "", [], "de", "du"))["points"] == 2.0  # 1 + 1


def test_full_and_missing_keep_their_points_whatever_the_ai_wrote(monkeypatch):
    _check(monkeypatch, [{"n": 1, "status": "full", "quote": TEXT, "note": "", "points": 0},
                         {"n": 2, "status": "missing", "quote": "", "note": "", "points": 3}])
    assert assess.assess_part("m", PART, assess.Context(TEXT, "", [], "de", "du"))["points"] == 1.0


def test_partial_points_outside_the_line_fall_back_to_half(monkeypatch):
    for bad in (0, 3, 7, None, "viel"):
        _check(monkeypatch, [{"n": 1, "status": "missing", "quote": "", "note": ""},
                             {"n": 2, "status": "partial", "quote": TEXT, "note": "", "points": bad}])
        assert assess.assess_part("m", PART, assess.Context(TEXT, "", [], "de", "du"))["points"] == 1.5, bad


def test_the_prompt_names_each_lines_points_and_the_schema_puts_points_after_the_note(monkeypatch):
    seen = _check(monkeypatch, [{"n": 1, "status": "full", "quote": TEXT, "note": ""},
                                {"n": 2, "status": "full", "quote": TEXT, "note": ""}])
    assess.assess_part("m", PART, assess.Context(TEXT, "", [], "de", "du"))
    assert "[1 P]" in seen["prompt"] and "[3 P]" in seen["prompt"]
    order = list(seen["schema"]["properties"]["items"]["items"]["properties"])
    assert order.index("note") < order.index("status") < order.index("points")
    top = list(seen["schema"]["properties"])
    assert top.index("items") < top.index("points_reason")


def test_a_teacher_who_changes_the_status_gets_the_usual_points(monkeypatch):
    _check(monkeypatch, [{"n": 1, "status": "missing", "quote": "", "note": ""},
                         {"n": 2, "status": "partial", "quote": TEXT, "note": "", "points": 1}])
    r = assess.assess_part("m", PART, assess.Context(TEXT, "", [], "de", "du"))
    assert r["points"] == 1.0
    assert assess.rederive(PART, r)["points"] == 1.0  # nothing changed: the AI's weighing stays
    r["checks"][1]["status"] = "full"
    assert assess.rederive(PART, r)["points"] == 3.0
    r["checks"][1]["status"] = "partial"  # back to partial: the AI weighed this line as partial, so its points count
    assert assess.rederive(PART, r)["points"] == 1.0
    r["checks"][0]["status"] = "partial"  # the AI said missing: no AI weighing for it → half
    assert assess.rederive(PART, r)["points"] == 1.5


def test_holistic_puts_the_reason_and_the_points_after_strengths_and_weaknesses(monkeypatch):
    part = dict(PART, expectations="")
    seen = _fake(monkeypatch, {"positives": ["HIV"], "negatives": ["Schwangerschaft"], "evidence": [],
                               "points_reason": "Ein Aspekt von zwei", "points": 2, "comment": "ok"})
    r = assess.assess_part("m", part, assess.Context(TEXT, "", [], "de", "du"))
    order = list(seen["schema"]["properties"])
    assert order.index("negatives") < order.index("points_reason") < order.index("points")
    assert r["points"] == 2.0 and r["points_reason"] == "Ein Aspekt von zwei"


def test_grid_criterion_gives_its_reason_too(monkeypatch):
    part = {"id": "C", "title": "Content", "max": 10, "levels": [[10, "excellent"], [5, "fair"]]}
    _fake(monkeypatch, {"positives": [], "negatives": [], "evidence": [], "points_reason": "fair level", "points": 5,
                        "comment": ""})
    r = assess.assess_grid_criterion("m", part, "Write a letter", assess.Context(TEXT, "", [], "en", "you"))
    assert r["points"] == 5.0 and r["points_reason"] == "fair level"


def test_a_weighing_close_to_the_edges_of_the_line_is_kept(monkeypatch):
    for p, want in ((2.8, 4.0), (0.2, 1.0)):  # 1 + 2.8 → 3.8 → 4.0; 1 + 0.2 → 1.2 → 1.0 (not the half: 2.5)
        _check(monkeypatch, [{"n": 1, "status": "full", "quote": TEXT, "note": ""},
                             {"n": 2, "status": "partial", "quote": TEXT, "note": "", "points": p}])
        assert assess.assess_part("m", PART, assess.Context(TEXT, "", [], "de", "du"))["points"] == want, p
