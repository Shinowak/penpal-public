"""Feedback from testers: notes and one report – pupils' names never in it."""
import pytest
from docx import Document

from penpal import config, library, testfeedback


def test_report_hides_every_pupil_name(sandbox):
    library.create_class("7a", "biology", "7", "de-1-6", ["Lena Schmidt", "Ben Kaya"])
    config.log_file().write_text("INFO read page of Lena Schmidt\nINFO Ben Kaya done\n", encoding="utf-8")
    testfeedback.add({"kind": "bug", "where": "Texte prüfen · Ben", "text": "Bei Lena hängt die Zeile", "severity": 3})
    testfeedback.add({"kind": "ui", "text": "Knopf zu klein", "severity": 1})
    doc = Document(testfeedback.report(sandbox["library"] / "out", "de", {"ram_gb": 32}, {"assess": "qwen"}))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert not any(n in text for n in ("Lena", "Schmidt", "Ben", "Kaya"))
    assert text.index("Bedienung") < text.index("Fehler")          # grouped by kind
    assert "Knopf zu klein" in text and "qwen" in text


def test_notes_can_be_deleted(sandbox):
    rows = testfeedback.add({"kind": "other", "text": "x"})
    assert testfeedback.delete(rows[0]["id"]) == []


def test_a_picture_goes_into_the_report_only_when_confirmed_to_show_no_names(sandbox):
    from PIL import Image
    img = sandbox["library"] / "shot.png"
    Image.new("RGB", (40, 30), "white").save(img)
    testfeedback.add({"kind": "bug", "text": "unbestätigt", "image": str(img)})
    testfeedback.add({"kind": "bug", "text": "bestätigt", "image": str(img), "image_ok": True})
    doc = Document(testfeedback.report(sandbox["library"] / "out", "de"))
    assert len(doc.inline_shapes) == 1                               # only the confirmed one
    assert "Bild nicht eingefügt" in "\n".join(p.text for p in doc.paragraphs)


def test_file_names_in_the_log_are_hidden_too(sandbox):
    """A log line names the photo ('Lena_Schmidt.jpg', 'SchmidtLena.jpg') – the report hides it all the same (#34)."""
    library.create_class("7a", "biology", "7", "de-1-6", ["Lena Schmidt"])
    config.log_file().write_text("WARNING cannot open /home/x/Lena_Schmidt.jpg\nINFO SchmidtLena.jpg read\n", encoding="utf-8")
    doc = Document(testfeedback.report(sandbox["library"] / "out", "de"))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Lena" not in text and "Schmidt" not in text


def test_notes_survive_switching_encryption_on(sandbox):
    """Encryption on: the notes are converted like all data – and still there afterwards, also new ones (#34)."""
    from penpal import vault
    testfeedback.add({"kind": "bug", "text": "Notiz 1"})
    config.update(encrypt=True)
    vault.create_key()
    vault.convert_all(library.root(), True)
    assert vault.is_encrypted(testfeedback._file())
    testfeedback.add({"kind": "bug", "text": "Notiz 2"})
    assert [n["text"] for n in testfeedback.notes()] == ["Notiz 1", "Notiz 2"]
    assert vault.is_encrypted(testfeedback._file())


def test_the_mail_goes_to_the_feedback_address_with_version_and_report_name():
    from urllib.parse import unquote, urlparse, parse_qs
    from penpal import VERSION, testfeedback
    link = testfeedback.mail_link("PenPal-Rueckmeldung.docx", "de")
    u = urlparse(link)
    assert u.scheme == "mailto" and u.path == testfeedback.FEEDBACK_MAIL
    q = {k: unquote(v[0]) for k, v in parse_qs(u.query).items()}
    assert VERSION in q["subject"] and "PenPal-Rueckmeldung.docx" in q["body"]
    assert "anhängen" in q["body"]  # the tester attaches the report and sends it themselves


def test_tests_never_open_a_program_on_this_computer(opens_nothing, tmp_path):
    import shutil
    import webbrowser
    assert webbrowser.open("mailto:a@b.c") and opens_nothing == ["mailto:a@b.c"]
    assert "no-programs" in shutil.which("xdg-open")


def _report(sandbox):
    doc = Document(testfeedback.report(sandbox["library"] / "out", "de"))
    return doc, "\n".join(p.text for p in doc.paragraphs)


