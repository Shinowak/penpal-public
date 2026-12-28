"""The Linux installer: an update that fails leaves the PenPal that is there as it was (#249). Python and pip are
stand-ins – nothing is downloaded, and the home folder is an empty one."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux installer")
INSTALLER = Path(__file__).resolve().parents[1] / "packaging" / "linux" / "install.sh"
# 'python3 -m venv <folder>' makes an environment whose pip works only while the file "online" is there
PYTHON = '''#!/bin/sh
if [ "$2" = venv ]; then
  for d; do :; done
  mkdir -p "$d/bin"
  printf '#!/bin/sh\\n[ -e "%s/online" ]\\n' "$(dirname "$0")" > "$d/bin/python"
  chmod +x "$d/bin/python"
fi
'''


@pytest.fixture
def pack(tmp_path):
    """pack.version(n, works): the archive the teacher unpacked; pack.online(yes); pack.install(); pack.runs(): what starts"""
    class P:
        dest, home, here = tmp_path / "app", tmp_path / "home", tmp_path / "pack"

        def version(self, n, works=True):
            shutil.rmtree(self.here / "PenPal", ignore_errors=True)
            (self.here / "PenPal" / "penpal").mkdir(parents=True)
            (self.here / "PenPal" / "penpal" / f"only_in_{n}.py").write_text("")
            (self.here / "PenPal" / "requirements.txt").write_text("")
            prog = self.here / "PenPal" / "PenPal"
            prog.write_text(f'#!/bin/sh\n[ -d "$(dirname "$0")/.venv" ] || exit 9\necho {n}\nexit {0 if works else 1}\n')

        def online(self, yes):
            (tmp_path / "online").touch() if yes else (tmp_path / "online").unlink(missing_ok=True)

        def install(self):
            return subprocess.run(["bash", str(self.here / "install.sh"), str(self.dest)], stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, env={**os.environ, "HOME": str(self.home), "PENPAL_PYTHON": str(tmp_path / "python3")})

        def runs(self):
            return subprocess.run([str(self.dest / "PenPal")], capture_output=True, text=True).stdout.strip()

        def files(self):
            return sorted(str(p.relative_to(self.dest)) for p in self.dest.rglob("*"))
    p = P()
    p.home.mkdir()
    p.here.mkdir()
    shutil.copy(INSTALLER, p.here / "install.sh")
    (p.here / "penpal.png").write_bytes(b"x")
    (tmp_path / "python3").write_text(PYTHON)
    (tmp_path / "python3").chmod(0o755)
    p.version(1)
    p.online(True)
    return p


def test_an_update_replaces_the_old_version_completely(pack):
    first = pack.install()
    assert first.returncode == 0, first.stderr
    assert pack.runs() == "1"
    pack.version(2)
    assert pack.install().returncode == 0
    assert pack.runs() == "2"
    assert [f for f in pack.files() if not f.startswith(".venv")] == [".penpal-install", "PenPal", "penpal", "penpal/only_in_2.py", "requirements.txt"]
    assert f'Exec="{pack.dest}/PenPal"' in (pack.home / ".local/share/applications/penpal.desktop").read_text()


@pytest.mark.parametrize("why", ["no internet", "self-test fails"])
def test_an_update_that_fails_leaves_the_old_version_and_can_be_repeated(pack, why):
    pack.install()
    before = pack.files()
    pack.version(2, works=why != "self-test fails")
    pack.online(why != "no internet")
    failed = pack.install()
    assert failed.returncode != 0 and "unverändert" in failed.stderr
    assert pack.files() == before and pack.runs() == "1"
    pack.version(2)
    pack.online(True)
    again = pack.install()
    assert again.returncode == 0, again.stderr
    assert pack.runs() == "2"


def test_a_first_installation_that_fails_can_be_repeated(pack):
    pack.online(False)
    failed = pack.install()
    assert failed.returncode != 0 and "unverändert" not in failed.stderr
    pack.online(True)
    assert pack.install().returncode == 0 and pack.runs() == "1"


def test_what_a_failed_update_of_an_older_installer_left_is_accepted(pack):
    """It deleted the old version first: program files without the mark of a finished installation."""
    pack.install()
    (pack.dest / ".penpal-install").unlink()
    assert pack.install().returncode == 0 and pack.runs() == "1"


def test_an_exchange_cut_off_by_a_power_failure_is_put_right(pack):
    pack.install()
    (pack.dest / ".penpal-old").mkdir()  # the old version was set aside, the new one is half in place
    for name in ("PenPal", ".venv", "requirements.txt"):
        (pack.dest / name).rename(pack.dest / ".penpal-old" / name)
    pack.online(False)
    assert pack.install().returncode != 0
    assert pack.runs() == "1"


def test_a_folder_with_other_files_is_never_touched(pack):
    pack.dest.mkdir()
    (pack.dest / "Noten.ods").write_text("x")
    assert pack.install().returncode != 0
    assert pack.files() == ["Noten.ods"]


def test_the_unpacked_archive_is_no_place_to_install_to(pack):
    pack.dest = pack.here / "PenPal"
    before = pack.files()
    refused = pack.install()
    assert refused.returncode != 0 and "eigenen Ordner" in refused.stderr
    assert pack.files() == before


def test_an_exchange_that_fails_halfway_leaves_nothing_of_the_new_version(pack, tmp_path, monkeypatch):
    pack.install()
    before = pack.files()
    pack.version(2)
    (pack.here / "PenPal" / "NEU.txt").write_text("")  # the old version has no such file
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "mv").write_text(f'#!/bin/sh\n/usr/bin/env -i /bin/mv "$@"\n[ "$1 $2" != "-t {pack.dest}" ]\n')  # all is there, yet it fails
    (shim / "mv").chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")
    failed = pack.install()
    assert failed.returncode != 0 and "unverändert" in failed.stderr
    assert pack.files() == before and pack.runs() == "1"
