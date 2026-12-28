"""Every part that comes with PenPal is named with its licence, and the licence texts are in the packages (#314)."""
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def required() -> set[str]:
    """What requirements.txt installs, on every system."""
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return {norm(re.match(r"[\w.-]+", x).group()) for x in lines if re.match(r"\w", x)}


def named(rows) -> set[str]:
    return {norm(n) for r in rows for n in re.split(r" · | \+ ", r["name"])}


def test_about_penpal_names_every_library_of_every_system(sandbox, monkeypatch):
    from penpal.app import Api
    seen = set()
    for system in ("win32", "darwin", "linux"):
        monkeypatch.setattr(sys, "platform", system)
        rows = Api().about_parts()["parts"]
        assert all(r["licence"] and r["use"]["de"] and r["use"]["en"] for r in rows)
        seen |= named(rows)
    assert {n for n in required() if not n.startswith("winrt-")} <= seen
    assert "pywinrt" in seen  # the winrt-… packages are one project


def test_about_penpal_names_what_the_libraries_bring_along(sandbox):
    from penpal.app import Api
    wanted, todo = set(), [n for n in required()]
    while todo:
        n = todo.pop()
        try:
            needs = metadata.distribution(n).requires or []
        except metadata.PackageNotFoundError:
            continue  # a library of another system
        for r in needs:
            if "extra ==" in r or ("sys_platform" in r and f'"{sys.platform}"' not in r) or "python_version <" in r:
                continue
            m = norm(re.match(r"[\w.-]+", r).group())
            if m not in wanted:
                wanted.add(m)
                todo.append(m)
    assert wanted, "nothing found: the test would prove nothing"
    assert wanted <= named(Api().about_parts()["parts"])


def test_the_models_that_come_along_credit_their_authors(sandbox):
    from penpal.app import Api
    by = {r["name"]: r for r in Api().about_parts()["parts"]}
    assert by["McCATMuS"]["licence"] == "CC-BY-4.0" and "Chagué" in by["McCATMuS"]["by"]
    assert by["McCATMuS"]["url"] == "https://doi.org/10.5281/zenodo.13788177"
    assert "Kiessling" in by["party"]["by"] and by["party"]["licence"] == "Apache-2.0"
    assert by["bytellama-43m"]["licence"] == "Apache-2.0" and by["Swin Transformer"]["licence"] == "MIT"


def test_the_windows_setup_names_the_same_libraries():
    for lang in ("de", "en"):
        text = norm((ROOT / "packaging" / "windows" / f"info-{lang}.txt").read_text(encoding="utf-8"))
        missing = {n for n in required() if n not in text and not n.startswith(("winrt-", "pyobjc-"))}
        assert not missing, (lang, missing)
        for said in ("LGPL", "Kraken", "PyTorch", "McCATMuS (CC-BY-4.0, Alix Chagué)", "party", "bytellama", "Swin Transformer"):
            assert norm(said) in text, (lang, said)  # what the setup installs with the Handschrift-Turbo


# ---- the licence texts are collected while a package is built (tools/collect_licences.py)
def library(site: Path, name: str, licence: str, text: str | None):
    """A library as pip installs it, with or without its licence text."""
    d = site / f"{name}-1.0.dist-info"
    (d / "licenses").mkdir(parents=True)
    (d / "METADATA").write_text(f"Metadata-Version: 2.4\nName: {name}\nVersion: 1.0\nLicense-Expression: {licence}\n")
    files = [f"{d.name}/METADATA,,"]
    if text:
        (d / "licenses" / "LICENSE").write_text(text)
        files.append(f"{d.name}/licenses/LICENSE,,")
    (d / "RECORD").write_text("\n".join(files) + "\n")


def collect(tmp_path, *more):
    out = tmp_path / "LICENCES.txt"
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "collect_licences.py"), str(out), "--site", str(tmp_path / "site"), *more],
                          capture_output=True, text=True, encoding="utf-8")
    return done, out.read_text(encoding="utf-8") if out.is_file() else ""


def test_the_licence_text_of_every_library_is_in_the_file(tmp_path):
    library(tmp_path / "site", "colourful", "MIT", "Copyright Ada: do as you like")
    library(tmp_path / "site", "counting", "BSD-3-Clause", "Copyright Emmy: keep this notice")
    done, text = collect(tmp_path)
    assert done.returncode == 0, done.stderr
    assert "colourful 1.0" in text and "Copyright Ada: do as you like" in text
    assert "counting 1.0" in text and "Copyright Emmy: keep this notice" in text
    assert "PYTHON SOFTWARE FOUNDATION LICENSE" in text  # Python itself comes along, too


def test_a_library_without_its_licence_text_stops_the_build_and_is_named(tmp_path):
    library(tmp_path / "site", "colourful", "MIT", "Copyright Ada: do as you like")
    library(tmp_path / "site", "wordless", "MIT", None)
    done, text = collect(tmp_path)
    assert done.returncode != 0 and "wordless" in done.stderr and not text


def test_a_text_the_project_itself_left_out_is_kept_in_the_repository(tmp_path):
    library(tmp_path / "site", "proxy_tools", "MIT", None)
    done, text = collect(tmp_path)
    assert done.returncode == 0, done.stderr
    assert "Werkzeug" in text


@pytest.mark.parametrize("licence, may", [
    ("GPL-3.0-or-later", False), ("AGPL-3.0-only", False), ("gpl-3.0", False), ("GNU GENERAL PUBLIC LICENSE", False),
    ("GPL-3.0-only AND (MIT OR Apache-2.0)", False), ("LGPL-3.0-or-later", True), ("GPL-2.0-only OR MIT", True)])
