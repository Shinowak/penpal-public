"""Typed pupils' work: taken over exactly as written, assigned by the name in the text or the file name."""
import docx
import pytest
from docx import Document

from penpal import library
from penpal.pipeline import Runner


def test_typed_work_is_taken_over_as_written_and_assigned(sandbox, tmp_path):
    c = library.create_class("S3", "human_sciences", "S3", "es-s1-3", ["Lena Schmidt", "Ben Bauer", "Mia Klein"])
    a = library.create_assignment(c["id"], "Aufsatz", "", {"blocks": []})
    d = Document()
    d.add_paragraph("Das Klima am Mittelmer ist warm und trocken.")  # the pupil's own spelling stays
    d.save(tmp_path / "Lena_Schmidt.docx")
    (tmp_path / "aufsatz3.txt").write_text("Ben Bauer\nDie Olivenbäume brauchen wenig Wasser.", encoding="utf-8")
    (tmp_path / "ohne_namen.txt").write_text("Ein Text ohne Namen.", encoding="utf-8")
    r = Runner(lambda e: None)
    r._import(lambda **kw: None, a["id"], [str(tmp_path)])
    r.sort(lambda **kw: None, a["id"], ai=False)
    a = library.get_assignment(a["id"])
    sid = {s["name"]: s["id"] for s in c["students"]}
    assert len(a["pages"]) == 3 and all(p["typed"] and p["status"] == "read" for p in a["pages"])
    by = {p["original"]: p for p in a["pages"]}
    assert by["Lena_Schmidt.docx"]["student_id"] == sid["Lena Schmidt"] and by["Lena_Schmidt.docx"]["sorted_by"] == "file"
    assert by["aufsatz3.txt"]["student_id"] == sid["Ben Bauer"] and by["aufsatz3.txt"]["sorted_by"] == "name"
    assert by["ohne_namen.txt"]["student_id"] is None                       # the teacher assigns it
    assert a["submissions"][sid["Lena Schmidt"]]["transcript"] == "Das Klima am Mittelmer ist warm und trocken."
    assert library.page_path(a, by["ohne_namen.txt"]["id"]).is_file()       # a picture for thumbnails and views


def test_word_text_is_split_where_the_pages_begin_and_nothing_is_lost():
    from penpal import typed
    text = "Titel\nErster Absatz mit Text.\nZweiter Absatz | Tabelle beginnt hier auf Seite zwei.\nDritter Absatz."
    pdf_pages = ["Titel\r\nErster Absatz mit\r\nText.", "2\r\nZweiter Absatz Tabelle beginnt hier\r\nauf Seite zwei.\r\nDritter",
                 "nur ein Bild"]  # page number first on page 2; page 3 has no text of its own
    parts = typed.split_at_pages(text, pdf_pages)
    assert len(parts) == 3 and parts[1].startswith("Zweiter Absatz") and parts[2] == ""
    assert "\n".join(p for p in parts if p) == text


def test_without_layout_a_long_text_gets_as_many_pages_as_it_needs():
    from penpal import typed
    text = "\n".join(f"Absatz {i}: " + "Wort " * 60 for i in range(20))
    parts = typed._paginate(text)
    assert len(parts) > 1 and "\n".join(parts) == text


def test_files_dropped_on_a_pupil_are_that_pupils_and_sorting_leaves_them(sandbox, tmp_path):
    c = library.create_class("S3", "human_sciences", "S3", "es-s1-3", ["Lena Schmidt", "Ben Bauer"])
    a = library.create_assignment(c["id"], "Aufsatz", "", {"blocks": []})
    (tmp_path / "Lena_Schmidt.txt").write_text("Ben Bauer\nEin Text.", encoding="utf-8")
    chosen = next(s["id"] for s in c["students"] if s["name"] == "Lena Schmidt")  # dropped on Lena, the text names Ben
    r = Runner(lambda e: None)
    r._import(lambda **kw: None, a["id"], [str(tmp_path / "Lena_Schmidt.txt")], chosen)
    r.sort(lambda **kw: None, a["id"], ai=False)
    p = library.get_assignment(a["id"])["pages"][0]
    assert p["student_id"] == chosen and p["sorted_by"] == "teacher"


def test_short_first_name_needs_exact_word():
    from penpal.assess import match_student
    pupils = [{"id": "e", "name": "Erin MEYER"}, {"id": "j", "name": "Johanna KRAUSE"}]
    assert match_student("Die EU ist ein Vorbild für den Klimaschutz", pupils)[0] is None  # "ein" is not "Erin"
    assert match_student("Erin\nDie EU ist ein Vorbild", pupils)[0] == "e"
    assert match_student("Johana Krause – Aufsatz", pupils)[0] == "j"  # longer names may be misspelt


def test_a_class_list_in_last_first_form_is_read_in_reading_order():
    """'Weber, Tom' is Tom Weber on the page too: first name alone or with the initial (#68)."""
    from penpal.assess import match_student
    pupils = [{"id": "w", "name": "Weber, Tom"}, {"id": "m", "name": "Anna Müller"}]
    assert match_student("Name: Tom W.\nAufgabe 1", pupils)[0] == "w"
    assert match_student("Tom Weber", pupils)[0] == "w"


