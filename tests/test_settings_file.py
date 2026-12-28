"""The settings file is damaged, empty or cannot be read (#240): it is set aside, the last good copy is used, the teacher
is told once, and nothing is ever written over the only copy. Test data only."""
import json

import pytest

from penpal import config


@pytest.fixture(autouse=True)
def fresh(sandbox):
    config.problem_shown()


def _file(sandbox):
    return sandbox["config"] / "settings.json"


def _aside(sandbox):
    return list(sandbox["config"].glob("settings-defekt-*.json"))


@pytest.mark.parametrize("damage", [lambda s: s[:-20], lambda s: "", lambda s: "\x00" * len(s), lambda s: "[1]"],
                         ids=["cut off", "empty", "zeros", "no settings"])
def test_a_damaged_settings_file_is_set_aside_and_the_last_good_copy_is_used(sandbox, damage):
    f = _file(sandbox)
    config.update(encrypt=True, pin_hash="h", pin_salt="s")
    bad = damage(f.read_text())
    f.write_text(bad)
    config.update(ui_zoom=110)
    s = config.load()
    assert (s["library"], s["encrypt"], s["pin_hash"], s["ui_zoom"]) == (str(sandbox["library"]), True, "h", 110)
    assert [x.read_text() for x in _aside(sandbox)] == [bad]


def test_the_teacher_is_told_once_about_a_damaged_settings_file(sandbox):
    from penpal.app import Api
    config.update(ui_zoom=110)
    _file(sandbox).write_text("{")
    api = Api()
    for _ in range(2):  # kept until the window has shown it – others ask for the state, too
        assert api.get_state()["settings_problem"] == {"key": "err_settings_damaged", "file": _aside(sandbox)[0].name}
    api.settings_problem_shown()
    assert api.get_state()["settings_problem"] is None


def test_without_a_good_copy_the_defaults_are_used_and_the_teacher_is_told(sandbox):
    _file(sandbox).write_text('{"library": "/some')
    assert config.load()["ui_zoom"] == 100
    config.update(ui_zoom=110)
    assert config.problem()["key"] == "err_settings_defaults" and config.load()["ui_zoom"] == 110
    assert [x.read_text() for x in _aside(sandbox)] == ['{"library": "/some']


def test_a_settings_file_that_is_gone_comes_back_from_the_copy(sandbox):
    config.update(pin_hash="h")
    _file(sandbox).unlink()
    assert config.load()["pin_hash"] == "h" and config.problem()["key"] == "err_settings_gone"
    assert _file(sandbox).exists()


def test_a_first_start_is_not_a_problem(sandbox):
    _file(sandbox).unlink()
    assert config.load() == config.DEFAULTS and config.problem() is None


def test_settings_that_cannot_be_read_just_now_are_not_written_over(sandbox, monkeypatch):
    """Windows: a virus scanner holds the file open."""
    config.update(encrypt=True, pin_hash="h")
    before = _file(sandbox).read_bytes()
    config._cache.update(stamp=None, path=None)  # as at the start of PenPal
    real = config.Path.read_text

    def busy(self, *a, **kw):
        if self.name == "settings.json":
            raise PermissionError(13, "used by another process")
        return real(self, *a, **kw)
    with monkeypatch.context() as m:
        m.setattr(config.Path, "read_text", busy)
        assert config.load()["pin_hash"] == "h"
        with pytest.raises(PermissionError):
            config.update(ui_zoom=110)
        assert _file(sandbox).read_bytes() == before and config.problem()["key"] == "err_settings_unread"
    assert not _aside(sandbox) and config.update(ui_zoom=110)["pin_hash"] == "h"  # free again: saved as usual


def test_a_power_cut_at_any_moment_of_saving_leaves_the_old_or_the_new_settings(sandbox, monkeypatch):
    """Cut before each step that changes the disk, then started again."""
    import os

    class PowerCut(BaseException):
        pass
    config.update(ui_zoom=90, pin_hash="h")
    seen = set()
    for step in range(8):
        left = [step]

        def cut(real, left=left):
            def run(*a, **kw):
                if left[0] == 0:
                    raise PowerCut
                left[0] -= 1
                return real(*a, **kw)
            return run
        with monkeypatch.context() as m:
            m.setattr(os, "fsync", cut(os.fsync))
            m.setattr(config.Path, "replace", cut(config.Path.replace))
            try:
                config.update(ui_zoom=110)
            except PowerCut:
                pass
        config._cache.update(stamp=None)
        s = json.loads(_file(sandbox).read_text())
        assert s["pin_hash"] == "h" and config.load()["ui_zoom"] == s["ui_zoom"]
        seen.add(s["ui_zoom"])
        config.update(ui_zoom=90)
    assert seen == {90, 110} and config.problem() is None and not _aside(sandbox)


def test_a_damaged_file_is_set_aside_once_while_the_drive_is_full(sandbox, monkeypatch):
    config.update(pin_hash="h")
    _file(sandbox).write_text("{bro")
    real = config.write_safely

    def full(path, data, **kw):
        if path.name == "settings.json":
            raise OSError(28, "full")
        return real(path, data, **kw)
    with monkeypatch.context() as m:
        m.setattr(config, "write_safely", full)
        for _ in range(5):
            assert config.load()["pin_hash"] == "h"
        config.problem_shown()
        config.load()
        assert config.problem() is None                              # said once, not with every look
    assert len(_aside(sandbox)) == 1 and config.load()["pin_hash"] == "h" and _file(sandbox).read_text() != "{bro"
