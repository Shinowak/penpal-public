"""The start page, "All photos" and an opened assignment stay quick with a full library (#250). Counted are files read
and settings copied, never seconds – and what the teacher sees is always the present state."""
import json
import os
import shutil

import pytest

from penpal import app, library, vault


@pytest.fixture
def api():
    return app.Api()


@pytest.fixture
def full():
    """Two classes with three assignments each; every pupil has one page."""
    classes = []
    for name in ("7a", "8b"):
        c = library.create_class(name, "geography", "7", "de_1_6", ["Mara Adler", "Jonas Birke"])
        for n in range(3):
            a = library.create_assignment(c["id"], f"Test {n}", f"2026-0{n + 1}-10", {"blocks": []})
            for i, s in enumerate(c["students"]):
                a["pages"].append({"id": f"p{i}", "file": f"p{i}.jpg", "original": f"{i}.jpg", "student_id": s["id"], "order": i})
                library.submission(a, s["id"])["pages"] = [f"p{i}"]
            library.save_assignment(a)
        classes.append(c)
    return classes


@pytest.fixture
def read(monkeypatch):
    """The names of the files read so far."""
    names, real = [], vault.read_text

    def read_text(path):
        names.append(path.name)
        return real(path)
    monkeypatch.setattr(vault, "read_text", read_text)
    return names


def _file(assignment: dict):
    return library.assignment_dir(assignment["id"]) / "assignment.json"


def _checked(api, class_id: str) -> list[int]:
    return [a["progress"]["checked"] for a in next(c for c in api.list_classes() if c["id"] == class_id)["assignments"]]


def test_the_class_list_reads_only_the_assignment_that_changed(api, full, read):
    before = api.list_classes()
    read.clear()
    assert api.list_classes() == before
    assert "assignment.json" not in read
    a = library.class_assignments(full[0]["id"])[0]
    a["submissions"][full[0]["students"][0]["id"]]["transcript_status"] = "checked"
    library.save_assignment(a)
    read.clear()
    assert _checked(api, full[0]["id"]) == [0, 0, 1]  # newest first
    assert read.count("assignment.json") == 1


def test_a_change_of_the_same_length_at_the_same_moment_shows(api, full):
    """Saved twice within one tick of the disk's clock (a USB stick: two seconds) – time and size say nothing then."""
    a = library.class_assignments(full[0]["id"])[2]
    f, titles = _file(a), []
    for title in ("Climate", "Weather"):
        a["title"] = title
        library.save_assignment(a)
        os.utime(f, ns=(10**18, 10**18))
        titles.append(api.list_classes()[0]["assignments"][0]["title"])
    assert titles == ["Climate", "Weather"]


def test_a_changed_class_list_counts_at_once(api, full):
    c = full[0]
    a = library.class_assignments(c["id"])[0]
    for s in c["students"]:
        a["submissions"][s["id"]]["transcript_status"] = "checked"
    library.save_assignment(a)
    assert _checked(api, c["id"]) == [0, 0, 2]
    library.set_students(c["id"], ["Jonas Birke"])
    assert _checked(api, c["id"]) == [0, 0, 1]


def test_a_file_changed_from_outside_a_restored_state_and_a_moved_library_show(api, full, tmp_path):
    from penpal import config
    c, a = full[0], library.class_assignments(full[0]["id"])[2]
    state = library.snapshot("test")

    def newest():
        return next(x for x in api.list_classes() if x["id"] == c["id"])["assignments"][0]["title"]
    assert newest() == "Test 2"
    f = _file(a)  # another program (a synchronised folder)
    f.write_text(json.dumps(a | {"title": "Test 3"}), encoding="utf-8")
    assert newest() == "Test 3"
    library.restore_snapshot(state, c["id"])
    assert newest() == "Test 2"
    shutil.copytree(library.root(), tmp_path / "other")
    config.update(library=str(tmp_path / "other"))
    a["title"] = "Test 4"
    library.save_assignment(a)
    assert newest() == "Test 4"