def test_typed_file_stays_one_pupil():
    from penpal.handwriting import assign, propagate
    pupils = [{"id": "e", "name": "Erin MEYER"}, {"id": "j", "name": "Johanna KRAUSE"}]
    pages = [
        {"id": "1", "order": 0, "typed": True, "doc": "A", "text": "Johanna Krause\nDie EU ist ein Vorbild", "student_id": None},
        {"id": "2", "order": 1, "typed": True, "doc": "A", "text": "Erin hat gesagt …", "student_id": None},
        {"id": "3", "order": 2, "typed": True, "doc": "B", "text": "Text", "student_id": "e", "sorted_by": "file"},
        {"id": "4", "order": 3, "typed": True, "doc": "B", "text": "Johanna Krause schreibt", "student_id": None},
    ]
    assign(pages, pupils, path_of=lambda p: None)
    assert [p["student_id"] for p in pages] == ["j", "j", "e", "e"]  # name on page 1 / file name decide for the file
    pages[0].update(student_id="e", sorted_by="teacher")
    propagate(pages, "1", "e")  # the teacher moves one page: the whole file follows
    assert pages[1]["student_id"] == "e"


def test_checked_text_follows_its_pages():
    from penpal import library
    from penpal.pipeline import Runner
    a = {"pages": [{"id": "1", "order": 0, "student_id": "s", "text": "Seite eins"}],
         "submissions": {"s": {"pages": ["1"], "transcript": "Seite eins", "transcript_status": "checked"}}}
    a["pages"].insert(0, {"id": "0", "order": -1, "student_id": "s", "text": "Neue Seite"})  # a file handed over later
    Runner._rebuild_transcripts(a)
    sub = library.submission(a, "s")
    assert sub["transcript"].startswith("Neue Seite") and sub["transcript_status"] == "auto"  # text = pages, check again
    a["pages"].pop(0)
    sub["transcript_status"] = "checked"
    Runner._rebuild_transcripts(a)
    assert sub["transcript"] == "Seite eins" and sub["transcript_status"] == "checked"  # only a page gone: still checked


def test_deleted_file_goes_everywhere_and_comes_back(tmp_path, monkeypatch):
    from penpal import library
    from penpal.pipeline import Runner
    monkeypatch.setattr(library, "assignment_dir", lambda aid: tmp_path)
    monkeypatch.setattr(library, "get_class", lambda cid: {"students": [{"id": "s", "name": "Lena"}]})
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "p1.jpg").write_bytes(b"x")
    (tmp_path / "pages" / "p1_r90.jpg").write_bytes(b"y")
    a = {"id": "a", "class_id": "c", "pages": [{"id": "p1", "file": "p1.jpg", "order": 0, "student_id": "s", "text": "Text"}],
         "submissions": {}}
    Runner._rebuild_transcripts(a)
    sub = library.submission(a, "s")
    sub.update(transcript_status="checked", assessment={"x": 1}, confirmed=True)
    library.trash_pages(a, ["p1"])
    Runner._rebuild_transcripts(a)
    sub = library.submission(a, "s")
    assert not a["pages"] and sub["transcript_status"] == "none" and not sub["assessment"] and not sub["confirmed"]
    assert not (tmp_path / "pages" / "p1.jpg").exists() and (tmp_path / "pages" / "trash" / "p1_r90.jpg").exists()
    assert library.restore_pages(a, a["trash"][0]["id"])
    Runner._rebuild_transcripts(a)
    sub = library.submission(a, "s")
    assert sub["transcript_status"] == "checked" and sub["assessment"] == {"x": 1} and sub["confirmed"]
    assert (tmp_path / "pages" / "p1.jpg").exists() and not a["trash"]
    library.trash_pages(a, ["p1"])
    a["trash"][0]["at"] -= 31 * 86400
    assert library.purge_trash(a) and not (tmp_path / "pages" / "trash" / "p1.jpg").exists()


def test_restore_brings_back_all_work_with_other_pages_left(tmp_path, monkeypatch):
    from penpal import library
    from penpal.pipeline import Runner
    monkeypatch.setattr(library, "assignment_dir", lambda aid: tmp_path)
    monkeypatch.setattr(library, "get_class", lambda cid: {"students": [{"id": "s", "name": "Lena"}]})
    (tmp_path / "pages").mkdir()
    for f in ("a", "b"):
        (tmp_path / "pages" / f"{f}.jpg").write_bytes(b"x")
    a = {"id": "x", "class_id": "c", "submissions": {}, "pages": [
        {"id": "a", "file": "a.jpg", "order": 0, "student_id": "s", "text": "A", "ink": [{"pts": [[0, 0, 1]]}]},
        {"id": "b", "file": "b.jpg", "order": 1, "student_id": "s", "text": "B"}]}
    Runner._rebuild_transcripts(a)
    library.submission(a, "s").update(transcript_status="checked", assessment={"g": 2}, errors=[{"mark": "R"}], confirmed=True)
    library.trash_pages(a, ["b"])
    Runner._rebuild_transcripts(a)
    assert library.submission(a, "s")["pages_changed"]
    library.restore_pages(a, a["trash"][0]["id"])
    Runner._rebuild_transcripts(a)
    sub = library.submission(a, "s")
    assert sub["transcript"] == "A\n\nB" and sub["transcript_status"] == "checked" and sub["errors"] == [{"mark": "R"}]
    assert sub["confirmed"] and not sub.get("pages_changed") and a["pages"][0]["ink"]


