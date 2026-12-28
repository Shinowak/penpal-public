"""Backups, earlier states and deleting photos (#245): nothing overwritten, no page without its photo, no photo left
behind. Test data only."""
import pytest
from PIL import Image

from penpal import config, library


@pytest.fixture
def k(sandbox, tmp_path):
    """A class with two pupils, one assignment, three read pages (two of Anna, one of Ben)."""
    from penpal.app import Api
    c = library.create_class("S5", "history", "S5", "es-s4-6", ["Anna Berg", "Ben Kurz"])
    a = library.create_assignment(c["id"], "Klima", "", {"blocks": []})
    img = tmp_path / "p.jpg"
    Image.new("RGB", (30, 40), "white").save(img)
    ids = [s["id"] for s in c["students"]]
    api = Api()
    api._session.until = 1e12
    with library.editing(a["id"]) as a:
        for sid, text in zip([ids[0], ids[0], ids[1]], ["eins", "zwei", "drei"]):
            library.add_page(a, img, img.read_bytes()).update(student_id=sid, sorted_by="teacher", text=text, status="read")
        api._runner._rebuild_transcripts(a)
    world = type("K", (), {"api": api, "cid": c["id"], "aid": a["id"], "ids": ids, "pids": [p["id"] for p in a["pages"]], "img": img})()
    world.a = lambda: library.get_assignment(world.aid)
    world.photos = lambda: list(library.class_dir(world.cid).rglob("*.jpg"))
    return world


def test_backups_of_two_classes_with_the_same_name_do_not_replace_each_other(k, tmp_path):
    other = library.create_class("S5", "english_l2", "S5", "es-s4-6", ["Cem Lind"])
    out = tmp_path / "usb"
    out.mkdir()
    one, two = library.backup_class(k.cid, str(out)), library.backup_class(other["id"], str(out))
    assert [[s["name"] for s in library.restore_class(f)["students"]] for f in (one, two)] == [["Anna Berg", "Ben Kurz"], ["Cem Lind"]]


def test_a_page_deleted_since_comes_back_from_an_earlier_state_with_its_photo(k):
    before = {f.name for f in k.photos()}
    name = library.snapshot("daily")
    k.api.delete_page(k.aid, k.pids[0])
    k.api.restore_snapshot(k.cid, name)
    assert library.page_path(k.a(), k.pids[0]).exists()
    assert {f.name for f in k.photos()} == before and not k.a().get("trash")


def test_a_page_taken_out_of_the_bin_since_goes_back_into_it_with_its_photo(k):
    """The saved state lists it in the bin: its photo lies there too, so it is deleted for good when its time is up."""
    k.api.delete_page(k.aid, k.pids[0])
    name = library.snapshot("daily")
    k.api.restore_trash(k.aid, k.a()["trash"][0]["id"])
    k.api.restore_snapshot(k.cid, name)
    with library.editing(k.aid) as a:
        assert [p["id"] for e in a["trash"] for p in e["pages"]] == [k.pids[0]]
        a["trash"][0]["at"] = 0
        library.purge_trash(a)
    assert len(k.photos()) == 2


def test_a_page_added_and_deleted_since_stays_in_the_bin(k):
    name = library.snapshot("daily")
    with library.editing(k.aid) as a:
        new = library.add_page(a, k.img, k.img.read_bytes())
        new.update(student_id=k.ids[1], text="vier", status="read")
        k.api._runner._rebuild_transcripts(a)
    k.api.delete_page(k.aid, new["id"])
    k.api.restore_snapshot(k.cid, name)
    k.api.restore_trash(k.aid, k.a()["trash"][0]["id"])
    assert library.page_path(k.a(), new["id"]).exists()
    assert k.a()["submissions"][k.ids[1]]["transcript"] == "drei\n\nvier"


def test_pages_whose_photo_is_gone_for_good_are_counted_for_the_teacher(k):
    name = library.snapshot("daily")
    k.api.delete_page(k.aid, k.pids[0])
    with library.editing(k.aid) as a:
        a["trash"][0]["at"] = 0
        library.purge_trash(a)
    assert k.api.restore_snapshot(k.cid, name) == {"no_photo": 1, "to_bin": 0}
    assert [p.get("deleted", False) for p in k.a()["pages"]] == [True, False, False]


