"""Language on the class's own grades (#44): on scales without number grades (Noten 1–6, A–FX) a language category
gets a grade of that scale and counts with the middle of its step in the key – not a hidden 0–15 on a straight line,
which made 05 count as 33 % and pulled 'content 4 + language 4' down to a 5."""
from penpal import assess, grading, ollama, scales

DE16 = scales.get("de-1-6", None)   # 1: 87–100, 2: 73–87, 3: 59–73, 4: 45–59, 5: 18–45, 6: 0–18
ES13 = scales.get("es-s1-3", None)
TPL = {"blocks": [{"id": "b", "kind": "parts", "weight": 50, "parts": [{"id": "A1", "max": 20}]},
                  {"id": "l", "kind": "grades", "weight": 50, "parts": [{"id": "L1", "title": "Ausdruck"}]}]}


def test_the_scale_lists_its_grades_for_language():
    assert grading.language_labels(DE16) == ["1", "2", "3", "4", "5", "6"]
    assert grading.language_labels(ES13)[0] == "A" and grading.language_labels(scales.get("de-np15-he", None)) is None


def test_content_4_and_language_4_stay_a_4():
    r = grading.compute(TPL, {"parts": {"A1": {"points": 9.5}}, "language_scores": {"L1": {"grade": "4"}}}, DE16)
    assert r["blocks"]["l"]["percent"] == 52 and r["blocks"]["l"]["grade"]["label"] == "4"
    assert r["final"]["label"] == "4"


def test_a_letter_grade_counts_with_the_middle_of_its_band():
    lo = dict(ES13["steps"])["C"]
    hi = min(p for _, p in ES13["steps"] if p > lo)
    r = grading.compute(TPL, {"parts": {"A1": {"points": 10}}, "language_scores": {"L1": {"grade": "C"}}}, ES13)
    assert r["blocks"]["l"]["percent"] == round((lo + hi) / 2) and r["blocks"]["l"]["grade"]["label"] == "C"


def test_an_older_0_to_15_language_grade_still_counts():
    r = grading.compute(TPL, {"parts": {"A1": {"points": 10}}, "language_scores": {"L1": {"grade": 10}}}, DE16)
    assert r["blocks"]["l"]["percent"] == 67


def test_the_ai_grades_language_in_the_labels_of_the_scale(monkeypatch):
    seen = {}

    def fake(model, msgs, schema, **kw):
        seen["prompt"], seen["schema"] = msgs[-1]["content"], schema
        return {"categories": [{"id": "L1", "grade": "2", "comment": "gut"}, {"id": "L2", "grade": "x", "comment": ""}]}
    monkeypatch.setattr(ollama, "chat_json", fake)
    block = {"parts": [{"id": "L1", "title": "Ausdruck"}, {"id": "L2", "title": "Richtigkeit"}]}
    out = assess.assess_language_scored("m", block, "Text", [], None, "Noten 1–6", 0, 15, "de", "du",
                                        labels=grading.language_labels(DE16))
    assert out["L1"]["grade"] == "2" and out["L1"]["ai_grade"] == "2"
    assert out["L2"]["grade"] is None          # not a grade of the scale: left for the teacher, not guessed
    assert "1, 2, 3, 4, 5, 6" in seen["prompt"]
    assert seen["schema"]["properties"]["categories"]["items"]["properties"]["grade"]["enum"] == ["1", "2", "3", "4", "5", "6"]


def test_after_a_change_of_scale_a_grade_of_the_old_scale_is_not_given_yet():
    """'B' on Noten 1–6, '3' on 0–15 NP: the work still opens, the category counts as not given (provisional,
    named), never as 0 % and never as an old 0–15 number."""
    np = scales.get("de-np15-he", None)
    r = grading.compute(TPL, {"parts": {"A1": {"points": 10}}, "language_scores": {"L1": {"grade": "3"}}}, np)
    assert r["final"]["complete"] is False and "L1" in r["final"]["missing"]
    r = grading.compute(TPL, {"parts": {"A1": {"points": 10}}, "language_scores": {"L1": {"grade": "B"}}}, DE16)
    assert r["final"]["complete"] is False and "L1" in r["final"]["missing"]
    r = grading.compute(TPL, {"parts": {"A1": {"points": 10}}, "language_scores": {"L1": {"grade": "3"}}}, ES13)
    assert r["final"]["complete"] is False
