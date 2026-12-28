"""Moving the library to another folder (#240): what the teacher changes meanwhile comes along, a move that fails or is
cut off never splits the data, nothing in the new folder is written over. Test data only."""
import pytest

from penpal import config, library, pipeline, storage


@pytest.fixture
def w(sandbox, tmp_path, monkeypatch):
    from penpal.app import Api
    monkeypatch.setattr(pipeline.Runner, "submit", lambda self, k, l, fn, *a, **kw: fn(lambda **x: None, *a) or "job")
    c = library.create_class("7a", "history", "7", "de-1-6", ["Anna Berg"])
    a = library.create_assignment(c["id"], "Klima", "", {"blocks": []})
    with library.editing(a["id"]) as aa:
        pid = library.add_page(aa, library.root() / "p.jpg", b"photo" * 100)["id"]
    api = Api()
    return type("W", (), {"api": api, "r": api._runner, "cid": c["id"], "aid": a["id"], "pid": pid,
                          "old": library.root(), "new": tmp_path / "other drive"})()


def _other_drive(monkeypatch):
    monkeypatch.setattr(storage, "same_drive", lambda a, b: False)


def _move(w, meanwhile=lambda: None):
    done = []

    def report(**kw):
        if kw.get("step") == "move" and kw["done"] == kw["total"] and not done:
            done.append(1)
            meanwhile()
    w.r.apply_places(report, {"library": str(w.new)}, True)
    assert done


def _title(w):
    return library.get_assignment(w.aid)["title"]


def test_what_the_teacher_changes_while_the_library_moves_is_in_the_new_place(w, monkeypatch):
    _other_drive(monkeypatch)

    def meanwhile():
        with library.editing(w.aid) as a:
            a["title"] = "Klimawandel"
        library.create_class("7b", "history", "7", "de-1-6", ["Tim Weiß"])
    _move(w, meanwhile)
    assert library.root() == w.new and _title(w) == "Klimawandel"
    assert {c["name"] for c in library.list_classes()} == {"7a", "7b"}
    assert not w.old.exists() or not [f for f in w.old.rglob("*") if f.is_file()]


def test_what_the_teacher_deletes_while_the_library_moves_stays_deleted(w, monkeypatch):
    _other_drive(monkeypatch)
    _move(w, lambda: library.delete_class(w.cid))
    assert library.list_classes() == [] and not [f for f in w.new.rglob("*.jpg")]


def test_what_is_saved_into_the_old_place_at_the_last_moment_is_not_lost(w, monkeypatch):
    """Another thread had looked up the folder before the switch and saves just after it."""
    _other_drive(monkeypatch)
    real = config.update

    def update(**kw):
        out = real(**kw)
        if "library" in kw:
            (w.old / "late.json").write_text("{}")
        return out
    monkeypatch.setattr(config, "update", update)
    _move(w)
    assert (w.new / "late.json").read_text() == "{}" and not (w.old / "late.json").exists()


@pytest.mark.parametrize("same", [True, False], ids=["same drive", "other drive"])
def test_nothing_in_the_new_folder_is_written_over_and_the_teacher_is_told(w, monkeypatch, same):
    monkeypatch.setattr(storage, "same_drive", lambda a, b: same)
    w.new.mkdir()
    library.add_comment("aus diesem PenPal")
    (w.new / "textbausteine.json").write_text("other")
    w.r.apply_places(lambda **x: None, {"library": str(w.new)}, True)
    assert library.comments()[0]["text"] == "aus diesem PenPal"
    assert (w.new / "textbausteine (2).json").read_text() == "other"
    assert "act_places_aside" in str(w.api.notices())


def test_a_move_that_fails_halfway_leaves_everything_in_the_old_place(w, monkeypatch):
    """Windows: a file of the second class is open in Word, its folder cannot be renamed."""
    library.create_class("7b", "history", "7", "de-1-6", ["Tim Weiß"])
    real, n = storage.Path.rename, []

    def rename(self, to):
        n.append(self)
        if len(n) == 2:
            raise PermissionError(13, "open in another program")
        return real(self, to)
    with monkeypatch.context() as m:
        m.setattr(storage.Path, "rename", rename)
        with pytest.raises(PermissionError):
            w.r.apply_places(lambda **x: None, {"library": str(w.new)}, True)
    assert library.root() == w.old and len(library.list_classes()) == 2 and w.api.continue_interrupted() == []