def test_an_assignment_deleted_since_comes_back_and_its_missing_photos_are_counted(k):
    name = library.snapshot("daily")
    k.api.delete_assignment(k.aid)
    assert k.api.restore_snapshot(k.cid, name) == {"no_photo": 3, "to_bin": 0}
    assert k.a()["submissions"][k.ids[1]]["transcript"] == "drei"
    k.api.delete_page(k.aid, k.pids[2])  # works on: the folders are there again
    assert len(k.a()["pages"]) == 2


def test_a_damaged_assignment_is_put_back_from_an_earlier_state(k):
    name = library.snapshot("daily")
    (library.assignment_dir(k.aid) / "assignment.json").write_text("{ kaputt")
    k.api.restore_snapshot(k.cid, name)
    assert len(k.a()["pages"]) == 3


def test_the_oldest_state_can_be_put_back_though_saving_the_present_one_pushes_it_out(k, monkeypatch):
    clock = iter(range(100))
    monkeypatch.setattr(library.time, "strftime", lambda f, *a: f"2026-12-22 10-00-{next(clock):02d}")
    first = library.snapshot("before-update")
    k.api.save_transcript(k.aid, k.ids[1], "später", False)
    for _ in range(library.KEEP_OTHER - 1):
        library.snapshot("before-update")
    k.api.restore_snapshot(k.cid, first)
    assert k.a()["submissions"][k.ids[1]]["transcript"] == "drei"


def test_when_a_photo_cannot_be_moved_the_class_stays_as_it_is(k, monkeypatch):
    from pathlib import Path
    name = library.snapshot("daily")
    k.api.delete_page(k.aid, k.pids[0])
    k.api.delete_page(k.aid, k.pids[1])
    before, photos, real = k.a(), sorted(k.photos()), Path.replace

    def in_use(self, target):
        if self.name == f"{k.pids[1]}.jpg":
            raise OSError("open in another program")
        return real(self, target)
    monkeypatch.setattr(Path, "replace", in_use)
    with pytest.raises(OSError):
        k.api.restore_snapshot(k.cid, name)
    assert k.a() == before and sorted(k.photos()) == photos
    assert not list(library.root().rglob("*.tmp"))


def test_after_putting_a_class_back_names_are_hidden_by_its_pupils_of_then(k):
    name = library.snapshot("daily")
    k.api.update_class(k.cid, {"students_text": "Anna Berg"})
    config.update(pin_hash="set", pin_salt="set")
    k.api._session.lock()
    assert "Kurz" in str(k.api._scrub_events([{"text": "Ben Kurz"}]))  # nobody of that name in the class now
    k.api._session.until = 1e12
    k.api.restore_snapshot(k.cid, name)
    k.api._session.lock()
    assert "Kurz" not in str(k.api._scrub_events([{"text": "Ben Kurz"}]))


def test_the_pupils_of_a_backup_brought_back_are_known_at_once(k, tmp_path):
    f = library.backup_class(k.cid, str(tmp_path))
    library.delete_class(k.cid)
    assert not k.api._classes()
    library.restore_class(f)
    assert "Ben Kurz" in str(k.api._classes())


def test_deleting_all_photos_also_deletes_those_in_the_bin(k):
    k.api.delete_page(k.aid, k.pids[0])
    assert k.api.delete_photos(k.cid) == 3
    assert not k.photos()
    k.api.restore_trash(k.aid, k.a()["trash"][0]["id"])  # the text comes back, marked as without photo
    assert k.a()["submissions"][k.ids[0]]["transcript"] == "eins\n\nzwei"
    assert all(p["deleted"] for p in k.a()["pages"])


def test_a_damaged_assignment_does_not_keep_photos_from_being_deleted(k):
    other = library.create_assignment(k.cid, "Zweite", "", {"blocks": []})
    with library.editing(other["id"]) as a:
        library.add_page(a, k.img, k.img.read_bytes())
    for aid in (k.aid, other["id"]):
        (library.assignment_dir(aid) / "assignment.json").write_text("{ kaputt")
    assert k.api.delete_photos(k.cid) == 4 and not k.photos()


