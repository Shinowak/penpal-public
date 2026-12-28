"""Encryption (#25): switched on and off again, every stored file is the same as before; without the key nothing can be
read, and a wrong key is refused instead of making the data unreadable. Test data only."""
import pytest
from cryptography.exceptions import InvalidTag

from penpal import config, library, vault


@pytest.fixture
def key(sandbox):
    vault._cache.clear()   # the key of another test must not be used here
    vault.create_key()
    yield
    vault._cache.clear()


def _class_with_a_page():
    c = library.create_class("7a", "history", "7", "de-1-6", ["Änne Öztürk"])
    a = library.create_assignment(c["id"], "KA 1", "", {"blocks": []})
    src = library.root() / "photo.jpg"
    with library.editing(a["id"]) as aa:
        pid = library.add_page(aa, src, bytes(range(256)) * 40)["id"]
        aa["pages"][0]["text"] = "Der Käse reift im Römerkeller."
    return c, a["id"], pid


def _stored():
    return {str(f.relative_to(library.root())): f.read_bytes() for f in library.root().rglob("*") if f.is_file()}


def test_encrypting_and_decrypting_gives_back_exactly_the_same_files(key):
    c, aid, pid = _class_with_a_page()
    before = _stored()
    n, failed = vault.convert_all(library.root(), True)
    assert (n, failed) == (len(before), [])
    locked = _stored()
    assert locked.keys() == before.keys()
    assert all(b.startswith(vault.MAGIC) for b in locked.values())
    assert not any("Römerkeller".encode() in b or "Öztürk".encode() in b for b in locked.values())
    a = library.get_assignment(aid)                                  # PenPal itself still reads everything
    assert a["pages"][0]["text"] == "Der Käse reift im Römerkeller."
    assert vault.read_bytes(library.page_path(a, pid)) == bytes(range(256)) * 40
    assert vault.convert_all(library.root(), False) == (len(before), [])
    assert _stored() == before


def test_what_is_saved_while_encryption_is_on_is_encrypted(key):
    config.update(encrypt=True)
    c, aid, pid = _class_with_a_page()
    a = library.get_assignment(aid)
    stored = [library.assignment_dir(aid) / "assignment.json", library.class_dir(c["id"]) / "class.json", library.page_path(a, pid)]
    assert all(vault.is_encrypted(f) for f in stored)
    assert a["pages"][0]["text"] == "Der Käse reift im Römerkeller." and vault.read_bytes(stored[2]) == bytes(range(256)) * 40


def test_switching_on_twice_changes_nothing_the_second_time(key):
    _class_with_a_page()
    vault.convert_all(library.root(), True)
    locked = _stored()
    assert vault.convert_all(library.root(), True) == (0, [])
    assert _stored() == locked


def test_a_changed_file_is_named_and_stays_while_the_others_are_decrypted(key):
    _class_with_a_page()
    vault.convert_all(library.root(), True)
    bad = next(library.root().rglob("*.jpg"))
    broken = bad.read_bytes()[:-1] + bytes([bad.read_bytes()[-1] ^ 1])
    bad.write_bytes(broken)
    n, failed = vault.convert_all(library.root(), False)
    assert failed == [str(bad.relative_to(library.root()))] and bad.read_bytes() == broken
    assert n == len(_stored()) - 1


def test_a_wrong_key_is_refused_and_the_saved_key_opens_the_data_again(key, tmp_path):
    c, aid, _ = _class_with_a_page()
    vault.convert_all(library.root(), True)
    saved = vault.export_key(str(tmp_path))
    wrong = tmp_path / "wrong.key"
    wrong.write_bytes(b"\x01" * 32)
    with pytest.raises(InvalidTag):
        vault.import_key(str(wrong), library.root())
    vault._cache.clear()                                             # read from the disk again, as after a new start
    assert library.get_assignment(aid)["pages"]                      # the old key is still in place
    vault._key_file().unlink()                                       # e.g. a new computer: only data and saved key
    vault._cache.clear()
    vault.import_key(saved, library.root())
    assert library.get_assignment(aid)["pages"][0]["text"] == "Der Käse reift im Römerkeller."


def test_a_backup_with_a_password_opens_only_with_that_password():
    locked = vault.lock_with_password(b"class data", "Sommer 2027")
    assert b"class data" not in locked and vault.unlock_with_password(locked, "Sommer 2027") == b"class data"
    with pytest.raises(InvalidTag):
        vault.unlock_with_password(locked, "sommer 2027")


# ------------------------------------------------------------------ the key is not on this computer (#240)