def test_a_file_that_cannot_be_deleted_in_the_old_place_is_named_and_the_new_place_counts(w, monkeypatch):
    _other_drive(monkeypatch)
    real = storage.Path.unlink

    def unlink(self, **kw):
        if self.suffix == ".jpg" and w.old in self.parents:
            raise PermissionError(13, "open in another program")
        return real(self, **kw)
    monkeypatch.setattr(storage.Path, "unlink", unlink)
    _move(w)
    assert library.root() == w.new and _title(w) == "Klima" and "act_places_left" in str(w.api.notices())


class PowerCut(BaseException):
    pass


@pytest.mark.parametrize("same", [True, False], ids=["same drive", "other drive"])
@pytest.mark.parametrize("step", range(8))
def test_a_move_cut_off_at_any_step_is_finished_at_the_next_start(w, monkeypatch, same, step):
    """Cut before the n-th rename, copy or deletion, then started again."""
    from penpal.app import Api
    library.create_class("7b", "history", "7", "de-1-6", ["Tim Weiß"])
    monkeypatch.setattr(storage, "same_drive", lambda a, b: same)
    page = library.page_path(library.get_assignment(w.aid), w.pid).read_bytes()
    left = [step]

    def cut(real):
        def run(*a, **kw):
            if left[0] == 0:
                raise PowerCut
            left[0] -= 1
            return real(*a, **kw)
        return run
    with monkeypatch.context() as m:
        for name in ("rename", "unlink"):
            m.setattr(storage.Path, name, cut(getattr(storage.Path, name)))
        m.setattr(storage.shutil, "copy2", cut(storage.shutil.copy2))
        try:
            w.api.set_places({"library": str(w.new)})
            was_cut = False
        except PowerCut:
            was_cut = True
    switched = library.root() == w.new
    told = [x["key"] for x in Api().continue_interrupted()]
    assert told in ([], ["act_places_left"]) if switched else was_cut and told == ["act_places_resumed"]
    _all_in_the_new_place(w, page)


def _all_in_the_new_place(w, page):
    assert library.root() == w.new and {c["name"] for c in library.list_classes()} == {"7a", "7b"}
    assert library.page_path(library.get_assignment(w.aid), w.pid).read_bytes() == page
    assert not [f for f in w.new.rglob("*") if "(2)" in f.name or f.name.startswith(".penpal-umzug") or f.name.endswith(".umzug")]


def _files(folder):
    return sorted(str(f.relative_to(folder)) for f in folder.rglob("*") if f.is_file()) if folder.exists() else []


def _stopped_after_copying(w, how, act):
    """Everything is copied; the teacher does something; then the power fails or the drive is full."""
    def stop():
        act()
        raise how
    with pytest.raises(type(how)):
        _move(w, stop)


@pytest.mark.parametrize("how", [PowerCut(), OSError(28, "full")], ids=["cut off", "failed"])
def test_a_class_deleted_before_the_move_is_tried_again_does_not_come_back(w, monkeypatch, how):
    from penpal.app import Api
    _other_drive(monkeypatch)
    c2 = library.create_class("8b", "history", "8", "de-1-6", ["Ben Kurz"])
    w.new.mkdir()
    (w.new / "own.txt").write_text("the teacher's")

    def act():
        library.delete_class(c2["id"])
        with library.editing(w.aid) as a:
            a["title"] = "Neu"
    _stopped_after_copying(w, how, act)
    assert library.root() == w.old
    if isinstance(how, OSError):
        assert _files(w.new) == ["own.txt"]                          # nothing half copied stays behind
        w.api.set_places({"library": str(w.new)})
    else:
        assert [x["key"] for x in Api().continue_interrupted()] == ["act_places_resumed"]
    assert library.root() == w.new and [c["name"] for c in library.list_classes()] == ["7a"] and _title(w) == "Neu"
    assert not [f for f in _files(w.new) if "(2)" in f or f.startswith("8b")] and "act_places_aside" not in str(w.api.notices())
    assert (w.new / "own.txt").read_text() == "the teacher's"


