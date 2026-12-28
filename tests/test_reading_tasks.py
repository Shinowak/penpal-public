"""Reading tasks from a file (#188): the task sheet and the marking scheme follow one rule, and nothing the teacher entered
gets lost. Tested through the reading job; only the AI's reading of the file is given."""
import pytest

from penpal import assess, library, pipeline

CELL = {"id": "A1", "title": "Zelle", "max": 10, "unit": "VP", "task": "Beschreibe die Zelle.",
        "expectations": "• Zellkern\n• Membran", "thorough": True, "criteria": ["K1"], "criteria_by_teacher": True}
LEAF = {"id": "A2", "title": "Blatt", "max": 6, "unit": "VP", "task": "Erkläre das Blatt.", "expectations": "• Spaltöffnung\n• Licht"}
CRITERIA = [{"id": k, "code": {"en": k, "de": k}, "name": {"en": k, "de": k}, "covers": {"en": k, "de": k}} for k in ("K1", "K2")]
both = pytest.mark.parametrize("kind", ["tasks", "scheme"])


@pytest.fixture
def read(sandbox, monkeypatch):
    """read(kind, old, found, assessed=…) → (tasks afterwards, what the teacher is told, backups, assignment)"""
    backups = []
    monkeypatch.setattr(library, "snapshot", lambda reason="daily": backups.append(reason))
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Pupil One"])
    sid = c["students"][0]["id"]

    def run(kind, old, found, assessed=(), criteria=(), added=None):
        tpl = {"blocks": [{"id": "content", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"},
                           "parts": [dict(p) for p in old]}], "criteria": list(criteria)}
        a = library.create_assignment(c["id"], "Zellen", "", tpl)
        a["materials"] = [{"file": "f.docx", "kind": kind, "name": "f.docx", "state": "reading"}]
        if assessed:
            library.submission(a, sid)["assessment"] = {"parts": {i: {"points": 5, "ai_points": 5} for i in assessed}}
        library.save_assignment(a)
        (library.assignment_dir(a["id"]) / "material").mkdir(exist_ok=True)
        found = [{"title": "", "max": 0, "task": "", "expectations": ""} | p for p in found]
        if kind == "tasks":  # a task sheet never gives expectations
            found = [{k: v for k, v in p.items() if k != "expectations"} for p in found]
        got = {"parts": found, "has_material": False, "material_note": "", "added": added or {}}
        monkeypatch.setattr(assess, "read_task_sheet", lambda *a, **kw: got)
        monkeypatch.setattr(assess, "read_marking_scheme", lambda *a, **kw: got)
        backups.clear()
        pipeline.Runner(lambda e: None).understand_material(lambda **kw: None, a["id"], 0, "x")
        a = library.get_assignment(a["id"])
        parts = [{k: v for k, v in p.items() if k != "key"} for p in library.parts(a["template"])]  # given to every task (#237)
        return parts, {e["key"]: e.get("p") or {} for e in a["ai_log"]}, list(backups), a
    return run


@both
def test_a_file_that_says_1_means_a1_and_the_task_keeps_its_id_and_everything_else(read, kind):
    parts, told, _, _ = read(kind, [CELL, LEAF], [{"id": "1"}, {"id": "2"}])
    assert parts == [CELL, LEAF]
    assert "act_tasks_changed" not in told and "act_tasks_kept" not in told


@both
def test_tasks_read_without_points_are_named(read, kind):
    _, told, _, _ = read(kind, [], [{"id": "1", "max": 0}, {"id": "2", "max": 5}])
    assert told["act_no_maximum"] == {"tasks": "1"}


@both
def test_an_existing_assessment_still_fits_its_task(read, kind):
    parts, _, _, a = read(kind, [CELL, LEAF], [{"id": "1", "task": "Neu"}, {"id": "2", "task": "Neu"}], assessed=("A1", "A2"))
    sub = next(iter(a["submissions"].values()))
    assert set(sub["assessment"]["parts"]) == {p["id"] for p in parts}