@pytest.fixture
def quiet(monkeypatch):
    """Jobs of the window run at once, in the test's own thread."""
    from penpal import pipeline
    monkeypatch.setattr(pipeline.Runner, "submit", lambda self, k, l, fn, *a, **kw: fn(lambda **x: None, *a) or "job")


def _start_again():
    from penpal.app import Api
    vault._cache.clear()
    return Api()


def _other_computer(saved=None):
    """Only the library came along: fresh settings, no key."""
    for f in config.config_dir().glob("data*.key"):
        f.unlink()
    config.save({k: v for k, v in config.load().items() if not k.startswith("encrypt")})
    return _start_again()


@pytest.fixture
def moved_here(key, quiet, tmp_path):
    """An encrypted library on another computer, and the key the teacher saved."""
    c, aid, _ = _class_with_a_page()
    config.update(encrypt=True)
    vault.convert_all(library.root(), True)
    saved = vault.export_key(str(tmp_path))
    return type("M", (), {"api": _other_computer(), "saved": saved, "aid": aid, "cid": c["id"]})()


def test_an_encrypted_library_on_a_new_computer_asks_for_the_key(moved_here):
    assert moved_here.api.get_state()["key_missing"]


def test_encryption_cannot_be_switched_while_the_key_is_missing(moved_here):
    before = _stored()
    for on in (True, False):
        assert moved_here.api.set_encryption(on) == {"ok": False, "key": "enc_key_first"}
    assert not list(config.config_dir().glob("data*.key")) and not config.load().get("encrypt") and _stored() == before


def _load_key(api, monkeypatch, path):
    monkeypatch.setattr(api, "_file_dialog", lambda *a, **k: [str(path)])
    return api.import_key()


def test_with_the_saved_key_everything_is_there_again_and_stays_encrypted(moved_here, monkeypatch):
    api = moved_here.api
    assert _load_key(api, monkeypatch, moved_here.saved) == {"ok": True}
    assert not api.get_state()["key_missing"]
    assert api.list_classes()[0]["students"][0]["name"] == "Änne Öztürk"
    assert api.continue_interrupted() == []                          # nothing was cut off: no such message
    assert api.encryption_state() == {"on": True, "key": True, "todo": None, "failed": 0}
    library.create_class("7b", "history", "7", "de-1-6", ["Tim Weiß"])
    assert all(vault.is_encrypted(f) for f in library.root().glob("*/class.json"))


def test_paused_work_is_kept_until_the_key_is_there(key, quiet, tmp_path, monkeypatch):
    _class_with_a_page()
    config.update(encrypt=True)
    vault.convert_all(library.root(), True)
    vault.write_text(library.root() / "paused.json", '[{"kind": "assess", "label": "assess", "fn": "assess", "args": []}]')
    saved = vault.export_key(str(tmp_path))
    api = _other_computer()
    st = api.get_state()
    assert st["paused_problem"] is None and not list(library.root().glob("paused-unreadable*"))
    assert _load_key(api, monkeypatch, saved)["ok"] and len(api.get_state()["paused"]) == 1


def test_a_key_that_belongs_to_other_data_does_not_count_and_is_kept(moved_here, monkeypatch):
    """A second key was made on the new computer: the saved one is still taken, and neither is ever lost."""
    vault.create_key()
    second = (config.config_dir() / "data.key").read_bytes()
    api = _start_again()
    assert api.get_state()["key_missing"] and not api.set_encryption(True)["ok"]
    assert _load_key(api, monkeypatch, moved_here.saved)["ok"] and api.list_classes()
    assert second in [f.read_bytes() for f in config.config_dir().glob("data-*.key")]


def test_data_locked_with_two_keys_opens_with_both_and_ends_up_under_the_saved_one(moved_here, monkeypatch, tmp_path):
    """As the bug left it: old files under the saved key, new ones under a second key."""
    vault.create_key()
    config.update(encrypt=True)
    with monkeypatch.context() as m:
        m.setattr(vault, "key_missing", lambda root: False)
        library.create_class("7b", "history", "7", "de-1-6", ["Tim Weiß"])
    api = _start_again()
    assert [c["name"] for c in api.list_classes()] == ["7b"] and len(api.broken_files()) == 1  # named, the rest stays usable
    assert _load_key(api, monkeypatch, moved_here.saved)["ok"]
    assert {c["name"] for c in api.list_classes()} == {"7a", "7b"}
    for f in config.config_dir().glob("data-*.key"):  # another computer once more: only the saved key comes along
        f.unlink()
    assert {c["name"] for c in _start_again().list_classes()} == {"7a", "7b"}


