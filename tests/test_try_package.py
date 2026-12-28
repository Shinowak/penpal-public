"""The finished package is tried the way a colleague has it before anything is published (#306, #311)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "try_package.py"
pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stand-in programs are scripts")


def program(file: Path, body: str) -> Path:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"#!{sys.executable}\nimport json, sys\n{body}")
    file.chmod(0o755)
    return file


def installed(tmp_path, ok=True, with_turbo=True, party=True, text="Klimadiagramm Palermo", licences=("PenPal", "turbo")):
    """A stand-in for an installed PenPal with its Turbo."""
    turbo = program(tmp_path / "turbo" / "penpal-turbo", f"""
for a in sys.argv[1:]:
    m = json.loads(a)
    print("a warning that is not JSON")
    print(json.dumps({{"ok": True, "party": {party}}} if m["cmd"] == "ping" else {{"ok": True, "lines": [{{"text": {text!r}}}]}}))
""")
    texts = {"PenPal": tmp_path / "LICENCES.txt", "turbo": tmp_path / "turbo" / "LICENCES.txt"}
    for k in licences:
        texts[k].write_text("texts")
    info = {"turbo": str(turbo) if with_turbo else None, "party": party, "licences": {k.lower(): str(texts[k]) for k in licences}}
    return program(tmp_path / "PenPal", f"""
out = sys.argv[1].partition("=")[2]
open(out, "w").write(json.dumps({{"ok": {ok}, "checks": {{}}, "info": {info!r}}}))
""")


def tried(app):
    return subprocess.run([sys.executable, str(SCRIPT), str(app)], capture_output=True, text=True)


def test_a_complete_package_passes(tmp_path):
    done = tried(installed(tmp_path))
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("fault, said", [
    ({"ok": False}, "self-test"), ({"with_turbo": False}, "Handschrift-Turbo"), ({"party": False}, "party"), ({"text": "###"}, "read"),
    ({"licences": ()}, "licence texts of PenPal"), ({"licences": ("PenPal",)}, "licence texts of the Handschrift-Turbo")])
def test_a_package_with_a_part_missing_or_not_working_fails_and_names_it(tmp_path, fault, said):
    done = tried(installed(tmp_path, **fault))
    assert done.returncode != 0
    assert said in done.stderr


def test_the_self_test_says_which_turbo_penpal_finds(sandbox, monkeypatch, tmp_path):
    from penpal import config, readers
    from penpal.__main__ import self_test
    turbo = tmp_path / "somewhere" / "turbo"
    turbo.mkdir(parents=True)
    (turbo / readers.TURBO_EXE).write_text("")
    config.update(turbo_dir=str(turbo))
    self_test(str(tmp_path / "out.json"))
    info = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["info"]
    assert info["turbo"] == str(turbo / readers.TURBO_EXE) and info["party"] is False