def test_a_failed_move_gives_the_files_that_were_there_their_names_back(w, monkeypatch):
    _other_drive(monkeypatch)
    library.add_comment("aus diesem PenPal")
    w.new.mkdir()
    (w.new / "textbausteine.json").write_text("other")
    _stopped_after_copying(w, OSError(28, "full"), lambda: None)
    assert _files(w.new) == ["textbausteine.json"] and (w.new / "textbausteine.json").read_text() == "other"
    assert "act_places_undone" in str(w.api.notices())


def test_a_copy_that_cannot_be_removed_after_a_failed_move_is_named(w, monkeypatch):
    _other_drive(monkeypatch)
    real = storage.Path.unlink

    def unlink(self, **kw):
        if self.suffix == ".jpg" and w.new in self.parents:
            raise PermissionError(13, "open in another program")
        return real(self, **kw)
    with monkeypatch.context() as m:
        m.setattr(storage.Path, "unlink", unlink)
        _stopped_after_copying(w, OSError(28, "full"), lambda: None)
    assert library.root() == w.old and _title(w) == "Klima" and "act_places_partial" in str(w.api.notices())
    w.api.set_places({"library": str(w.new)})                        # later it works, and knows the copy as its own
    assert library.root() == w.new and not [f for f in _files(w.new) if "(2)" in f]


def test_undoing_goes_on_past_a_folder_that_is_stuck_and_the_next_start_finishes(w, monkeypatch):
    """Same drive: a folder cannot be renamed on, and another one not back either."""
    from penpal.app import Api
    library.create_class("7b", "history", "7", "de-1-6", ["Tim Weiß"])
    page = library.page_path(library.get_assignment(w.aid), w.pid).read_bytes()
    real = storage.Path.rename

    def rename(self, to):
        if self.name.startswith("7b") or self.parent == w.new and self.name.startswith("7a"):
            raise PermissionError(13, "open in another program")
        return real(self, to)
    with monkeypatch.context() as m:
        m.setattr(storage.Path, "rename", rename)
        with pytest.raises(OSError):
            w.r.apply_places(lambda **x: None, {"library": str(w.new)}, True)
        assert [c["name"] for c in library.list_classes()] == ["7b"]
        assert str(w.new) in str(w.api.notices()) and "act_places_split" in str(w.api.notices())
        assert [x["key"] for x in Api().continue_interrupted()] == ["act_places_split"]  # still open: said again
    assert [x["key"] for x in Api().continue_interrupted()] == ["act_places_resumed"]
    _all_in_the_new_place(w, page)


def test_paused_work_and_notices_survive_a_move_cut_off_while_renaming(w, monkeypatch):
    from penpal import notices
    from penpal.app import Api
    monkeypatch.setattr(notices, "_waiting", [])
    monkeypatch.setattr(notices, "_hold", False)
    w.api.add_notice("wz_bg_done", {"m": "x"})
    w.r.paused = [{"kind": "assess", "label": "assess", "fn": "assess_students", "args": [w.aid, []]}]
    w.r._paused_changed()
    real = storage.Path.rename

    def rename(self, to):
        if self.name == "paused.json":                               # hinweise has gone before it, paused.json after
            real(self, to)
            raise PowerCut
        return real(self, to)
    with monkeypatch.context() as m:
        m.setattr(storage.Path, "rename", rename)
        with pytest.raises(PowerCut):
            w.api.set_places({"library": str(w.new)})
    api = Api()
    api.add_notice("err_file_busy")
    assert api.continue_interrupted()[0]["key"] == "act_places_resumed"
    assert len(api._runner.paused) == 1 and "wz_bg_done" in str(api.notices())
    assert not [f for f in _files(w.new) if "(2)" in f]


def test_a_move_whose_drive_is_gone_is_not_resumed_into_an_empty_folder(w, monkeypatch):
    import shutil

    from penpal.app import Api
    _other_drive(monkeypatch)
    _stopped_after_copying(w, PowerCut(), lambda: None)
    shutil.rmtree(w.new)
    assert [x["key"] for x in Api().continue_interrupted()] == ["act_places_undone"]
    assert library.root() == w.old and not w.new.exists() and _title(w) == "Klima"