def test_one_damaged_class_does_not_ask_for_a_key(key, quiet):
    _class_with_a_page()
    config.update(encrypt=True)
    vault.convert_all(library.root(), True)
    f = next(library.root().glob("*/class.json"))
    f.write_bytes(f.read_bytes()[:-1])
    api = _start_again()
    assert not api.get_state()["key_missing"] and api.list_classes() == [] and len(api.broken_files()) == 1


def test_a_half_written_key_is_no_key_and_is_kept(moved_here):
    f = config.config_dir() / "data.key"
    f.write_bytes(b"half")
    api = _start_again()
    assert api.get_state()["key_missing"]
    vault.create_key()
    assert len(f.read_bytes()) == 32 and [x.read_bytes() for x in config.config_dir().glob("data-*.key")] == [b"half"]


def test_a_saved_key_does_not_replace_another_one_on_the_stick(key, tmp_path):
    stick = tmp_path / "stick"
    stick.mkdir()
    (stick / "PenPal-Schluessel.key").write_bytes(b"\x01" * 32)
    new = vault.export_key(str(stick))
    assert new == vault.export_key(str(stick)) and len(list(stick.iterdir())) == 2
    assert (stick / "PenPal-Schluessel.key").read_bytes() == b"\x01" * 32


# ------------------------------------------------------------------ switching cut off halfway (#240)

class PowerCut(BaseException):
    pass


def _cut_after_two_files(api, monkeypatch, on):
    real = vault.convert_all

    def cut(root, now, progress=None, lock=None):
        def stop(i, n):
            if i == 2:
                raise PowerCut
        return real(root, now, stop, lock)
    with monkeypatch.context() as m:
        m.setattr(vault, "convert_all", cut)
        with pytest.raises(PowerCut):
            api.set_encryption(on)


@pytest.mark.parametrize("on", [True, False])
def test_switching_cut_off_is_noticed_continued_and_told(sandbox, quiet, monkeypatch, on):
    c, aid, pid = _class_with_a_page()
    api = _start_again()
    if not on:
        api.set_encryption(True)
        assert api.encryption_state()["on"]
    _cut_after_two_files(api, monkeypatch, on)
    api = _start_again()
    st = api.encryption_state()
    assert (st["on"], st["todo"]) == (False, "on" if on else "off")
    assert api.get_assignment(aid)["pages"]                          # everything can be read all the time
    assert [x["key"] for x in api.continue_interrupted()] == ["enc_resumed_on" if on else "enc_resumed_off"]
    assert (api.encryption_state()["on"], api.encryption_state()["todo"]) == (on, None)
    assert not vault.any_file(library.root(), encrypted=not on)
    assert api.continue_interrupted() == []


def test_an_encryption_cut_off_before_this_was_noted_is_found_too(key, quiet):
    _class_with_a_page()
    config.update(encrypt=True)                                      # as an earlier PenPal left it: on, nothing converted
    api = _start_again()
    assert [x["key"] for x in api.continue_interrupted()] == ["enc_resumed_on"] and not vault.any_file(library.root(), encrypted=False)


def test_the_state_of_the_window_does_not_search_the_library_every_time(key, monkeypatch):
    c, aid, _ = _class_with_a_page()
    api = _start_again()
    api.get_state()
    monkeypatch.setattr(vault, "_candidates", lambda root: pytest.fail("searched again"))
    assert not api.get_state()["key_missing"]


def test_a_photo_is_replaced_whole_or_not_at_all(key, monkeypatch):
    c, aid, pid = _class_with_a_page()
    f = library.page_path(library.get_assignment(aid), pid)
    before = f.read_bytes()

    def cut(fd):
        raise PowerCut
    monkeypatch.setattr("os.fsync", cut)
    with pytest.raises(PowerCut):
        vault.write_bytes(f, b"new")
    assert f.read_bytes() == before


def test_saved_states_open_without_a_key_once_encryption_is_off(key, quiet, monkeypatch):
    c, aid, _ = _class_with_a_page()
    api = _start_again()
    api.set_encryption(True)
    api.set_encryption(False)                                        # its saved state was made while encrypted
    name = max(s["name"] for s in api.list_snapshots(c["id"]))
    api = _other_computer()
    api.restore_snapshot(c["id"], name)
    assert library.get_assignment(aid)["pages"][0]["text"] == "Der Käse reift im Römerkeller."


# ------------------------------------------------------------------ an encrypted library stays encrypted (#240)

