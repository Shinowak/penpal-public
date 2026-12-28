"""Storage places: checks, moving data safely, handouts in the chosen output folder."""
from pathlib import Path

from penpal import config, library, storage


def test_move_tree_keeps_everything_and_merges(tmp_path):
    src, dst = tmp_path / "old", tmp_path / "new"
    (src / "Klasse" / "pages").mkdir(parents=True)
    (src / "Klasse" / "pages" / "a.jpg").write_bytes(b"x" * 1000)
    (src / "class.json").write_text("{}")
    (dst / "Klasse").mkdir(parents=True)
    (dst / "Klasse" / "keep.txt").write_text("already there")
    steps = []
    storage.move_tree(src, dst, lambda d, t: steps.append((d, t)))
    assert (dst / "Klasse" / "pages" / "a.jpg").read_bytes() == b"x" * 1000
    assert (dst / "class.json").exists() and (dst / "Klasse" / "keep.txt").exists()
    assert not src.exists() or not any(src.rglob("*"))
    assert steps


def test_move_into_itself_is_refused(tmp_path):
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "f").write_text("1")
    try:
        storage.move_tree(tmp_path / "lib", tmp_path / "lib" / "inner")
        raise AssertionError("must refuse")
    except ValueError:
        pass


def test_check_reports_unwritable_and_too_small(tmp_path, monkeypatch):
    assert storage.check("models", str(tmp_path / "m"))["ok"]
    monkeypatch.setattr(storage, "free_gb", lambda p: 3.0)
    r = storage.check("models", str(tmp_path / "m"), need_gb=10)
    assert not r["ok"] and r["key"] == "pl_err_space"
    monkeypatch.setattr(storage, "writable", lambda p: False)
    assert storage.check("library", str(tmp_path / "x"))["key"] == "pl_err_not_writable"


def test_handouts_go_to_the_chosen_output_folder(tmp_path):
    from penpal import subjects
    c = library.create_class("S3 HW", "human_sciences", "S3", "es-s1-3", [])
    a = library.create_assignment(c["id"], "Klimadiagramm", "2026-11-07", subjects.template_for("human_sciences"))
    inside = library.out_dir("results", a["id"])
    assert library.root() in inside.parents
    config.update(output_dir=str(tmp_path / "Ausgaben"))
    out = library.out_dir("results", a["id"])
    assert out.parent == tmp_path / "Ausgaben" / "S3 HW" / "Klimadiagramm"
    assert library.out_dir("Druck") == tmp_path / "Ausgaben" / "Druck"


def test_overview_names_every_place():
    rows = storage.overview(10)
    assert set(rows) >= {"library", "output", "models", "ollama", "app"}
    assert rows["models"]["need_gb"] == 10 and Path(rows["library"]["path"]).exists()


def test_the_models_fit_where_the_teacher_keeps_them(sandbox, tmp_path, monkeypatch):
    """The system's disk is nearly full, the folder chosen for the models is on a big second one (#249)."""
    import collections

    from penpal import hardware
    from penpal.app import Api
    big, use = tmp_path / "big", collections.namedtuple("Use", "total used free")
    monkeypatch.setattr(hardware.shutil, "disk_usage", lambda p: use(0, 0, (500 if str(p).startswith(str(big)) else 5) * hardware.GB))
    big.mkdir()
    config.update(setup_done=True)  # set up with Ollama
    api = Api()
    assert api.models_overview()["hw"]["disk_free_gb"] == 5
    config.update(models_dir=str(big))  # chosen while PenPal is open
    got = api.models_overview()
    assert got["hw"]["disk_free_gb"] == 500 and all(m["disk_ok"] for m in got["models"])
    assert api.detect_hardware()["hw"]["disk_free_gb"] == 500
    config.update(engine_dirs={"strata": str(big)}, models_dir=None)  # each engine has a folder of its own
    assert api.recommend_for({}, "strata")["hw"]["disk_free_gb"] == 500
    assert api.recommend_for({}, "ollama")["hw"]["disk_free_gb"] == 5
    # chosen in the setup, not saved yet
    got = api.recommend_for({}, "ollama", str(big))
    assert got["hw"]["disk_free_gb"] == 500 and got["models_folder"] == {"path": str(big), "changeable": True}
    config.update(models_dir=str(big))
    assert api.recommend_for({}, "ollama", "")["hw"]["disk_free_gb"] == 5  # back to the default folder
    assert api.recommend_for({}, "strata", str(big))["models_folder"]["path"].startswith(str(big))
