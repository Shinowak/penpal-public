"""No page lost, none twice (#25): whatever the teacher does with pages – give to a pupil, move, delete, bring back – every
page is there exactly once, its photo included; a save that breaks off leaves the last saved state. Test data only."""
import random

import pytest

from penpal import library
from penpal.app import Api


def _work(n=6):
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Anna", "Ben", "Cem"])
    a = library.create_assignment(c["id"], "KA", "", {"blocks": []})
    with library.editing(a["id"]) as aa:
        for i in range(n):
            p = library.add_page(aa, library.root() / f"IMG_{i}.jpg", b"photo %d" % i)
            p["text"] = f"text-{i}"
    return [s["id"] for s in c["students"]], a["id"], [p["id"] for p in aa["pages"]]


def _check(aid, ids):
    a = library.get_assignment(aid)
    live = [p["id"] for p in a["pages"]]
    binned = [p["id"] for e in a.get("trash", []) for p in e["pages"]]
    assert sorted(live + binned) == sorted(ids)
    folder = library.assignment_dir(aid) / "pages"
    for i, pid in enumerate(ids):                # the photo: where the page is, and nowhere else
        here, there = folder / f"{pid}.jpg", folder / "trash" / f"{pid}.jpg"
        if pid in binned:
            here, there = there, here
        assert here.read_bytes() == b"photo %d" % i and not there.exists()
    texts = {sid: sub.get("transcript", "").split("\n\n") for sid, sub in a["submissions"].items()}
    for p in a["pages"]:                         # the text: once with its own pupil, with nobody else
        with_it = [sid for sid, parts in texts.items() for x in parts if x == p["text"]]
        assert with_it == ([p["student_id"]] if p.get("student_id") else [])
    for pid in binned:
        assert all(f"text-{ids.index(pid)}" not in parts for parts in texts.values())


@pytest.mark.parametrize("seed", range(12))
def test_every_page_is_there_exactly_once_after_any_row_of_actions(sandbox, seed):
    pupils, aid, ids = _work()
    api, rnd = Api(), random.Random(seed)
    for _ in range(25):
        a = library.get_assignment(aid)
        live, binned = [p["id"] for p in a["pages"]], [e["id"] for e in a.get("trash", [])]
        act = rnd.choice(["assign", "assign", "move", "delete", "restore"])
        if act == "assign" and live:
            api.assign_page(aid, rnd.choice(live), rnd.choice([*pupils, None]))
        elif act == "move" and any(p.get("student_id") for p in a["pages"]):
            api.move_page(aid, rnd.choice([p["id"] for p in a["pages"] if p.get("student_id")]), rnd.choice([-1, 1]))
        elif act == "delete" and live:
            api.delete_page(aid, rnd.choice(live))
        elif act == "restore" and binned:
            api.restore_trash(aid, rnd.choice(binned))
        _check(aid, ids)


def _full_disk(path, data):
    """Stands in for a full disk: a part is written, then the error comes."""
    with open(path, "wb") as f:
        f.write(data[:20])
    raise OSError("disk full")


@pytest.mark.parametrize("action", ["assign", "move", "delete", "restore"])
def test_a_save_that_breaks_off_leaves_the_last_saved_state(sandbox, monkeypatch, action):
    pupils, aid, ids = _work(3)
    api = Api()
    for pid in ids:
        api.assign_page(aid, pid, pupils[0])
    api.delete_page(aid, ids[2])
    before = library.get_assignment(aid)
    act = {"assign": lambda: api.assign_page(aid, ids[0], pupils[1]), "move": lambda: api.move_page(aid, ids[0], 1),
           "delete": lambda: api.delete_page(aid, ids[0]), "restore": lambda: api.restore_trash(aid, before["trash"][0]["id"])}[action]
    with monkeypatch.context() as m:
        m.setattr(library.vault, "write_bytes", _full_disk)
        with pytest.raises(OSError):
            act()
    assert library.get_assignment(aid) == before
    _check(aid, ids)                             # the photos too are where the saved state says
    act()                                        # room again: the same action works
    _check(aid, ids)
