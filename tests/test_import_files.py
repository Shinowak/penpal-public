"""Photos, scans and documents chosen by the teacher: every page arrives, and a file that cannot be taken over is named
and never stops the others (#235)."""
import sys
from pathlib import Path

import pytest
from PIL import Image

from penpal import library, photos
from penpal.pipeline import Runner


@pytest.fixture
def api(sandbox):
    from penpal.app import Api
    return Api()


@pytest.fixture
def aid(sandbox):
    c = library.create_class("7a", "history", "7", "de-1-6", ["Anna Berg", "Ben Kurz"])
    return library.create_assignment(c["id"], "KA", "", {"blocks": []})["id"]


def _photo(path, shade="white"):
    Image.new("RGB", (300, 400), shade).save(path)
    return str(path)


def _locked_pdf(path):
    """pdfium refuses a PDF with a password and a damaged one with the same error."""
    path.write_bytes(b"%PDF-1.4\nbroken")
    return str(path)


def _import(aid, *paths):
    """→ (the names of the pages that arrived, what the teacher is told: {step: names})"""
    said = {}
    Runner(lambda e: None)._import(lambda **kw: said.setdefault(kw["step"], []).append(kw.get("name")), aid, list(map(str, paths)))
    return [p["original"] for p in library.get_assignment(aid)["pages"]], said


def test_an_unreadable_pdf_is_named_and_the_other_files_arrive(aid, tmp_path):
    came, said = _import(aid, _photo(tmp_path / "a.jpg"), _locked_pdf(tmp_path / "b.pdf"), _photo(tmp_path / "c.jpg"))
    assert came == ["a.jpg", "c.jpg"] and said["import_fail"] == ["b.pdf"]
    assert not list(library.root().glob(".pdf-pages/*"))


def test_an_unreadable_pdf_is_named_and_the_other_photos_reach_the_inbox(api, tmp_path):
    r = api.quick_add([_locked_pdf(tmp_path / "b.pdf"), _photo(tmp_path / "a.jpg")])
    assert r["added"] == 1 and r["failed"] == ["b.pdf"]
    assert [i["original"] for i in photos.inbox()] == ["a.jpg"]


@pytest.mark.skipif(sys.platform == "win32", reason="file rights work differently")
def test_a_word_file_that_may_not_be_read_is_named_and_the_others_arrive(aid, tmp_path):
    (tmp_path / "Ben.docx").write_bytes(b"x")
    (tmp_path / "Ben.docx").chmod(0)
    (tmp_path / "Anna.txt").write_text("Mein Text", encoding="utf-8")
    came, said = _import(aid, tmp_path / "Ben.docx", tmp_path / "Anna.txt")
    assert came == ["Anna.txt"] and said["import_fail"] == ["Ben.docx"]


def _tiff(path, *shades):
    first, *rest = [Image.new("RGB", (300, 400), s) for s in shades]
    first.save(path, save_all=True, append_images=rest)
    return str(path)


def _shades(files):
    return [Image.open(f).convert("L").getpixel((9, 9)) for f in files]


def test_every_page_of_a_tiff_scan_arrives_in_order(aid, tmp_path):
    came, _ = _import(aid, _tiff(tmp_path / "Scan.tif", "white", "gray", "black"), _tiff(tmp_path / "eine Seite.tif", "gray"))
    assert came == ["Scan – S. 001.jpg", "Scan – S. 002.jpg", "Scan – S. 003.jpg", "eine Seite.tif"]
    a = library.get_assignment(aid)
    assert _shades(library.page_path(a, p["id"]) for p in a["pages"]) == [255, 128, 0, 128]
    assert not list(library.root().glob(".pdf-pages/*"))


def test_every_page_of_a_tiff_scan_reaches_the_inbox(api, tmp_path):
    assert api.quick_add([_tiff(tmp_path / "Scan.tif", "white", "gray")])["added"] == 2
    assert _shades(photos.inbox_path(i) for i in photos.inbox()) == [255, 128]


def test_the_small_preview_in_a_tiff_is_no_page(aid, tmp_path):
    small = Image.new("RGB", (60, 80), "gray")
    small.encoderinfo = {"tiffinfo": {254: 1}}  # "reduced-resolution version of another image in this file"
    f = tmp_path / "Foto.tif"
    Image.new("RGB", (300, 400), "white").save(f, save_all=True, append_images=[small])
    with Image.open(f) as im:
        im.seek(1)
        assert im.tag_v2[254] == 1
    Image.new("RGB", (300, 400), "white").save(tmp_path / "png.tif", "PNG")  # another format under this name
    assert _import(aid, f, tmp_path / "png.tif")[0] == ["Foto.tif", "png.tif"]


# ---------------------------------------------------------------- files PenPal cannot take over

@pytest.fixture
def folder(api, tmp_path, monkeypatch):
    """The teacher chooses this folder in the dialog."""
    d = tmp_path / "Arbeiten"
    (d / "Nachzügler").mkdir(parents=True)
    _photo(d / "Ben Kurz.jpg")
    (d / "Cem.txt").write_text("Mein Text", encoding="utf-8")
    for name in ("Anna Berg.odt", ".DS_Store", "Thumbs.db", "~$Anna.docx"):  # the last three nobody put there
        (d / name).write_bytes(b"x")
    monkeypatch.setitem(sys.modules, "webview", type("webview", (), {"FileDialog": type("F", (), {"FOLDER": 1})}))
    monkeypatch.setattr(api, "_file_dialog", lambda *a, **k: [str(d)])
    return d


def test_files_of_a_chosen_folder_that_cannot_be_taken_over_are_named(api, aid, folder):
    chosen = api.pick_folder()
    assert [f["name"] for f in api.upload_preview(aid, chosen)] == ["Cem.txt", "Ben Kurz.jpg"]
    came, said = _import(aid, *chosen)
    assert came == ["Cem.txt", "Ben Kurz.jpg"] and said["import_skipped"] == ["Anna Berg.odt, Nachzügler"]


def test_the_photo_inbox_names_what_it_does_not_take(api, folder):
    r = api.quick_add(api.pick_folder())
    assert r["added"] == 1 and r["failed"] == ["Anna Berg.odt", "Cem.txt", "Nachzügler"]


def test_a_dropped_folder_is_recognised_by_what_it_holds(api, folder):
    _locked_pdf(folder / "Klassensatz.pdf")
    got = api.classify_paths([str(folder)])
    assert got.pop("dropped") == [str(folder)]  # the import looks into it and names the rest, as above
    names = {k: [Path(p).name for p in v] for k, v in got.items() if k != "left"}
    assert got.pop("left") == ["Anna Berg.odt", "Nachzügler"]
    assert names == {"photos": ["Ben Kurz.jpg"], "pdfs": ["Klassensatz.pdf"], "typed": ["Cem.txt"], "documents": []}


def test_a_file_not_added_is_named_without_the_pupil_while_names_are_hidden(api, aid, tmp_path, monkeypatch):
    monkeypatch.setattr(api._session, "names_visible", lambda: False)
    (tmp_path / "Anna Berg Aufsatz.odt").write_bytes(b"x")
    failed, = api.quick_add([str(tmp_path / "Anna Berg Aufsatz.odt")])["failed"]
    assert "Berg" not in failed and failed.endswith("Aufsatz.odt")
    assert api.classify_paths([str(tmp_path / "Anna Berg Aufsatz.odt")])["left"] == [failed]