@both
def test_where_the_file_says_something_else_it_counts_and_the_tasks_are_named(read, kind):
    parts, told, _, _ = read(kind, [CELL, LEAF], [{"id": "A1", "task": "Zeichne die Zelle.", "max": 12}, {"id": "A2"}])
    assert (parts[0]["task"], parts[0]["max"], parts[0]["title"]) == ("Zeichne die Zelle.", 12, "Zelle")
    assert told["act_tasks_changed"] == {"tasks": "A1"}


@both
def test_the_teachers_criteria_stay_the_ais_own_are_read_again(read, kind):
    old = [CELL, dict(LEAF, criteria=["K1"])]
    parts, _, _, _ = read(kind, old, [{"id": "A1", "criteria": ["K2"]}, {"id": "A2", "criteria": ["K2"]}], criteria=CRITERIA)
    assert [p["criteria"] for p in parts] == [["K1"], ["K2"]] and parts[0]["criteria_by_teacher"]


@both
def test_a_task_missing_in_the_file_stays_after_the_others_and_the_teacher_is_told(read, kind):
    parts, told, _, _ = read(kind, [CELL, LEAF], [{"id": "2"}])
    assert [p["id"] for p in parts] == ["A2", "A1"] and parts[1] == CELL
    assert told["act_tasks_kept"] == {"tasks": "A1"}


@both
def test_unused_empty_placeholders_go_assessed_ones_stay(read, kind):
    empty = [{"id": f"A{i}", "title": f"Aufgabe {i}", "max": 30, "unit": "BE", "task": "", "expectations": ""} for i in (1, 2, 3)]
    parts, told, _, _ = read(kind, empty, [{"id": "1", "task": "Beschreibe", "max": 4}], assessed=("A3",))
    assert [p["id"] for p in parts] == ["A1", "A3"] and told["act_tasks_kept"] == {"tasks": "A3"}
    assert "act_tasks_changed" not in told  # filling in an empty placeholder changes nothing of the teacher's


@both
def test_a_new_task_gets_an_id_like_the_others(read, kind):
    parts, _, _, _ = read(kind, [CELL, LEAF], [{"id": "1"}, {"id": "2"}, {"id": "3", "task": "Beurteile"}])
    assert [p["id"] for p in parts] == ["A1", "A2", "A3"] and parts[2]["task"] == "Beurteile"


@both
def test_position_counts_only_with_the_same_number_of_tasks_and_no_id_in_common(read, kind):
    parts, _, _, _ = read(kind, [CELL, LEAF], [{"id": "I"}, {"id": "II"}])
    assert parts == [CELL, LEAF]
    parts, told, _, _ = read(kind, [CELL, LEAF], [{"id": "7", "task": "Ganz andere Aufgabe"}])
    assert [p["id"] for p in parts] == ["A7", "A1", "A2"] and not parts[0]["expectations"]
    parts, _, _, _ = read(kind, [CELL, LEAF], [{"id": "1"}, {"id": "3", "task": "Andere"}])  # 3 is not A2
    assert [p["id"] for p in parts] == ["A1", "A3", "A2"] and not parts[1]["expectations"]


@both
def test_the_same_id_twice_in_the_file_gives_two_tasks_with_ids_of_their_own(read, kind):
    parts, _, _, _ = read(kind, [CELL], [{"id": "1"}, {"id": "1", "task": "Zweite"}])
    assert len({p["id"] for p in parts}) == 2 and parts[0] == CELL and parts[1]["task"] == "Zweite"


@both
def test_the_present_state_is_backed_up_first(read, kind):
    assert read(kind, [CELL], [{"id": "A1"}])[2] == [f"before-{kind}"]