def test_what_the_window_does_with_the_list_does_not_stay_in_it(full):
    library.list_classes()[0]["assignments"][0]["progress"]["photos"] = 99
    assert library.list_classes()[0]["assignments"][0]["progress"]["photos"] == 2


def test_a_file_damaged_since_the_last_look_is_named(api, full):
    api.list_classes()
    f = _file(library.class_assignments(full[0]["id"])[0])
    f.write_text("{", encoding="utf-8")
    assert len(api.list_classes()[0]["assignments"]) == 2
    assert api.broken_files() == [f"{f.parent.name}/assignment.json"]
    assert len(api.list_classes()[0]["assignments"]) == 2
    assert len(api.broken_files()) == 1  # still named at the next look


# ------------------------------------------------------------------ all photos

@pytest.fixture
def copied(monkeypatch):
    """One entry for every time the settings were asked for (each time they are copied)."""
    from penpal import config
    asked, real = [], config.load

    def load():
        asked.append(1)
        return real()
    monkeypatch.setattr(config, "load", load)
    return asked


def test_all_photos_reads_every_assignment_once(api, full, read):
    api.list_classes()
    read.clear()
    rows = api.all_photos()
    assert [(r["class"], r["assignment"], r["who"]["name"]) for r in rows] == [
        (c, t, n) for c in ("7a", "8b") for t in ("Test 2", "Test 1", "Test 0") for n in ("Mara Adler", "Jonas Birke")]
    assert read.count("assignment.json") == 6


def test_all_photos_does_not_ask_for_the_settings_with_every_photo(api, full, copied):
    api.all_photos()
    copied.clear()
    api.all_photos()
    few = len(copied)
    with library.editing(library.class_assignments(full[0]["id"])[0]["id"]) as a:
        a["pages"] += [a["pages"][0] | {"id": f"more{i}"} for i in range(500)]
    api.list_classes()
    copied.clear()
    assert len(api.all_photos()) == 512
    assert len(copied) < few + 50


def test_all_photos_leaves_out_a_damaged_assignment(api, full):
    f = _file(library.class_assignments(full[0]["id"])[0])
    f.write_text("{", encoding="utf-8")
    assert {r["assignment"] for r in api.all_photos() if r["class"] == "7a"} == {"Test 1", "Test 2"}
    assert len(api.broken_files()) == 1


# ------------------------------------------------------------------ an opened assignment

def _read_works(pupils: int) -> dict:
    """An assignment with three tasks and that many read works."""
    c = library.create_class("9c", "geography", "9", "de_1_6", [f"Pupil {i}" for i in range(pupils)])
    parts = [{"id": f"A{i}", "title": "", "max": 4, "task": "t", "expectations": "• one\n• two"} for i in range(3)]
    a = library.create_assignment(c["id"], "Climate", "2026-05-01", {"language": {}, "blocks": [
        {"id": "b", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": parts}]})
    for s in c["students"]:
        a["pages"].append({"id": s["id"], "file": "p.jpg", "student_id": s["id"], "order": 0, "text": "It is warm."})
        library.submission(a, s["id"]).update(pages=[s["id"]], transcript="It is warm.", transcript_status="auto")
    return library.save_assignment(a)


@pytest.mark.parametrize("edit", [False, True])
def test_opening_or_changing_an_assignment_does_not_ask_for_the_settings_with_every_work(api, copied, edit):
    from penpal import config
    config.update(model="qwen3.8:latest")
    asked = []
    for pupils in (2, 28):
        a = _read_works(pupils)
        api.get_assignment(a["id"])
        copied.clear()
        got = api.set_checked(a["id"], next(iter(a["submissions"])), True) if edit else api.get_assignment(a["id"])
        assert len(got["assess_secs"]) == pupils
        asked.append(len(copied))
    assert asked[1] <= asked[0] + 5