def test_a_picture_left_out_does_not_show_its_file_name(sandbox):
    """The name of the file may be the pupil's – also of one in no class list any more (#239)."""
    from PIL import Image
    img = sandbox["library"] / "Lena Schmidt Seite 1.png"
    Image.new("RGB", (20, 20)).save(img)
    testfeedback.add({"kind": "bug", "text": "x", "image": str(img)})
    text = _report(sandbox)[1]
    assert "Bild nicht eingefügt" in text and "Schmidt" not in text


def test_a_webp_picture_goes_into_the_report(sandbox):
    from PIL import Image
    img = sandbox["library"] / "shot.webp"
    Image.new("RGB", (20, 20)).save(img)
    testfeedback.add({"kind": "bug", "text": "x", "image": str(img), "image_ok": True})
    assert len(_report(sandbox)[0].inline_shapes) == 1


def test_a_picture_that_cannot_be_read_is_said_to_be_missing(sandbox):
    img = sandbox["library"] / "shot.png"
    img.write_bytes(b"no picture")
    testfeedback.add({"kind": "bug", "text": "x", "image": str(img), "image_ok": True})
    testfeedback.add({"kind": "bug", "text": "y", "image": str(sandbox["library"] / "gone.png"), "image_ok": True})
    assert _report(sandbox)[1].count("Bild nicht eingefügt (nicht lesbar)") == 2


def test_files_in_the_log_are_hidden_also_of_a_deleted_class(sandbox):
    """No class list knows the names any more: every file of the teacher's is hidden, PenPal's own code stays (#239)."""
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Lena Schmidt"])
    config.log_file().write_text(
        "2026-12-22 10:00:01,5 WARNING penpal: cannot open /home/x/Lena Schmidt/Lena_Schmidt.docx: broken\n"
        "2026-12-22 10:00:02,5 INFO penpal: no preview for Lena Schmidt.JPG: [Errno 2] No such file: '/home/x/Lena Schmidt/7a'\n"
        "2026-12-22 10:00:03,5 WARNING penpal: x: FileNotFoundError('C:\\\\Schule\\\\Lena Schmidt.xlsx')\n"
        '  File "/opt/penpal/app.py", line 12, in x\n', encoding="utf-8")
    library.delete_class(c["id"])
    text = _report(sandbox)[1]
    assert "Schmidt" not in text and "Lena" not in text
    assert "broken" in text and "No such file" in text and 'File "/opt/penpal/app.py", line 12' in text


@pytest.mark.parametrize("line, kept", [
    ("unreadable Nachschreiben Lena Schmidt (ab12)/assignment.json: Expecting value: line 1", "Expecting value: line 1"),
    ("not converted: ['/home/x/10a (1)/Lena Schmidt (ab12)/assignment.json', 'Lena Schmidt']", "not converted"),
    ("cannot open /home/x/Lena D'Schmidt/scan 1.pdf: broken", "cannot open"),
    ("cannot open C:\\\\Schule\\\\Lena Schmidt.pages: broken", "broken"),
    ("cannot open /home/x/Lena Schmidt: broken", "broken"),
    ("cannot open Lena Schmidt.pages: broken", "broken"),
    ("no preview for Lena Schmidt: broken", "no preview for"),
    ("[Errno 2] No such file or directory: \"/home/x/D'Lena/Schmidt\" -> '/home/x/Schmidt'", "No such file or directory"),
    ("curriculum loaded, 3/4 pages in 2.5 s", "3/4 pages in 2.5 s")])
def test_every_path_in_the_log_is_hidden_when_in_doubt(sandbox, line, kept):
    config.log_file().write_text(f"2026-12-22 10:00:01,500 WARNING {line}\n", encoding="utf-8")
    text = _report(sandbox)[1]
    assert "Schmidt" not in text and "Lena" not in text and kept in text and "10:00:01,500 WARNING" in text


def test_a_crash_in_the_log_keeps_its_places_in_the_code(sandbox):
    config.log_file().write_text('''2026-12-22 10:00:01,500 ERROR task read crashed
Traceback (most recent call last):
  File "/opt/penpal/library.py", line 12, in _read
    return json.loads((folder / "assignment.json").read_text())
FileNotFoundError: [Errno 2] No such file or directory: '/home/x/Lena Schmidt'
''', encoding="utf-8")
    text = _report(sandbox)[1]
    assert 'File "/opt/penpal/library.py", line 12, in _read' in text and 'folder / "assignment.json"' in text
    assert "FileNotFoundError: [Errno 2] No such file or directory" in text and "Schmidt" not in text
