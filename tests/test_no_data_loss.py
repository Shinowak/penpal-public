"""No data lost when a file is damaged (#31): an unreadable photo inbox is reported and never written smaller; a
damaged class file does not take down the class overview, and the teacher learns which one. Test data only."""
import pytest

from penpal import library, photos


def test_an_unreadable_inbox_is_reported_and_never_overwritten(sandbox):
    f = photos._dir() / "eingang.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('[{"id": "a"}, {"id": "b"')  # cut off mid-write
    with pytest.raises(photos.InboxUnreadable):
        photos.inbox()
    assert f.read_text() == '[{"id": "a"}, {"id": "b"'


def test_no_inbox_yet_is_simply_empty(sandbox):
    assert photos.inbox() == []


def test_a_damaged_class_file_leaves_the_other_classes_and_is_named(sandbox):
    good = library.create_class("S5 History", "history", "S5", "es-s4-6", ["Anna Berg"])
    bad = library.create_class("S6 Geo", "geography", "S6", "es-s4-6", ["Jonas Klein"])
    (library.class_dir(bad["id"]) / "class.json").write_text("{ kaputt")
    classes = library.list_classes()
    assert [c["id"] for c in classes] == [good["id"]]
    assert any("S6 Geo" in b for b in library.broken_files())


def test_a_damaged_class_does_not_stop_the_reminder_to_delete_another(sandbox):
    from penpal.app import Api
    api = Api()
    bad, due = (library.create_class(n, "history", "S5", "es-s4-6", ["Anna Berg"]) for n in ("S6 Geo", "Alt"))
    api.update_class(due["id"], {"delete_after": "2020-01-01"})
    (library.class_dir(bad["id"]) / "class.json").write_text("{ kaputt")
    assert [x["name"] for x in api.due_for_deletion()] == ["Alt"]
    assert any("S6 Geo" in b for b in api.broken_files())


def test_a_damaged_inbox_still_lets_the_start_page_show_and_names_the_file(sandbox):
    f = photos._dir() / "eingang.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("{ kaputt")
    assert photos.inbox_shown() == []
    assert any("eingang.json" in b for b in library.broken_files())
    assert f.read_text() == "{ kaputt"


def test_taking_photos_from_the_inbox_is_all_or_nothing(sandbox):
    """#31: the second photo is missing – nothing is moved, the first photo stays in the inbox, the work is unchanged."""
    c = library.create_class("S5 History", "history", "S5", "es-s4-6", ["Anna Berg"])
    a = library.create_assignment(c["id"], "Test", "2026-12-08", {"blocks": []})
    d = photos._dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "p1.jpg").write_bytes(b"jpeg1")
    photos._save([{"id": "p1", "file": "p1.jpg", "original": "1.jpg"}, {"id": "p2", "file": "p2.jpg", "original": "2.jpg"}])
    with pytest.raises(OSError):
        photos.attach(["p1", "p2"], a["id"])
    assert (d / "p1.jpg").exists() and [i["id"] for i in photos.inbox()] == ["p1", "p2"]
    assert library.get_assignment(a["id"])["pages"] == []
    assert not list((library.assignment_dir(a["id"]) / "pages").glob("*.jpg"))


def test_an_unreadable_pause_list_is_set_aside_not_deleted(sandbox):
    from penpal import pipeline
    f = library.root() / "paused.json"
    f.write_text("[{ kaputt")
    r = pipeline.Runner.__new__(pipeline.Runner)  # only the pause list – no worker threads
    assert r._load_paused() == []
    assert r.take_paused_problem() == "err_paused_unreadable" and r.take_paused_problem() is None
    kept = list(library.root().glob("paused-unreadable-*.json"))
    assert len(kept) == 1 and kept[0].read_text() == "[{ kaputt"


def test_a_turned_page_goes_to_the_bin_comes_back_and_is_deleted_with_all_its_versions(sandbox):
    c = library.create_class("S5 History", "history", "S5", "es-s4-6", ["Anna Berg"])
    a = library.create_assignment(c["id"], "Test", "2026-12-08", {"blocks": []})
    pages = library.assignment_dir(a["id"]) / "pages"
    for name in ("abc12345.jpg", "abc12345_r90_1.jpg", "abc12345_r180_2.jpg", "other999.jpg"):
        (pages / name).write_bytes(b"x")
    with library.editing(a["id"]) as aa:
        aa["pages"] = [{"id": "abc12345", "file": "abc12345_r180_2.jpg", "original": "1.jpg"}]
        entry = library.trash_pages(aa, ["abc12345"])
    assert sorted(f.name for f in pages.glob("*.jpg")) == ["other999.jpg"]          # every version in the bin
    with library.editing(a["id"]) as aa:
        assert library.restore_pages(aa, entry["id"])
    assert len(list(pages.glob("abc12345*.jpg"))) == 3                              # every version back
    with library.editing(a["id"]) as aa:
        library.trash_pages(aa, ["abc12345"])
        aa["trash"][0]["at"] = 0
        library.purge_trash(aa)
    assert not list(pages.rglob("abc12345*"))                                       # gone for good, all versions


def test_moving_to_the_bin_is_all_or_nothing(sandbox, monkeypatch):
    from pathlib import Path
    c = library.create_class("S5 History", "history", "S5", "es-s4-6", ["Anna Berg"])
    a = library.create_assignment(c["id"], "Test", "2026-12-08", {"blocks": []})
    pages = library.assignment_dir(a["id"]) / "pages"
    for name in ("aaa11111.jpg", "bbb22222.jpg"):
        (pages / name).write_bytes(b"x")
    real = Path.replace

    def flaky(self, target):
        if self.name == "bbb22222.jpg":
            raise OSError("disk full")
        return real(self, target)
    monkeypatch.setattr(Path, "replace", flaky)
    with pytest.raises(OSError):
        with library.editing(a["id"]) as aa:
            aa["pages"] = [{"id": "aaa11111", "file": "aaa11111.jpg"}, {"id": "bbb22222", "file": "bbb22222.jpg"}]
            library.trash_pages(aa, ["aaa11111", "bbb22222"])
    assert sorted(f.name for f in pages.glob("*.jpg")) == ["aaa11111.jpg", "bbb22222.jpg"]   # both still there


def test_damaged_rules_are_set_aside_and_the_teacher_is_told(sandbox):
    from penpal import learning, notices
    learning.save_rule({"text": "Kurze Sätze.", "area": "feedback"})
    f = library.root() / "gelernt" / "regeln.json"
    f.write_text('[{"text": "Kurze Sä')
    learning.save_rule({"text": "Quellen nennen.", "area": "marking"})
    assert [r["text"] for r in learning.rules()] == ["Quellen nennen."]
    [aside] = f.parent.glob("regeln-defekt-*")
    assert aside.read_text() == '[{"text": "Kurze Sä'
    assert "bell_rules_damaged" in [i["key"] for s in notices.sessions()["sessions"] for i in s["items"]]
