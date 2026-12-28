"""Every test runs with its own empty settings and library – never the teacher's real data."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# before PenPal is imported anywhere: the engine address is read once at import time – tests must never reach the
# real AI (it would load models into the graphics memory)
os.environ["PENPAL_OLLAMA_URL"] = "http://127.0.0.1:1"
os.environ["PENPAL_MAGNITUDE_URL"] = os.environ["PENPAL_STRATA_URL"] = "http://127.0.0.1:1"
# and what is left when a test's own sandbox (below) is taken down: background jobs may end later, and the log is written
# when Python ends – both then find this empty library, never the teacher's real one
_after = tempfile.TemporaryDirectory(prefix="penpal-tests-", ignore_cleanup_errors=True)
(Path(_after.name) / "penpal").mkdir()
(Path(_after.name) / "library").mkdir()
(Path(_after.name) / "penpal" / "settings.json").write_text(json.dumps({"library": str(Path(_after.name) / "library"), "language": "de"}))
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _after.name
# nor the AI engines installed on this computer: a test once started the real Magnitude, which then ran on for hours
REAL_HOME = Path.home()
os.environ["HOME"] = os.environ["USERPROFILE"] = os.environ["LOCALAPPDATA"] = _after.name
_which = shutil.which
shutil.which = lambda cmd, *a, **k: None if Path(cmd).stem in ("ollama", "magnitude", "strata") else _which(cmd, *a, **k)
if sys.platform == "darwin":
    from penpal import config as _config
    _config.config_dir = lambda: Path(_after.name) / "penpal"


@pytest.fixture(autouse=True)
def no_installed_turbo(monkeypatch):
    """A Handschrift-Turbo built or unpacked next to PenPal on this computer is never used by the tests (it would
    read every test page for real and slow the suite from 1 to 3+ minutes); only a folder a test sets itself counts."""
    from penpal import config, readers

    def only_set():
        d = config.load().get("turbo_dir")
        return Path(d) if d and (Path(d) / readers.TURBO_EXE).is_file() else None
    only_set.real = readers.turbo_dir  # for the test of the search itself
    monkeypatch.setattr(readers, "turbo_dir", only_set)


@pytest.fixture(autouse=True)
def opens_nothing(tmp_path_factory, monkeypatch):
    """Tests never open a window on this computer: no browser, no mail draft, no folder. What would have been opened by
    PenPal (webbrowser, xdg-open, open, startfile) ends here; the mail button's test used to open a real draft."""
    import webbrowser
    opened = []
    for name in ("open", "open_new", "open_new_tab"):
        monkeypatch.setattr(webbrowser, name, lambda url, *a, **k: opened.append(url) or True)
    shim = tmp_path_factory.mktemp("no-programs")
    for name in ("xdg-open", "open"):
        f = shim / name
        f.write_text("#!/bin/sh\nexit 0\n")
        f.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setattr(os, "startfile", lambda p, *a: opened.append(p), raising=False)
    return opened


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    cfg = tmp_path / "config"
    (cfg / "penpal").mkdir(parents=True)
    lib = tmp_path / "library"
    lib.mkdir()
    (cfg / "penpal" / "settings.json").write_text(json.dumps({"library": str(lib), "language": "de"}))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    monkeypatch.setenv("APPDATA", str(cfg))  # Windows
    monkeypatch.setenv("PENPAL_OLLAMA_URL", "http://127.0.0.1:1")  # no AI in tests
    from penpal import config
    if sys.platform == "darwin":
        monkeypatch.setattr(config, "config_dir", lambda: cfg / "penpal")
    return {"config": cfg / "penpal", "library": lib}
