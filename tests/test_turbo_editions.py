"""GitHub minutes (#96): a Handschrift-Turbo run by hand builds only the edition chosen – one, or all six."""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "turbo_editions.py"


def run(*args, stdin=None):
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, text=True)


def pick(edition):
    return run("matrix", edition)


def test_one_edition_chosen_builds_only_that_one():
    r = pick("linux")
    assert r.returncode == 0
    assert json.loads(r.stdout) == [{"os": "ubuntu-24.04", "kind": "linux", "exe": "penpal-turbo", "torch": "cpu"}]


def test_all_builds_the_six_editions_as_before():
    kinds = {e["kind"]: e for e in json.loads(pick("all").stdout)}
    assert sorted(kinds) == ["linux", "linux-amd", "linux-nvidia", "macos", "windows", "windows-nvidia"]
    assert kinds["windows-nvidia"] == {"os": "windows-latest", "kind": "windows-nvidia", "exe": "penpal-turbo.exe", "torch": "cu128"}
    assert kinds["linux-amd"]["torch"] == "rocm7.0" and kinds["macos"]["os"] == "macos-latest"


def test_an_unknown_edition_stops_with_a_clear_message():
    r = pick("amiga")
    assert r.returncode != 0 and "amiga" in r.stderr and "linux" in r.stderr


def releases_to_drop(releases):
    r = run("drop", stdin=json.dumps(releases))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def release(tag, day, *kinds):
    return {"tag_name": tag, "created_at": f"2026-12-{day:02d}T10:00:00Z",
            "assets": [{"name": f"PenPal-Handschrift-Turbo-{k}.zip"} for k in kinds]}


ALL = ("windows", "macos", "linux", "windows-nvidia", "linux-nvidia", "linux-amd")


def test_three_linux_runs_keep_the_only_windows_and_mac_editions():
    rel = [release("turbo-all", 1, *ALL)] + [release(f"turbo-l{i}", 2 + i, "linux") for i in range(3)]
    assert releases_to_drop(rel) == []


def test_a_release_goes_once_every_edition_in_it_is_there_three_times_newer():
    rel = [release("turbo-old", 1, "linux", "macos")] + [release(f"turbo-n{i}", 2 + i, "linux", "macos") for i in range(3)]
    assert releases_to_drop(rel) == ["turbo-old"]


def test_other_releases_are_never_touched():
    rel = [release("v0.2.0", 1, "linux")] + [release(f"turbo-n{i}", 2 + i, "linux") for i in range(3)]
    assert releases_to_drop(rel) == []


def test_a_turbo_release_without_any_edition_goes():
    rel = [release("turbo-empty", 1)] + [release(f"turbo-n{i}", 2 + i, "linux") for i in range(3)]
    assert releases_to_drop(rel) == ["turbo-empty"]


def newest_with(asset, releases):
    r = run("newest", asset, stdin=json.dumps(releases))
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_the_installer_takes_each_edition_from_its_own_newest_release():
    rel = [release("turbo-all", 1, *ALL), release("turbo-linux", 2, "linux")]
    rel[0]["assets"].append({"name": "PenPal-party-model.zip"})
    assert newest_with("PenPal-Handschrift-Turbo-windows.zip", rel) == "turbo-all"
    assert newest_with("PenPal-Handschrift-Turbo-linux.zip", rel) == "turbo-linux"
    assert newest_with("PenPal-party-model.zip", rel) == "turbo-all"
    assert newest_with("PenPal-Handschrift-Turbo-macos.zip", [release("turbo-l", 1, "linux")]) == ""


def test_the_choice_on_github_lists_exactly_the_editions_of_the_script():
    import re
    yml = (SCRIPT.parents[1] / ".github" / "workflows" / "build-turbo.yml").read_text(encoding="utf-8")
    options = re.search(r"options: \[(.*?)\]", yml).group(1).replace(" ", "").split(",")
    kinds = [e["kind"] for e in json.loads(pick("all").stdout)]
    assert sorted(options) == sorted(kinds + ["all"])


def test_without_an_edition_the_script_stops_instead_of_building_all():
    r = run("matrix")
    assert r.returncode != 0 and r.stdout == ""


def _unpack(folder):
    return subprocess.run([sys.executable, str(SCRIPT), "unpack", str(folder)], capture_output=True, text=True,
                          env={**os.environ, "PATH": ""})  # Windows on GitHub has no 'unzip' (#306)


def test_the_parts_are_unpacked_without_any_other_program(tmp_path):
    parts = tmp_path / "addons"
    parts.mkdir()
    with zipfile.ZipFile(parts / "PenPal-Handschrift-Turbo-linux.zip", "w") as z:
        program = zipfile.ZipInfo("turbo/penpal-turbo")
        program.create_system, program.external_attr = 3, 0o100755 << 16
        z.writestr(program, "program")
        link = zipfile.ZipInfo("turbo/_internal/lib.so")
        link.create_system, link.external_attr = 3, 0o120777 << 16
        z.writestr(link, "lib.so.1")
        z.writestr("turbo/_internal/lib.so.1", "library")
    with zipfile.ZipFile(parts / "PenPal-party-model.zip", "w") as z:
        z.writestr("party/config.json", "{}")
    done = _unpack(parts)
    assert done.returncode == 0, done.stderr
    assert (parts / "party" / "config.json").read_text() == "{}"
    assert (parts / "turbo" / "_internal" / "lib.so").read_text() == "library"
    assert sorted(p.name for p in parts.iterdir()) == ["party", "turbo"]
    if os.name != "nt":
        assert os.access(parts / "turbo" / "penpal-turbo", os.X_OK)
        assert (parts / "turbo" / "_internal" / "lib.so").is_symlink()


def test_a_damaged_part_stops_the_build(tmp_path):
    (tmp_path / "PenPal-Handschrift-Turbo-windows.zip").write_bytes(b"not a zip")
    done = _unpack(tmp_path)
    assert done.returncode != 0
    assert "PenPal-Handschrift-Turbo-windows.zip" in done.stderr


def test_for_windows_real_files_take_the_place_of_links(tmp_path):
    """The party model comes from Linux with links like '../../blobs/1a2b' – the Windows setup cannot be built from them."""
    parts = tmp_path / "addons"
    parts.mkdir()
    with zipfile.ZipFile(parts / "PenPal-party-model.zip", "w") as z:
        link = zipfile.ZipInfo("party/hf/models--x/snapshots/9f/config.json")
        link.create_system, link.external_attr = 3, 0o120777 << 16
        z.writestr(link, "../../blobs/1a2b")
        z.writestr("party/hf/models--x/blobs/1a2b", "{}")
        z.writestr("party/model.safetensors", "model")
    done = run("unpack", str(parts), "no-links")
    assert done.returncode == 0, done.stderr
    files = {str(p.relative_to(parts)): p for p in parts.rglob("*") if not p.is_dir()}
    assert sorted(files) == ["party/hf/models--x/snapshots/9f/config.json", "party/model.safetensors"]  # nothing twice
    config = files["party/hf/models--x/snapshots/9f/config.json"]
    assert config.read_text() == "{}" and not config.is_symlink()