def test_a_photo_put_back_into_the_bin_stays_its_full_time_there(k):
    """Deleted long ago, taken out in time, then a state from the days in the bin is put back."""
    k.api.delete_page(k.aid, k.pids[0])
    with library.editing(k.aid) as a:
        a["trash"][0]["at"] -= 31 * 86400
    name = library.snapshot("daily")
    k.api.restore_trash(k.aid, k.a()["trash"][0]["id"])
    assert k.api.restore_snapshot(k.cid, name) == {"no_photo": 0, "to_bin": 1}
    k.api.get_assignment(k.aid)  # empties the bin of what is too old
    assert len(k.photos()) == 3 and len(k.a()["trash"]) == 1


def test_a_photo_deleted_twice_keeps_the_time_of_the_later_deletion(k):
    k.api.delete_page(k.aid, k.pids[0])
    with library.editing(k.aid) as a:
        a["trash"][0]["at"] -= 31 * 86400
    name = library.snapshot("daily")
    k.api.restore_trash(k.aid, k.a()["trash"][0]["id"])
    k.api.delete_page(k.aid, k.pids[0])
    k.api.restore_snapshot(k.cid, name)
    k.api.get_assignment(k.aid)
    assert len(k.photos()) == 3 and len(k.a()["trash"]) == 1


def test_pages_added_since_go_into_the_bin_and_are_counted_for_the_teacher(k):
    name = library.snapshot("daily")
    with library.editing(k.aid) as a:
        new = library.add_page(a, k.img, k.img.read_bytes())
        new.update(student_id=k.ids[1], text="vier", status="read")
    assert k.api.restore_snapshot(k.cid, name) == {"no_photo": 0, "to_bin": 1}
    assert [p["id"] for p in k.a()["pages"]] == k.pids
    k.api.restore_trash(k.aid, k.a()["trash"][0]["id"])
    assert library.page_path(k.a(), new["id"]).exists()
    assert k.a()["submissions"][k.ids[1]]["transcript"] == "drei\n\nvier"


def test_putting_back_can_be_undone_with_the_pages_added_since(k):
    name = library.snapshot("daily")
    with library.editing(k.aid) as a:
        library.add_page(a, k.img, k.img.read_bytes())
    before = k.a()
    k.api.restore_snapshot(k.cid, name)
    k.api.restore_snapshot(k.cid, next(s["name"] for s in library.snapshots() if s["reason"] == "before-restore"))
    assert k.a() == before and len(list(library.class_dir(k.cid).glob("*/pages/*.jpg"))) == 4


@pytest.mark.parametrize("which", ["class.json", "assignment.json"])
def test_when_a_file_cannot_be_replaced_the_class_stays_as_it_is(k, monkeypatch, which):
    from pathlib import Path
    name = library.snapshot("daily")
    k.api.update_class(k.cid, {"name": "S5 neu"})
    k.api.delete_page(k.aid, k.pids[0])
    before, cls, photos, real = k.a(), library.get_class(k.cid), sorted(k.photos()), Path.replace
    failed = []

    def in_use(self, target):
        if Path(target).name == which and not failed:
            failed.append(1)
            raise OSError("open in another program")
        return real(self, target)
    monkeypatch.setattr(Path, "replace", in_use)
    with pytest.raises(OSError):
        k.api.restore_snapshot(k.cid, name)
    assert (k.a(), library.get_class(k.cid), sorted(k.photos())) == (before, cls, photos)
    assert not list(library.root().rglob("*.tmp"))


def test_photos_added_since_a_damaged_assignment_go_into_the_bin_and_are_named(k):
    """Nobody can read which pages it listed: their photos are not left in the folder out of sight (#261)."""
    name = library.snapshot("daily")
    with library.editing(k.aid) as a:
        new = library.add_page(a, k.img, k.img.read_bytes())["id"]
    (library.assignment_dir(k.aid) / "assignment.json").write_text("{ kaputt")
    assert k.api.restore_snapshot(k.cid, name) == {"no_photo": 0, "to_bin": 1}
    [entry] = k.a()["trash"]
    assert [p["id"] for p in entry["pages"]] == [new]
    k.api.restore_trash(k.aid, entry["id"])
    assert library.page_path(k.a(), new).exists() and len(k.a()["pages"]) == 4