def test_an_encrypted_library_chosen_in_the_settings_asks_for_its_key_and_takes_nothing_readable(moved_here, monkeypatch, tmp_path):
    enc, fresh = library.root(), tmp_path / "fresh"
    fresh.mkdir()
    config.update(library=str(fresh))
    api = _start_again()
    assert not api.get_state()["key_missing"]
    library.create_class("new", "history", "7", "de-1-6", ["Tim Weiß"])
    api._runner.apply_places(lambda **k: None, {"library": str(enc)}, True)
    assert api.get_state()["key_missing"]
    before = _stored()
    with pytest.raises(vault.KeyMissing):
        library.create_class("9x", "history", "9", "de-1-6", ["Neu Hier"])
    assert {k for k in _stored() if k.endswith("class.json")} == {k for k in before if k.endswith("class.json")}
    assert _load_key(api, monkeypatch, moved_here.saved)["ok"]
    api.continue_interrupted()                                       # what came along readable is encrypted, too
    assert not vault.any_file(enc, encrypted=False) and api.encryption_state()["on"]
    assert {c["name"] for c in api.list_classes()} == {"7a", "new"}


def test_loading_the_key_keeps_the_library_encrypted_although_it_was_switched_off_here_before(moved_here, monkeypatch):
    config.update(encrypt=False, encrypt_todo=False)
    api = _start_again()
    assert _load_key(api, monkeypatch, moved_here.saved) == {"ok": True, "note": "enc_stays_on"}
    library.create_class("7b", "history", "7", "de-1-6", ["Tim Weiß"])
    assert api.encryption_state()["on"] and not vault.any_file(library.root(), encrypted=False)


@pytest.mark.parametrize("on", [True, False])
def test_a_file_that_cannot_be_converted_is_named_once_and_does_not_block_the_switch(key, quiet, monkeypatch, on):
    _class_with_a_page()
    api = _start_again()
    if not on:
        api.set_encryption(True)
    real = config.write_safely

    def write(path, data, **kw):
        if str(path).endswith(".jpg"):
            raise PermissionError(13, "read-only")
        return real(path, data, **kw)
    monkeypatch.setattr(config, "write_safely", write)
    api.set_encryption(on)
    st = api.encryption_state()
    assert (st["on"], st["todo"], st["failed"]) == (on, None, 1)
    told = [n for s in api.notices()["sessions"] for n in s["items"] if n["key"] == "enc_failed"]
    assert len(told) == 1 and ".jpg" in told[0]["p"]["files"]
    assert _start_again().continue_interrupted() == []
    api.set_encryption(not on)
    assert api.encryption_state()["on"] is (not on)


def test_encrypting_stops_when_the_drive_is_full_and_goes_on_at_the_next_start(key, quiet, monkeypatch):
    _class_with_a_page()
    api = _start_again()
    real = config.write_safely

    def full(path, data, **kw):
        if kw.get("part") == ".conv":
            raise OSError(28, "full")
        return real(path, data, **kw)
    with monkeypatch.context() as m:
        m.setattr(config, "write_safely", full)
        with pytest.raises(OSError):
            api.set_encryption(True)
    api = _start_again()
    assert api.encryption_state()["todo"] == "on"
    assert [x["key"] for x in api.continue_interrupted()] == ["enc_resumed_on"] and api.encryption_state()["on"]


def test_choosing_an_encrypted_library_whose_key_is_here_switches_encryption_on_and_says_so(key, quiet, tmp_path):
    _class_with_a_page()
    config.update(encrypt=True)
    vault.convert_all(library.root(), True)
    enc, fresh = library.root(), tmp_path / "fresh"
    fresh.mkdir()
    config.update(library=str(fresh), encrypt=False, encrypt_todo=False)
    api = _start_again()
    library.create_class("new", "history", "7", "de-1-6", ["Tim Weiß"])
    api.set_places({"library": str(enc)})
    library.create_class("7b", "history", "7", "de-1-6", ["Ben Kurz"])
    assert api.encryption_state()["on"] and not vault.any_file(enc, encrypted=False)
    assert "enc_on_here" in str(api.notices()) and {c["name"] for c in api.list_classes()} == {"7a", "7b", "new"}


def test_moving_to_an_ordinary_folder_leaves_encryption_off(key, quiet, tmp_path):
    _class_with_a_page()
    config.update(encrypt=False, encrypt_todo=False)
    api = _start_again()
    api.set_places({"library": str(tmp_path / "other")})
    assert not api.encryption_state()["on"] and not vault.any_file(library.root(), encrypted=True)
