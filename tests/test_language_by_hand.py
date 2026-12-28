"""Handwritten work: the AI corrects spelling while reading, so it proposes nothing for language – the teacher judges it from
the photo; typed work is assessed as before (#296). Tested through the real assessing job; only the AI's answers are given."""
import copy

import pytest
from PIL import Image

from penpal import assess, library, ollama, photos, pipeline, subjects


@pytest.fixture
def world(sandbox, tmp_path, monkeypatch):
    from penpal.app import Api
    asked, said = [], []
    monkeypatch.setattr(library, "snapshot", lambda *a, **k: None)
    monkeypatch.setattr(photos, "for_ai", lambda *a, **k: "x")
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    monkeypatch.setattr(ollama, "notice", lambda key, **p: said.append(key))
    got = lambda p: {"points": 4, "ai_points": 4, "comment": "KI", "ai_comment": "KI", "positives": [], "negatives": []}  # noqa: E731
    monkeypatch.setattr(assess, "assess_part", lambda m, p, *a, **k: (asked.append(p["id"]), got(p))[1])
    monkeypatch.setattr(assess, "assess_grid_criterion", lambda m, p, *a, **k: (asked.append(p["title"]), got(p))[1])
    monkeypatch.setattr(assess, "language_errors", lambda *a, **k: (asked.append("errors"), [
        {"quote": "eins", "correction": "Eins", "mark": "R", "note": ""}])[1])
    monkeypatch.setattr(assess, "assess_language_scored", lambda *a, **k: (asked.append("language"), {"L1": {"ai_grade": 3, "grade": 3, "comment": "ok"}})[1])

    def overall(model, text, parts, errors, tpl, *a, **k):
        asked.append(("overall", sorted(parts), tpl["language"]["mark_errors"]))
        return {"overall": "KI", "strengths": [], "development": [], "language": {}, "ai": {"overall": "KI"}}
    monkeypatch.setattr(assess, "overall_feedback", overall)
    cls = library.create_class("7a", "english_l2", "7", "de-1-6", ["Hand", "Typed"])
    api = Api()
    api._session.until = 1e12
    monkeypatch.setattr(api._runner, "submit", lambda kind, key, fn, *a, **k: (k.pop("background", None), fn(lambda **kw: None, *a, **k), "job")[-1])
    monkeypatch.setattr(api, "busy_assessing", lambda *a: False)

    def make(blocks):
        a = library.create_assignment(cls["id"], "KA", "", {"teacher_focus": "streng", "blocks": copy.deepcopy(blocks),
                                                            "language": {"mark_errors": True, "influence": "deduction", "max_deduction": 2}})
        img = tmp_path / "p.jpg"
        Image.new("RGB", (60, 60), "white").save(img)
        for s in cls["students"]:
            page = library.add_page(a, img, img.read_bytes())
            page.update(student_id=s["id"], text="eins zwei", status="read", **({"typed": True} if s["name"] == "Typed" else {}))
            library.submission(a, s["id"]).update(pages=[page["id"]], transcript="eins zwei")
        library.save_assignment(a)
        w = type("W", (), {"api": api, "aid": a["id"], "asked": asked, "said": said})()
        w.hand, w.typed = (s["id"] for s in cls["students"])
        w.sub = lambda sid: library.get_assignment(a["id"])["submissions"][sid]
        return w
    return make


SCORED = [{"id": "b", "kind": "parts", "weight": 60, "name": {"en": "C", "de": "I"}, "parts": [
              {"id": "A1", "title": "Blatt", "max": 10, "task": "t", "expectations": ""}]},
          {"id": "l", "kind": "grades", "weight": 40, "name": {"en": "L", "de": "S"}, "parts": [{"id": "L1", "title": "Wortschatz"}]}]