def test_a_marking_scheme_replaces_expectations_a_task_sheet_never_does(read):
    parts, told, _, _ = read("scheme", [dict(CELL, scheme_source="ai")], [{"id": "1", "expectations": "• Zellwand\n• Kern"}])
    assert parts[0]["expectations"] == "• Zellwand\n• Kern" and told["act_tasks_changed"] == {"tasks": "A1"}
    assert "scheme_source" not in parts[0]  # no longer the AI's draft
    parts, _, _, _ = read("tasks", [dict(CELL, scheme_source="ai")], [{"id": "1", "task": "Neu"}])
    assert parts[0]["expectations"] == CELL["expectations"] and parts[0]["scheme_source"] == "ai"


def test_notices_about_the_scheme_name_the_task_as_penpal_does(read):
    _, told, _, _ = read("scheme", [CELL], [{"id": "1", "max": 8, "expectations": "• nur eine"}], added={"1": 2})
    assert told["act_scheme_thin"] == {"tasks": "A1"}
    assert told["act_scheme_lines_added"] == {"n": 2, "tasks": "A1"}


@both
def test_the_teachers_title_stays_the_ais_wording_only_fills_an_empty_one(read, kind):
    parts, told, _, _ = read(kind, [CELL, dict(LEAF, title="")], [{"id": "1", "title": "Zelle beschreiben"}, {"id": "2", "title": "Blatt erklären"}])
    assert [p["title"] for p in parts] == ["Zelle", "Blatt erklären"] and "act_tasks_changed" not in told


@both
def test_reading_a_file_with_a_repeated_id_again_adds_nothing(read, kind):
    found = [{"id": "1", "task": "Erste"}, {"id": "1", "task": "Zweite"}]
    first, _, _, _ = read(kind, [CELL], found)
    again, told, _, _ = read(kind, first, found)
    assert again == first and len(again) == 2 and "act_tasks_kept" not in told


@both
def test_labels_around_the_number_are_the_same_task(read, kind):
    old = [CELL, LEAF, dict(LEAF, id="A2a", title="Teil")]
    parts, told, _, _ = read(kind, old, [{"id": "Aufgabe 1"}, {"id": "2."}, {"id": "2 a)"}, {"id": "Task 3", "task": "Neu"}])
    assert [p["id"] for p in parts] == ["A1", "A2", "A2a", "A3"] and "act_tasks_kept" not in told


@both
def test_a_new_task_never_takes_over_the_assessment_of_a_deleted_one(read, kind):
    parts, _, _, a = read(kind, [LEAF], [{"id": "1", "task": "Ganz neu"}, {"id": "2"}], assessed=("A1", "A2"))
    assert parts[1]["id"] == "A2" and parts[0]["id"] not in ("A1", "A2")


@both
def test_criteria_the_ai_assigns_anew_are_named_as_changed(read, kind):
    _, told, _, _ = read(kind, [CELL, dict(LEAF, criteria=["K1"])], [{"id": "1", "criteria": ["K2"]}, {"id": "2", "criteria": ["K2"]}], criteria=CRITERIA)
    assert told["act_tasks_changed"] == {"tasks": "A2"}


@both
def test_points_typed_for_an_empty_task_are_not_lost_silently(read, kind):
    empty = [{"id": f"A{i}", "title": f"Aufgabe {i}", "max": 12, "unit": "BE", "task": "", "expectations": ""} for i in (1, 2)]
    parts, told, _, _ = read(kind, empty, [{"id": "1", "task": "Beschreibe", "max": 8}])
    assert [(p["id"], p["max"]) for p in parts] == [("A1", 8), ("A2", 12)]
    assert told["act_tasks_changed"] == {"tasks": "A1"} and told["act_tasks_kept"] == {"tasks": "A2"}


@both
def test_a_placeholder_used_for_another_task_does_not_keep_its_old_name(read, kind):
    empty = [{"id": "A1", "title": "Aufgabe 1", "max": 30, "unit": "BE", "task": "", "expectations": ""}]
    parts, _, _, _ = read(kind, empty, [{"id": "2", "task": "Beschreibe"}])
    assert (parts[0]["id"], parts[0]["title"]) == ("A2", "")
