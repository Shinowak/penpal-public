"""PenPal started twice (#249): the second start says that PenPal is open and ends – it neither reads nor clears anything in
the library. Real processes with the real start; only the window toolkit is a stand-in, so no window opens."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from penpal import config, engines, instance, storage, transcribe, vault

START = '''
import os, sys, time, types
sys.path.insert(0, %r)
from pathlib import Path
out = Path(sys.argv[1])
def window(title, url=None, html=None, js_api=None, **kw):
    out.with_suffix(".new").write_text(html or "PENPAL", encoding="utf-8"); out.with_suffix(".new").rename(out)
    return types.SimpleNamespace(events=types.SimpleNamespace(loaded=Event()))
class Event:
    def __iadd__(self, handler): return self
w = types.ModuleType("webview")
w.create_window = window
def start(*a, **kw):  # open until the test closes it
    while not out.with_suffix(".close").exists(): time.sleep(0.02)
w.start = start
sys.modules["webview"] = w
from penpal import readers
readers.turbo_dir = lambda: None
from penpal import __main__
sys.argv = ["penpal"]
__main__.main()
''' % str(Path(__file__).resolve().parents[1])


@pytest.fixture
def penpal(tmp_path):
    """penpal(name) starts it; .shown(): what its window shows; .close(): the teacher closes it"""
    started = []

    class P:
        def __init__(self, name):
            self.out = tmp_path / f"{name}.html"
            env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
            self.proc = subprocess.Popen([sys.executable, "-c", START, str(self.out)], env=env)
            started.append(self)

        def shown(self):
            end = time.time() + 20
            while not self.out.exists():
                assert time.time() < end and self.proc.poll() is None, "no window"
                time.sleep(0.02)
            return self.out.read_text(encoding="utf-8")

        def close(self):
            self.out.with_suffix(".close").touch()
            return self.proc.wait(20)
    yield P
    for p in started:
        if p.proc.poll() is None:
            p.proc.kill()
            p.proc.wait()


def test_the_second_start_says_so_and_leaves_the_running_import_alone(sandbox, penpal):
    first = penpal("first")
    assert first.shown() == "PENPAL"
    page = transcribe.pdf_temp_dir() / "pdf-x" / "S. 001.jpg"  # the first one is importing a scanned class
    page.parent.mkdir(parents=True)
    page.write_bytes(b"x")
    second = penpal("second")
    said = second.shown()
    assert "PenPal ist schon geöffnet" in said
    assert "anderen Computer" in said and str(sandbox["library"]) in said  # the folder may be shared by two computers
    assert second.close() == 0 and page.exists()
    assert first.proc.poll() is None  # it goes on


def test_after_a_crash_penpal_starts_as_always(sandbox, penpal):
    first = penpal("first")
    first.shown()
    assert "schon geöffnet" in penpal("second").shown()
    first.proc.kill()
    first.proc.wait()
    assert penpal("again").shown() == "PENPAL"


def test_a_start_right_after_closing_waits_for_the_end_of_the_first(sandbox):
    held = subprocess.Popen([sys.executable, "-c", "import sys, time; sys.path.insert(0, sys.argv[1]); from penpal import instance, library;"
                             "assert instance.take(library.root()); print('held', flush=True); time.sleep(0.5)",
                             str(Path(__file__).resolve().parents[1])], stdout=subprocess.PIPE)
    held.stdout.readline()
    assert not instance.take(sandbox["library"])
    assert instance.take(sandbox["library"], wait=5)
    held.wait()
    held.stdout.close()


def test_a_folder_that_cannot_be_locked_does_not_keep_penpal_from_starting(tmp_path, monkeypatch):
    def unsupported(f):
        raise OSError(95, "Operation not supported")
    monkeypatch.setattr(instance, "_lock", unsupported)
    assert instance.take(tmp_path)
    assert instance.take(tmp_path / "gone" / "library")


def test_moving_the_library_takes_the_lock_along(sandbox, tmp_path, monkeypatch):
    from penpal.app import Api
    old, new = sandbox["library"], tmp_path / "new"
    (old / "class").mkdir()
    (old / "class" / "class.json").write_text("{}")
    assert instance.take(old)
    monkeypatch.setattr(storage, "same_drive", lambda a, b: False)  # copied file by file
    Api()._runner.apply_places(lambda **kw: None, {"library": str(new)}, True)
    assert config.load()["library"] == str(new) and (new / "class" / "class.json").exists()
    assert not old.exists()
    assert _taken_elsewhere(new)


def test_the_library_is_not_moved_to_where_another_penpal_works(sandbox, tmp_path, monkeypatch):
    from penpal.app import Api
    old, new, told = sandbox["library"], tmp_path / "new", []
    (old / "class").mkdir()
    other = subprocess.Popen([sys.executable, "-c", "import sys, time; sys.path.insert(0, sys.argv[1]); from penpal import instance;"
                              "assert instance.take(sys.argv[2]); print('held', flush=True); time.sleep(60)",
                              str(Path(__file__).resolve().parents[1]), str(new)], stdout=subprocess.PIPE)
    other.stdout.readline()
    api = Api()
    monkeypatch.setattr(engines, "tell", lambda key, p=None: told.append(key))
    try:
        with pytest.raises(OSError):
            api._runner.apply_places(lambda **kw: None, {"library": str(new)}, True)
    finally:
        other.kill()
        other.wait()
        other.stdout.close()
    assert told == ["act_places_in_use"]
    assert config.load()["library"] == str(old) and (old / "class").exists()


def test_encrypting_the_library_keeps_the_lock(sandbox):
    assert instance.take(sandbox["library"])
    assert vault.convert_all(sandbox["library"], True) == (0, [])
    assert _taken_elsewhere(sandbox["library"])


def _taken_elsewhere(folder) -> bool:
    """Would a second PenPal find this folder in use?"""
    code = "import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from penpal import instance; sys.exit(0 if instance.take(Path(sys.argv[2])) else 7)"
    return subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[1]), str(folder)]).returncode == 7
