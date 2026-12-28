"""Language 2 at the European Schools starts with the official grid for written production (#44, L2 syllabus
2015-01-D-33, pp. 28–30): Content 10, Organisation 8, Accuracy 8, Style 4 – language counts through the points of its
criteria, not as a separate grade."""
from penpal import grading, scales, subjects


def _tpl():
    return subjects.template_for("es_l2")


def test_es_l2_starts_with_the_four_criteria_and_their_points():
    tpl = _tpl()
    parts = [p for b in tpl["blocks"] if b["kind"] == "parts" for p in b["parts"]]
    assert [(p["title"], p["max"]) for p in parts] == [("Content", 10), ("Organisation", 8), ("Accuracy", 8), ("Style", 4)]
    assert not any(b["kind"] == "grades" for b in tpl["blocks"])          # no separate language grade
    assert "Requirements of task excellently and fully met" in parts[0]["levels"][0][1]   # official descriptors
    assert "many errors" in parts[2]["levels"][-1][1]


def test_the_grade_is_the_sum_of_the_grid():
    tpl = _tpl()
    ass = {"parts": {p["id"]: {"points": pts} for p, pts in zip(tpl["blocks"][0]["parts"], (8, 7, 6, 3))}}
    r = grading.compute(tpl, ass, scales.get("es-s4-6", None))          # 24 / 30 = 80 %
    assert r["total"]["points"] == 24 and r["final"]["label"] == "8.0"


def test_german_as_language_2_keeps_the_criteria_names():
    tpl = subjects.template_for("es_l2", "de")
    assert [p["title"] for p in tpl["blocks"][0]["parts"]] == ["Content", "Organisation", "Accuracy", "Style"]


def test_the_grid_block_has_one_task_for_the_whole_text_and_levels_per_criterion():
    b = _tpl()["blocks"][0]
    assert b.get("grid") is True and b.get("task") == ""
    assert all(p["task"] == "" and p["levels"] for p in b["parts"])     # no grid text posing as a task
    assert b["parts"][0]["levels"][0] == ["10", "Requirements of task excellently and fully met; excellent evidence "
                                                "of coherence/development of thoughts and ideas"]


def test_a_task_sheet_fills_the_grid_task_and_keeps_the_criteria():
    from penpal import assess
    b = _tpl()["blocks"][0]
    assess.fill_grid_task(b, [{"id": "1", "title": "Letter", "max": 30, "task": "Write a letter to a friend."}])
    assert b["task"] == "Letter: Write a letter to a friend." and [p["id"] for p in b["parts"]] == \
        ["content", "organisation", "accuracy", "style"]


def test_a_criterion_is_judged_on_the_whole_text_by_its_levels_in_whole_points(monkeypatch):
    from penpal import assess, ollama
    seen = {}

    def fake(model, msgs, schema, **kw):
        seen["prompt"] = msgs[-1]["content"]
        return {"points": 7.5, "positives": ["clear"], "negatives": [], "evidence": [], "comment": "Good."}
    monkeypatch.setattr(ollama, "chat_json", fake)
    b = _tpl()["blocks"][0]
    b["task"] = "Write a letter to a friend."
    r = assess.assess_grid_criterion("m", b["parts"][0], b["task"], assess.Context("Dear Tom, ...", "", [], "en", "you"))
    assert r["points"] == 8 and r["mode"] == "grid"                     # whole points, rounded as everywhere
    assert "Write a letter to a friend." in seen["prompt"] and "WHOLE text" in seen["prompt"]
    assert "9: Requirements of task very well" in seen["prompt"]


def test_a_changed_grid_task_marks_the_assessment_as_outdated():
    from penpal import assess
    tpl = _tpl()
    before = assess.basis(tpl)
    tpl["blocks"][0]["task"] = "Write a letter."
    assert assess.basis(tpl)["content"] != before["content"]


def test_a_sheet_without_task_wording_keeps_the_teachers_task():
    from penpal import assess
    b = _tpl()["blocks"][0]
    b["task"] = "Write a letter."
    assess.fill_grid_task(b, [{"id": "content", "title": "", "max": 10, "task": ""}])
    assert b["task"] == "Write a letter."