def test_pptx_slide_text_without_layout(tmp_path):
    import zipfile
    from penpal import documents
    f = tmp_path / "s.pptx"
    A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("ppt/slides/slide2.xml", f'<p:sld {A}><a:p><a:r><a:t>Zweite</a:t></a:r></a:p><p:pic/></p:sld>')
        z.writestr("ppt/slides/slide10.xml", f'<p:sld {A}><a:p><a:r><a:t>Zehnte</a:t></a:r></a:p></p:sld>')
        z.writestr("ppt/slides/slide1.xml", f'<p:sld {A}><a:p><a:r><a:t>Erste </a:t></a:r><a:r><a:t>Folie</a:t></a:r></a:p></p:sld>')
    s = documents._pptx(f)
    assert [x["text"] for x in s] == ["Erste Folie", "Zweite", "Zehnte"] and s[1]["visual"] and not s[0]["visual"]
    assert ".pptx" in documents.DOC_TYPES


def test_pupils_without_pages_are_free_again():
    from penpal import library
    a = {"pages": [{"id": "p", "student_id": "k"}], "submissions": {
        "e": {"pages": [], "transcript": "alt", "transcript_status": "checked"},                       # files gone earlier
        "c": {"pages": [], "transcript": "alt", "transcript_status": "checked", "assessment": {"g": 2}, "confirmed": True},
        "f": {"pages": [], "transcript": "getippt", "transcript_status": "checked", "free_text": True},
        "k": {"pages": ["p"], "transcript": "x", "transcript_status": "checked"}}}
    assert library.heal_empty(a)
    s = a["submissions"]
    assert s["e"]["transcript_status"] == "none" and not s["e"]["transcript"]
    assert s["c"]["confirmed"] and s["c"]["pages_changed"]          # a confirmed grade is never dropped silently
    assert s["f"]["transcript"] == "getippt" and s["k"]["transcript_status"] == "checked"
    assert not library.heal_empty(a)


LINES = ["Die Klassenarbeit handelt von der Entwick-", "lung der Stadt im Mittelalter und davon, wie die Menschen damals"] \
    + ["gelebt und gearbeitet haben und was sich dadurch alles geaendert hat."] * 4


def _typed_pdf(path):
    """A typed PDF with a word divided at the end of a line, as every word processor writes it."""
    body = "BT /F1 11 Tf 50 780 Td 14 TL " + " ".join(f"({x}) Tj T*" for x in LINES) + " ET"
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            f"<</Length {len(body)}>>stream\n{body}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj{o}endobj\n"
    x = len(out)
    out += "xref\n0 6\n0000000000 65535 f \n" + "".join(f"{n:010d} 00000 n \n" for n in at)
    path.write_bytes((out + f"trailer<</Size 6/Root 1 0 R>>\nstartxref\n{x}\n%%EOF").encode("latin-1"))


@pytest.mark.parametrize("kind, starts", [("pdf", "\n".join(LINES[:2])), ("txt", "Erste Seite.\nZweite Seite.")])
def test_typed_work_is_read_without_control_characters_and_can_be_handed_out(tmp_path, kind, starts):
    """A word divided at the line end (PDF) or a page break (text file) must not stop the whole output (#238)."""
    f = tmp_path / f"Test Eins.{kind}"
    _typed_pdf(f) if kind == "pdf" else f.write_text("Erste Seite.\x0cZweite Seite.")
    c = library.create_class("10a", "history", "10", "de-np15-he", ["Test Eins", "Test Zwei"])
    aid = library.create_assignment(c["id"], "Arbeit", "", {"blocks": []})["id"]
    r = Runner(lambda e: None)
    r.import_photos(lambda **k: None, aid, [str(f)], c["students"][0]["id"])
    r.sort(lambda **k: None, aid, False)
    assert library.get_assignment(aid)["submissions"][c["students"][0]["id"]]["transcript"].startswith(starts)
    r.export_all(lambda **k: None, aid, ["marked"])
    done = docx.Document(str(next(library.out_dir("results", aid).parent.rglob("*Text.docx"))))
    assert [row.cells[1].text for row in done.tables[0].rows][:2] == starts.split("\n")


def test_a_word_divided_only_in_the_pdf_still_shows_where_the_page_begins():
    from penpal import typed
    parts = typed.split_at_pages("Erste Seite.\nDie Entwicklung der Stadt im Mittelalter.",
                                 ["Erste Seite.", "Die Entwick-\r\nlung der Stadt im Mittelalter."])
    assert parts == ["Erste Seite.", "Die Entwicklung der Stadt im Mittelalter."]