def test_handwritten_no_marks_no_deduction_no_grade_for_language_and_the_mark_is_provisional(world):
    w = world(SCORED)
    w.api.assess(w.aid, [w.hand])
    sub, ass = w.sub(w.hand), w.sub(w.hand)["assessment"]
    assert w.asked == ["A1", ("overall", ["A1"], False)]
    assert sub["errors"] == [] and ass["error_stats"] is None and "deduction" not in ass
    assert ass["parts"]["A1"]["points"] == 4 and ass["language_scores"]["L1"]["grade"] is None
    final = w.api.get_assignment(w.aid)["results"][w.hand]["final"]
    assert final["complete"] is False and final["missing"] == ["L1"]
    assert w.said == ["nt_language_by_hand"]      # the teacher is told that something is left to them


def test_typed_work_is_assessed_as_before(world):
    w = world(SCORED)
    w.api.assess(w.aid, [w.typed])
    ass = w.sub(w.typed)["assessment"]
    assert w.asked == ["errors", "A1", "language", ("overall", ["A1"], True)] and w.said == []
    assert ass["language_scores"]["L1"]["grade"] == 3 and ass["deduction"] is not None


def test_the_teachers_language_grade_stays_even_when_everything_is_assessed_anew(world):
    w = world(SCORED)
    w.api.assess(w.aid, [w.hand])
    w.api.update_assessment(w.aid, w.hand, {"language_scores": {"L1": {"grade": 2, "comment": "vom Foto"}}})
    w.api.assess(w.aid, [w.hand])
    w.api.reassess_all(w.aid, keep_edits=False)      # nothing would replace it: it is not thrown away
    s = w.sub(w.hand)["assessment"]["language_scores"]["L1"]
    assert (float(s["grade"]), s["comment"]) == (2, "vom Foto")
    assert w.api.get_assignment(w.aid)["results"][w.hand]["final"].get("complete", True)


def test_an_official_grid_content_by_the_ai_language_criteria_by_the_teacher(world):
    grid = subjects.template_for("es_l2")["blocks"]
    w = world(grid)
    w.api.assess(w.aid, [w.hand])
    parts = w.sub(w.hand)["assessment"]["parts"]
    assert [x for x in w.asked if isinstance(x, str)] == ["Content", "Organisation"]
    assert {k for k, r in parts.items() if r["points"] is None} == {"accuracy", "style"}
    assert w.asked[-1][1] == ["content", "organisation"]      # the summary says nothing on what was not assessed
    w.api.update_assessment(w.aid, w.hand, {"parts": {"accuracy": {"points": 6}}})
    w.api.reassess_all(w.aid, keep_edits=False)
    assert w.sub(w.hand)["assessment"]["parts"]["accuracy"]["points"] == 6
    w.asked.clear()
    w.api.assess(w.aid, [w.typed])
    assert [x for x in w.asked if isinstance(x, str)] == ["errors", "Content", "Organisation", "Accuracy", "Style"]


@pytest.mark.parametrize("title, language", [
    ("Accuracy", True), ("Style", True), ("Writing", True), ("Sprachrichtigkeit", True), ("Ausdruck", True), ("Sprachkompetenz", True),
    ("Suitable use of language", True), ("Qualité de l’expression", True), ("Schreiben", True), ("Ausdrucksfähigkeit", True), ("Sprachreichtum", True),
    ("Content", False), ("Organisation", False), ("Personal Response", False), ("Persönliche Stellungnahme", False),
    ("Grammatik", False), ("Etymology", False), ("Express a personal point of view with relevant arguments", False),   # Latin: what is asked for
    ("Analyse des Schreibstils eines Teils des Textes", False), ("Identification des structures syntaxiques du texte", False)])
def test_the_criteria_of_the_official_grids_that_are_about_language(title, language):
    from penpal import language as lang
    assert lang.about_language({"title": title}) is language


def test_the_forecast_counts_only_what_is_asked(world):
    w = world(SCORED)
    secs = w.api.get_assignment(w.aid)["assess_secs"]
    assert secs[w.hand]["new"] < secs[w.typed]["new"]