def test_a_library_under_the_gpl_stops_the_build(tmp_path, licence, may):
    library(tmp_path / "site", "strict", licence, "the text")
    done, _ = collect(tmp_path)
    assert (done.returncode == 0) is may
    assert may or "strict" in done.stderr


def test_a_gpl_library_packed_inside_another_one_stops_the_build(tmp_path):
    """pillow-heif calls itself BSD; that x265 (GPL) is in it stands only in its text about the bundled libraries."""
    library(tmp_path / "site", "photos", "BSD-3-Clause", "Name: libheif\nLicense: LGPLv3\n\nName: x265\nLicense: GPLv2\nFiles: libx265.so\n")
    done, _ = collect(tmp_path)
    assert done.returncode != 0 and "photos" in done.stderr


def test_the_compilers_own_libraries_may_come_along(tmp_path):
    library(tmp_path / "site", "sums", "BSD-3-Clause", "Name: GCC runtime library\nLicense: GPL-3.0-or-later WITH GCC-exception-3.1\n")
    assert collect(tmp_path)[0].returncode == 0


@pytest.mark.parametrize("file, may", [("_internal/libreadline.so.8", False), ("_internal/libgdbm.so.6", False), ("_internal/libpng16.so.16", True)])
def test_a_gpl_file_from_the_build_computer_stops_the_build(tmp_path, file, may):
    """PyInstaller copies such files from the system; no Python package names them."""
    library(tmp_path / "site", "colourful", "MIT", "Copyright Ada: do as you like")
    f = tmp_path / "package" / file
    f.parent.mkdir(parents=True)
    f.write_text("")
    done, _ = collect(tmp_path, "--package", str(tmp_path / "package"))
    assert (done.returncode == 0) is may
    assert may or f.name in done.stderr


def test_the_font_of_the_window_is_in_the_file(tmp_path):
    library(tmp_path / "site", "colourful", "MIT", "Copyright Ada: do as you like")
    assert "The Inter Project Authors" in collect(tmp_path)[1]


def test_a_library_that_does_not_say_its_licence_stops_the_build(tmp_path):
    """Otherwise a GPL library could slip in unseen."""
    library(tmp_path / "site", "silent", "", "some text")
    done, _ = collect(tmp_path)
    assert done.returncode != 0 and "silent" in done.stderr


def test_the_turbo_file_credits_the_models_in_it(tmp_path):
    library(tmp_path / "site", "colourful", "MIT", "Copyright Ada: do as you like")
    _, without = collect(tmp_path)
    done, text = collect(tmp_path, "--turbo")
    assert done.returncode == 0, done.stderr
    for said in ("McCATMuS", "Chagué", "https://creativecommons.org/licenses/by/4.0/", "bytellama", "Swin", "Microsoft Corporation"):
        assert said in text and said not in without


def test_about_penpal_offers_the_licence_texts_that_are_there(sandbox, monkeypatch, tmp_path):
    from penpal import __main__, config, readers
    from penpal.app import Api
    app, turbo = tmp_path / "app", tmp_path / "turbo"
    for d in (app, turbo):
        d.mkdir()
    (turbo / readers.TURBO_EXE).write_text("")
    config.update(turbo_dir=str(turbo))
    monkeypatch.setattr(__main__, "resource", lambda *p: app.joinpath(*p))
    assert Api().about_parts()["texts"] == {}
    for d in (app, turbo):
        (d / "LICENCES.txt").write_text("texts")
    assert Api().about_parts()["texts"] == {"penpal": str(app / "LICENCES.txt"), "turbo": str(turbo / "LICENCES.txt")}


def test_an_iphone_photo_can_be_opened():
    """HEIC through pi-heif: the reading half only – the usual pillow-heif packages bring x265, which is under the GPL."""
    import base64
    import io
    from PIL import Image
    from penpal import transcribe  # noqa: F401 – opening it is what makes iPhone photos readable
    im = Image.open(io.BytesIO(base64.b64decode(HEIC))).convert("RGB")
    assert im.size == (64, 48)
    assert im.getpixel((10, 24))[0] > 150 > im.getpixel((10, 24))[2] and im.getpixel((54, 24))[2] > 150
    assert "pillow_heif" not in sys.modules


HEIC = ("AAAAHGZ0eXBoZWljAAAAAG1pZjFoZWljbWlhZgAAAX1tZXRhAAAAAAAAACFoZGxyAAAAAAAAAABwaWN0AAAAAAAAAAAAAAAAAAAAACJpbG9jAAAAAERA"
        "AAEAAQAAAAABoQABAAAAAAAAAGEAAAAjaWluZgAAAAAAAQAAABVpbmZlAgAAAAABAABodmMxAAAAAA5waXRtAAAAAAABAAAA/WlwcnAAAADdaXBjbwAAAHZo"
        "dmNDAQNwAAAAkAAAAAAAHvAA/P34+AAADwNgAAEAGEABDAH//wNwAAADAJAAAAMAAAMAHroCQGEAAQAqQgEBA3AAAAMAkAAAAwAAAwAeoCCBBZbq5Ka5uAho"
        "MCAAAAMDIAAAAwAhYgABAAZEAcFzwIkAAAATY29scm5jbHgAAQANAAaAAAAAFGlzcGUAAAAAAAAAQAAAAEAAAAAoY2xhcAAAAEAAAAABAAAAMAAAAAEAAAAA"
        "AAAAAv////AAAAACAAAAEHBpeGkAAAAAAwgICAAAABhpcG1hAAAAAAAAAAEAAQWBAgMFhAAAAGltZGF0AAAAXSgBrxOA9SeBP//gpUf/utZ4fg8NMT/+3VQj"
        "+fLt/+R+J4klOEiOCw1tE25dqLM4kZngNBbz+2PEcAZUfJjN28V3/yF/Mm7BZg/KyDo+N8eKO29X614e0JJz1Tq1YA==")
