"""Printed text on scans and photos: the computer's own recognition first, the AI only where that is not enough."""
import io
import shutil

import pytest
from PIL import Image

from penpal import documents, printocr, typed

TEXT = ("The climate of the Mediterranean is hot and dry in summer and mild and wet in winter. Olive trees, vines "
        "and cork oaks grow well because they need little water. ") * 3


def _scan_pdf(path, text):
    """A PDF that is only a picture (like a scan from the copier) – no text layer."""
    Image.open(io.BytesIO(typed.picture(text))).save(path, "PDF", resolution=150)


def test_printed_text_and_fragments_are_told_apart():
    assert printocr.is_print(TEXT)
    assert not printocr.is_print("l1 ~a ,,r }{ 7j ;; ||| ~~ °° ^^ ¬¬ ¦¦", 5)  # a print reader on handwriting
    assert not printocr.is_print("Mild climate", 40)                       # too little to count as a text page


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract not installed")
def test_tesseract_reads_a_printed_page(sandbox, monkeypatch):
    monkeypatch.setattr(printocr.sys, "platform", "linux")
    text = printocr.read(typed.picture(TEXT), "en")
    assert "Mediterranean" in text and printocr.is_print(text)


def test_a_scanned_text_page_needs_no_ai_but_a_chart_still_does(sandbox, tmp_path, monkeypatch):
    asked = []
    figures = lambda png: asked.append(1) or "[Abbildung: Klimadiagramm]"
    _scan_pdf(tmp_path / "scan.pdf", TEXT)
    monkeypatch.setattr(printocr, "read", lambda jpeg, lang="de": TEXT * 4)  # a full text page
    pages = documents.extract(tmp_path / "scan.pdf", figures=figures)
    assert "Mediterranean" in pages[0]["text"] and not asked
    monkeypatch.setattr(printocr, "read", lambda jpeg, lang="de": "Palermo Klimadiagramm Temperatur Niederschlag Monate")
    pages = documents.extract(tmp_path / "scan.pdf", figures=figures)    # little text: a picture – the AI describes it
    assert asked and "Klimadiagramm" in pages[0]["text"]


def test_handwritten_notes_and_typed_pupils_work_never_go_through_it(sandbox, tmp_path, monkeypatch):
    monkeypatch.setattr(printocr, "read", lambda *a, **k: pytest.fail("print recognition must not be used"))
    _scan_pdf(tmp_path / "notes.pdf", TEXT)
    assert documents.extract(tmp_path / "notes.pdf", figures=lambda png: "AI", printed=False)[0]["text"] == "AI"
    (tmp_path / "work.txt").write_text("Das Klima ist trocken.", encoding="utf-8")
    assert typed.pages(tmp_path / "work.txt") == ["Das Klima ist trocken."]


def test_switched_off_means_the_ai_reads(sandbox, monkeypatch):
    from penpal import config
    s = config.load()
    s["print_ocr"] = False
    config.save(s)
    assert printocr.enabled() is None and printocr.read(b"x") == ""
