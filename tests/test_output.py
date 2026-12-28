"""Handing out (#32): 'x more points' only where it is true, the draft mark on every unconfirmed sheet, and no
export overwrites another pupil's file. Test data only."""
import subprocess
import sys
import threading

import docx
import openpyxl
import pytest

from penpal import export, grading, library, notices, scales
from penpal.app import Api

DE = scales.get("de-np15-he", None)
ONE = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 20}]}]}
TWO = {"blocks": [{"id": "b", "kind": "parts", "weight": 50, "name": {"en": "Content", "de": "Inhalt"},
                   "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 20}]},
                  {"id": "c", "kind": "parts", "weight": 50, "name": {"en": "Part 2", "de": "Teil 2"},
                   "parts": [{"id": "A2", "title": "Aufgabe 2", "max": 20}]}]}


def window(tpl, sub):
    return grading.for_window(sub, grading.compute(tpl, sub["assessment"], DE), DE, True, "de")


def test_more_points_only_for_the_checklist_grade_of_one_block():
    ass = {"parts": {"A1": {"points": 13}, "A2": {"points": 13}}}
    assert window(ONE, {"assessment": ass})["next_grade"]                                   # as before
    assert window(ONE, {"assessment": ass, "final_override": "12"})["next_grade"] is None   # the teacher's own grade
    assert window(TWO, {"assessment": ass})["next_grade"] is None                           # several blocks


def test_the_draft_mark_stands_also_without_the_result_section(tmp_path):
    tpl = dict(ONE, sections=["header", "overall"])
    cls = {"name": "10a", "subject": "history", "year": "10", "scale_id": "de-np15-he", "students": [{"id": "s1", "name": "Test Person"}]}
    sub = {"assessment": {"parts": {"A1": {"points": 13}}}}
    a = {"title": "Test", "template": tpl, "submissions": {"s1": sub}}
    d = docx.Document(str(export.feedback_doc(tmp_path / "b.docx", cls, a, cls["students"][0], sub, DE, "de")))
    assert any("noch nicht bestätigt" in p.text for p in d.paragraphs)


def test_no_export_overwrites_a_file(tmp_path):
    f = tmp_path / "Anna Berg – Feedback.docx"
    f.write_text("first Anna")
    g = library.unique_path(f)
    assert g != f and g.parent == f.parent and not g.exists() and f.read_text() == "first Anna"


def test_the_notenspiegel_counts_every_grade_also_one_outside_the_scale():
    """A grade typed by hand that the scale does not list still has a column – the columns add up to the count."""
    s1 = scales.get("es-s1-3", None)
    subs = {"s1": {"assessment": {"parts": {"A1": {"points": 20}}}, "confirmed": True},
            "s2": {"assessment": {"parts": {"A1": {"points": 10}}}, "final_override": "B+"}}
    ov = grading.class_overview(ONE, subs, [{"id": "s1"}, {"id": "s2"}], s1)
    assert sum(d["confirmed"] + d["proposed"] for _, d in ov["distribution"]) == ov["n"] == 2
    assert "B+" in dict(ov["distribution"])


def test_a_grade_outside_the_scale_is_not_counted_as_the_worst():
    s1 = scales.get("es-s1-3", None)
    subs = {"s1": {"assessment": {"parts": {"A1": {"points": 20}}}, "confirmed": True},
            "s2": {"assessment": {"parts": {"A1": {"points": 10}}}, "final_override": "B+"}}
    ov = grading.class_overview(ONE, subs, [{"id": "s1"}, {"id": "s2"}], s1)
    assert ov["weakest"] != "B+" and ov["average_label"] == "A"


def test_the_average_says_when_it_holds_proposals():
    """Ø from confirmed grades only stands plain; with proposals in it, it says how many (#32)."""
    subs = {"s1": {"assessment": {"parts": {"A1": {"points": 20}}}, "confirmed": True},
            "s2": {"assessment": {"parts": {"A1": {"points": 10}}}}}
    ov = grading.class_overview(ONE, subs, [{"id": "s1"}, {"id": "s2"}], DE, lang="de")
    assert ov["average_note"] == "inkl. 1 Bewertungsvorschlag"
    subs["s2"]["confirmed"] = True
    assert grading.class_overview(ONE, subs, [{"id": "s1"}, {"id": "s2"}], DE, lang="de")["average_note"] is None


def test_the_class_report_names_pupils_left_out(tmp_path):
    """A pupil without an assessment is not silently missing from the overview (#32)."""
    from penpal import classreport
    cls = {"name": "10a", "subject": "history", "year": "10", "scale_id": "de-np15-he",
           "students": [{"id": "s1", "name": "Test Eins"}, {"id": "s2", "name": "Test Zwei"}]}
    a = {"title": "Test", "template": ONE, "submissions": {"s1": {"assessment": {"parts": {"A1": {"points": 13}}}}}, "pages": []}
    ov = grading.class_overview(ONE, a["submissions"], cls["students"], DE, lang="de")
    assert ov["not_assessed"] == 1
    d = docx.Document(str(classreport.overview_doc(tmp_path / "k.docx", cls, a, DE, "de")))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "1 Schüler:in noch nicht bearbeitet" in text and "inkl. 1 Bewertungsvorschlag" in "\n".join(
        c.text for t in d.tables for row in t.rows for c in row.cells)


def test_the_spreadsheet_labels_the_average_and_the_left_out(tmp_path):
    """The Notenspiegel sheet labels an average with proposals and names pupils left out (#32)."""
    import openpyxl
    cls = {"name": "10a", "subject": "history", "year": "10", "scale_id": "de-np15-he",
           "students": [{"id": "s1", "name": "Test Eins"}, {"id": "s2", "name": "Test Zwei"}]}
    a = {"title": "Test", "template": ONE, "submissions": {"s1": {"assessment": {"parts": {"A1": {"points": 13}}}}}}
    p = export.overview_xlsx(tmp_path / "k.xlsx", cls, a, DE, "de")
    cells = [str(c.value) for row in openpyxl.load_workbook(p).worksheets[1].iter_rows() for c in row if c.value]
    assert "Ø (inkl. 1 Bewertungsvorschlag)" in cells and any("1 Schüler:in noch nicht bearbeitet" in c for c in cells)


def test_pupils_left_out_are_named_also_when_every_part_weighs_0(tmp_path):
    from penpal import classreport
    tpl = {"blocks": [dict(ONE["blocks"][0], weight=0)]}
    cls = {"name": "10a", "subject": "history", "year": "10", "scale_id": "de-np15-he",
           "students": [{"id": "s1", "name": "Test Eins"}, {"id": "s2", "name": "Test Zwei"}]}
    a = {"title": "Test", "template": tpl, "pages": [],
         "submissions": {"s1": {"assessment": {"parts": {"A1": {"points": 13}}}}}}
    d = docx.Document(str(classreport.overview_doc(tmp_path / "k.docx", cls, a, DE, "de")))
    assert "1 Schüler:in noch nicht bearbeitet" in "\n".join(p.text for p in d.paragraphs)


def test_left_out_pupils_say_how_many_have_no_photos():
    """'4 noch nicht bearbeitet' next to '2 noch nicht bewertet' in the status line: the 2 without photos are named (#138)."""
    subs = {"s1": {"pages": ["p1"], "transcript": "Text"}, "s2": {}}
    ov = grading.class_overview(ONE, subs, [{"id": "s1"}, {"id": "s2"}], DE, lang="de")
    assert ov["not_assessed_text"].startswith("2 Schüler:innen noch nicht bearbeitet (1 davon ohne Fotos)")


def test_the_average_has_the_format_of_the_grades():
    s46 = scales.get("es-s4-6", None)
    subs = {"s1": {"assessment": {"parts": {"A1": {"points": 12}}}, "confirmed": True},
            "s2": {"assessment": {"parts": {"A1": {"points": 12}}}, "confirmed": True}}
    ov = grading.class_overview(ONE, subs, [{"id": "s1"}, {"id": "s2"}], s46, lang="de")
    assert ov["average_text"] == "6,0"


def test_the_other_key_figures_say_when_they_hold_proposals(tmp_path):
    """Median, best/weakest grade and the average percent count every shown grade – with proposals in them it is
    said once, in the window, the class report and the spreadsheet; all confirmed: nothing (#125)."""
    import openpyxl
    from penpal import classreport
    cls = {"name": "10a", "subject": "history", "year": "10", "scale_id": "de-np15-he",
           "students": [{"id": "s1", "name": "Test Eins"}, {"id": "s2", "name": "Test Zwei"}]}
    subs = {"s1": {"assessment": {"parts": {"A1": {"points": 18}}}, "confirmed": True},
            "s2": {"assessment": {"parts": {"A1": {"points": 9}}}}}
    a = {"title": "Test", "template": ONE, "pages": [], "submissions": subs}
    ov = grading.class_overview(ONE, subs, cls["students"], DE, lang="de")
    assert ov["figures_note"] == "Median, beste und schwächste Note und Ø Prozent inkl. 1 Bewertungsvorschlag"
    d = docx.Document(str(classreport.overview_doc(tmp_path / "k.docx", cls, a, DE, "de")))
    assert any(p.text == ov["figures_note"] for p in d.paragraphs)
    p = export.overview_xlsx(tmp_path / "k.xlsx", cls, a, DE, "de")
    cells = [str(c.value) for row in openpyxl.load_workbook(p).worksheets[1].iter_rows() for c in row if c.value]
    assert ov["figures_note"] in cells
    subs["s2"]["confirmed"] = True
    assert grading.class_overview(ONE, subs, cls["students"], DE, lang="de")["figures_note"] is None


def body(f):
    d = docx.Document(str(f))
    return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


def assessed(names=("Test Eins", "Test Zwei"), transcript="Der Text.", title="Arbeit", comment=""):
    """A class whose works are all assessed."""
    c = library.create_class("10a", "history", "10", "de-np15-he", list(names))
    aid = library.create_assignment(c["id"], title, "", {"blocks": [dict(ONE["blocks"][0], weight=100, name={"en": "Content", "de": "Inhalt"})]})["id"]
    with library.editing(aid) as a:
        for s in c["students"]:
            library.submission(a, s["id"]).update(transcript=transcript, transcript_status="checked", errors=[
                {"quote": "Text", "mark": "R", "correction": "Text\x02"}], assessment={
                "parts": {"A1": {"points": 13, "comment": comment, "positives": [], "negatives": []}}, "feedback": {"overall": "Gut."}})
    return c, aid


def hand_out(aid, what, meanwhile=lambda ev: None):
    """An output through the queue: (its folder, {text key: values} of what the teacher is told and finds under the bell)."""
    api = Api()
    api._session.until = 1e12  # names visible, as an output needs
    got, folder, end = api._runner.emit, [], threading.Event()

    def emit(ev):
        got(ev)
        meanwhile(ev | {"api": api})
        folder.extend([ev["folder"]] if ev.get("step") == "exported" else [])
        if ev.get("type") == "task" and ev.get("state") in ("done", "error", "cancelled"):
            end.set()
    api._runner.emit = emit
    before = len([i for s in api.notices()["sessions"] for i in s["items"]])
    api.export(aid, what)
    assert end.wait(60)
    items = [i for s in notices.sessions()["sessions"] for i in s["items"]]
    told = {i["key"]: i["p"] for i in items[:len(items) - before] if i["warn"]}
    assert all(i["aid"] == aid for i in items[:len(items) - before] if i["warn"])  # leads to the assignment
    return library.Path(folder[0]), told


def test_older_texts_with_control_characters_can_be_handed_out(tmp_path, monkeypatch):
    """Read before #238: a divided word or a page break in a text, a comment or a title does not stop the output."""
    monkeypatch.setattr(export, "office", lambda: None)
    c, aid = assessed(transcript="Die Ent\ufffewicklung.\x0cSeite 2 \x02Text.", title="Arbeit\x0b 1", comment="Zitat: Ent\ufffewicklung \x0b gut")
    out, _ = hand_out(aid, ["feedback", "marked", "overview", "classpdf"])
    marked = body(next(out.glob("Test Eins*Text.docx")))
    assert "Die Ent-" in marked and "wicklung." in marked and "Seite 2" in marked
    assert "Zitat: Ent-" in body(next(out.glob("Test Eins*Feedback.docx")))
    assert "Test Eins" in [r[0].value for r in openpyxl.load_workbook(next(out.glob("*.xlsx"))).active.iter_rows()]


def test_a_single_text_and_the_tester_report_stand_control_characters():
    from penpal import config, testfeedback
    c, aid = assessed()
    with library.editing(aid) as a:
        a["pages"].append({"id": "p1", "file": "p.jpg", "text": "Die Ent\ufffewicklung.\x0cSeite 2", "note": "\x02x", "status": "read"})
    assert "Die Ent-\nwicklung.\nSeite 2" in body(Api().doc_word({"kind": "page", "aid": aid, "pid": "p1"}))
    config.log_file().write_text("\x1b[31mWARNING\x1b[0m broken\n")
    assert "WARNING" in body(testfeedback.report(library.out_dir("R")))


def marked(tmp_path, text, *errors, lang="de", names=("Test Eins", "Test Zwei")):
    """The marked text as [(line, margin mark, underlined words)] and its list of corrections as [(line, mark, words)]."""
    c, aid = assessed(names)
    sub = {"transcript": text, "errors": [{"quote": q, "mark": m, "correction": k} for q, m, k in errors]}
    d = docx.Document(str(export.marked_text_doc(tmp_path / "m.docx", c, library.get_assignment(aid), c["students"][0], sub, lang)[0]))
    rows = [(r.cells[1].text, r.cells[2].text, "|".join(x.text for x in r.cells[1].paragraphs[0].runs if x.underline)) for r in d.tables[0].rows]
    return rows, [tuple(x.text for x in r.cells) for r in d.tables[1].rows][1:]


def test_an_error_across_a_line_end_is_marked_on_both_lines_and_counted_once(tmp_path):
    rows, listed = marked(tmp_path, "Gestern ist der\nHünd nach Hause ge-\nlaufn und bellt.", ("der Hünd", "R", "der Hund"), ("gelaufn", "R", "gelaufen"))
    assert rows == [("Gestern ist der", "R", "der"), ("Hünd nach Hause ge-", "R", "Hünd|ge-"), ("laufn und bellt.", "", "laufn")]
    assert [x[:3] for x in listed] == [("1", "R", "der Hünd → der Hund"), ("2", "R", "gelaufn → gelaufen")]


def test_an_error_quoted_with_other_quotation_marks_or_a_full_stop_is_marked(tmp_path):
    rows, _ = marked(tmp_path, "Er sagt „halo“ laut\nund geht wek", ('"halo"', "R", "„hallo“"), ("wek.", "R", "weg"))
    assert [r[1:] for r in rows] == [("R", "„halo“"), ("R", "wek")]


def test_a_repeated_error_is_marked_place_by_place(tmp_path):
    rows, _ = marked(tmp_path, "Der Hünd und der\nHünd", ("der Hünd", "R", "der Hund"), ("der Hünd", "R", "der Hund"))
    assert [r[1:] for r in rows] == [("R R", "Der Hünd|der"), ("", "Hünd")]


def test_an_error_without_a_place_in_the_text_is_listed_all_the_same(tmp_path):
    rows, listed = marked(tmp_path, "Ein Schäferhünd.", ("hünd", "R", "hund"))
    assert rows[0][1:] == ("", "") and listed == [("–", "R", "hünd → hund", "Stelle im Text nicht gefunden")]


def test_the_same_error_once_on_a_line_and_once_across_a_line_end_counts_twice(monkeypatch):
    from penpal import assess, ollama
    e = {"quote": "der Hünd", "mark": "R", "correction": "der Hund", "note": ""}
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **k: {"errors": [e, e, e]})
    assert assess.language_errors("m", "Der Hünd und der\nHünd.", None, "biology", "de", text_lang="de") == [e, e]  # the third is invented


OFFICE = """#!{python} -I
import sys, zipfile
from pathlib import Path
out, bad = Path(sys.argv[sys.argv.index("--outdir") + 1]), 0
for f in map(Path, sys.argv[sys.argv.index("--outdir") + 2:]):
    if any(x in zipfile.ZipFile(f).read("word/document.xml").decode() for x in {fails!r}):
        bad = 1
    else:
        (out / (f.stem + ".pdf")).write_bytes(Path(__file__).with_name("one-page.pdf").read_bytes())
sys.exit(bad)
"""


def fake_office(monkeypatch, tmp_path, *fails):
    """A program in place of LibreOffice: one empty page per Word file. For a file with one of the texts in 'fails' it
    writes none and ends with 1 – as LibreOffice does, although the other PDFs are there."""
    import pypdfium2
    d = pypdfium2.PdfDocument.new()
    d.new_page(100, 100)
    d.save(str(tmp_path / "one-page.pdf"))
    d.close()
    exe = tmp_path / "soffice"
    exe.write_text(OFFICE.format(python=sys.executable, fails=fails))
    exe.chmod(0o755)
    monkeypatch.setattr(export, "office", lambda: str(exe))


def pdf_pages(f):
    import pypdfium2
    with pypdfium2.PdfDocument(str(f)) as d:
        return len(d)


@pytest.mark.skipif(not export.office(), reason="needs LibreOffice")
def test_libreoffice_leaves_out_only_the_file_it_cannot_read(tmp_path):
    good, bad, last = (tmp_path / f"{n}.docx" for n in "abc")
    docx.Document().save(good)
    docx.Document().save(last)
    bad.write_bytes(good.read_bytes()[:2000])
    assert export.to_pdfs([good, bad, last], tmp_path) == {good: tmp_path / "a.pdf", last: tmp_path / "c.pdf"}


def test_an_older_pdf_is_never_taken_for_the_new_one(tmp_path, monkeypatch):
    fake_office(monkeypatch, tmp_path, "Test")
    docx.Document().save(tmp_path / "a.docx")
    d = docx.Document()
    d.add_paragraph("Test")
    d.save(tmp_path / "b.docx")
    (tmp_path / "b.pdf").write_text("of yesterday")
    assert list(export.to_pdfs([tmp_path / "a.docx", tmp_path / "b.docx"], tmp_path)) == [tmp_path / "a.docx"]


def files(out):
    return sorted(f.name for f in out.iterdir())


def test_the_class_pdf_without_libreoffice_leaves_the_sheets_as_word_files(monkeypatch):
    monkeypatch.setattr(export, "office", lambda: None)
    _, aid = assessed()
    out, told = hand_out(aid, ["classpdf"])
    assert told == {"sf_no_pdf": {}}
    assert files(out) == ["Arbeit – Klasse.docx", "Test Eins – Feedback.docx", "Test Zwei – Feedback.docx"]


def test_a_sheet_missing_in_the_class_pdf_is_named_and_kept_as_a_word_file(monkeypatch, tmp_path):
    fake_office(monkeypatch, tmp_path, "Test Zwei")
    _, aid = assessed()
    out, told = hand_out(aid, ["classpdf"])
    assert told == {"sf_pdf_missing": {"names": "Test Zwei"}}
    assert files(out) == ["Arbeit – Klasse.pdf", "Test Zwei – Feedback.docx"]
    assert pdf_pages(out / "Arbeit – Klasse.pdf") == 2  # overview and the other sheet


def test_a_complete_class_pdf_stands_alone(monkeypatch, tmp_path):
    fake_office(monkeypatch, tmp_path)
    _, aid = assessed()
    out, told = hand_out(aid, ["classpdf"])
    assert files(out) == ["Arbeit – Klasse.pdf"] and told == {}


def test_a_class_pdf_that_failed_is_not_blamed_on_a_missing_libreoffice(monkeypatch, tmp_path):
    fake_office(monkeypatch, tmp_path, "Klassenübersicht")
    _, aid = assessed()
    out, told = hand_out(aid, ["feedback", "pdf", "classpdf"])
    assert told == {"sf_class_pdf_failed": {}}
    assert {"Arbeit – Klasse.docx", "Test Eins – Feedback.pdf", "Test Zwei – Feedback.pdf"} <= set(files(out))


def test_a_single_sheet_that_could_not_become_a_pdf_is_named_once(monkeypatch, tmp_path):
    fake_office(monkeypatch, tmp_path, "Test Zwei")
    _, aid = assessed()
    assert hand_out(aid, ["feedback", "pdf", "classpdf"])[1] == {"sf_pdf_missing": {"names": "Test Zwei"}}


def test_two_pupils_with_the_same_name_are_both_named_as_on_their_files(monkeypatch, tmp_path):
    fake_office(monkeypatch, tmp_path, "Test Eins")
    _, aid = assessed(["Test Eins", "Test Eins", "Test Zwei"])
    out, told = hand_out(aid, ["classpdf"])
    named = told["sf_pdf_missing"]["names"].split(", ")
    assert len(set(named)) == 2 and sorted(f"{n} – Feedback.docx" for n in named) == [f for f in files(out) if f.endswith("docx")]


CLASS = [f"Test {n}" for n in "Alba Bert Cora Dirk Elsa Falk Gina Hans Inge".split()]


def office_runs(monkeypatch, tmp_path, crash=""):
    """The fake LibreOffice, and how many files each run of it got. crash: with a sheet holding this text in the run, it
    ends before it has written anything."""
    fake_office(monkeypatch, tmp_path)
    exe, log = tmp_path / "soffice", tmp_path / "runs"
    head, _, rest = exe.read_text().partition("out, bad =")
    exe.write_text(f"""{head}docs = sys.argv[sys.argv.index("--outdir") + 2:]
with open({str(log)!r}, "a") as f:
    print(len(docs), file=f)
if {crash!r} and any({crash!r} in zipfile.ZipFile(d).read("word/document.xml").decode() for d in docs):
    sys.exit(1)
out, bad ={rest}""")
    return lambda: [int(n) for n in log.read_text().split()]


def test_libreoffice_starts_for_several_sheets_at_once_but_not_for_all(monkeypatch, tmp_path):
    runs = office_runs(monkeypatch, tmp_path)
    _, aid = assessed(CLASS)
    out, told = hand_out(aid, ["feedback", "pdf"])
    assert told == {} and files(out) == sorted(f"{n} – Feedback.{x}" for n in CLASS for x in ("docx", "pdf"))
    assert sum(runs()) == 9 and 1 < len(runs()) < 5


@pytest.mark.parametrize("what", [["feedback", "pdf"], ["classpdf"]])
def test_a_sheet_that_ends_libreoffice_costs_only_its_own_pdf(monkeypatch, tmp_path, what):
    office_runs(monkeypatch, tmp_path, crash="Test Cora")
    _, aid = assessed(CLASS)
    out, told = hand_out(aid, what)
    assert told == {"sf_pdf_missing": {"names": "Test Cora"}}
    if "classpdf" in what:
        assert pdf_pages(out / "Arbeit – Klasse.pdf") == 9  # overview and the other eight
    else:
        assert [f for f in files(out) if f.endswith("pdf")] == [f"{n} – Feedback.pdf" for n in CLASS if n != "Test Cora"]


def test_after_stop_every_sheet_written_so_far_has_its_pdf(monkeypatch, tmp_path):
    office_runs(monkeypatch, tmp_path)
    _, aid = assessed(CLASS)
    out, told = hand_out(aid, ["feedback", "pdf"],
                         lambda ev: ev.get("name") == "Test Bert" and ev["api"]._runner.cancel_flag.set())
    assert files(out) == [f"Test {n} – Feedback.{x}" for n in ("Alba", "Bert") for x in ("docx", "pdf")] and told == {}


def test_stop_does_not_wait_for_the_second_tries(monkeypatch, tmp_path):
    runs = office_runs(monkeypatch, tmp_path, crash="Test")
    _, aid = assessed(CLASS)
    _, told = hand_out(aid, ["feedback", "pdf"],
                       lambda ev: ev.get("name") == "Test Cora" and ev["api"]._runner.cancel_flag.set())
    assert runs() == [3] and told == {"sf_pdf_missing": {"names": "Test Alba, Test Bert, Test Cora"}}


@pytest.mark.skipif(sys.platform == "win32", reason="the fake program is a script")
def test_a_libreoffice_that_hangs_is_ended_with_all_it_started(monkeypatch, tmp_path):
    """The program only starts the real one and waits: ending just the first left the other running."""
    exe, pid = tmp_path / "soffice", tmp_path / "pid"
    exe.write_text(f"#!/bin/sh\nsleep 300 &\necho $! > {pid}\nwait\n")
    exe.chmod(0o755)
    monkeypatch.setattr(export, "office", lambda: str(exe))
    docx.Document().save(tmp_path / "a.docx")
    assert export.to_pdfs([tmp_path / "a.docx"], tmp_path, timeout=2) == {}
    if pid.exists():  # else it was ended before it had started anything
        state = subprocess.run(["ps", "-o", "stat=", "-p", pid.read_text().strip()], capture_output=True, text=True).stdout
        assert state.strip()[:1] in ("", "Z")


def test_names_hidden_during_the_output_are_there_again_later(monkeypatch, tmp_path):
    """The notice keeps the name; only the window hides it while names are hidden."""
    fake_office(monkeypatch, tmp_path, "Test Zwei")
    _, aid = assessed()
    _, told = hand_out(aid, ["classpdf"], lambda ev: setattr(ev["api"]._session, "until", 0))
    assert told == {"sf_pdf_missing": {"names": "Test Zwei"}}


@pytest.mark.parametrize("there, says", [(False, ("sf_no_pdf", {})), (True, ("sf_pdf_missing", {"names": "Test Zwei"}))])
def test_the_pdf_button_of_one_sheet_says_what_is_true(monkeypatch, tmp_path, there, says):
    fake_office(monkeypatch, tmp_path, "Test Zwei")
    if not there:
        monkeypatch.setattr(export, "office", lambda: None)
    c, aid = assessed()
    api = Api()
    api._session.until = 1e12
    got = api.export_sheet(aid, c["students"][1]["id"], "pdf")
    assert (got["says"], got["p"]) == says
    assert [(i["key"], i["p"], i["aid"]) for s in notices.sessions()["sessions"] for i in s["items"]] == [(*says, aid)]
    if there:
        assert api.export_sheet(aid, c["students"][0]["id"], "pdf")["file"].endswith("Test Eins – Feedback.pdf")


def test_errors_on_overlapping_words_both_have_their_line_and_mark(tmp_path):
    rows, listed = marked(tmp_path, "Gestern\ner geht nach Hause.", ("er geht", "T", "er ging"), ("geht nach", "Gr", "ging nach"), ("geht", "R", "gehht"))
    assert rows[1] == ("er geht nach Hause.", "T Gr R", "er geht| nach")
    assert [x[:2] for x in listed] == [("2", "T"), ("2", "Gr"), ("2", "R")]


def test_an_error_next_to_a_name_shows_the_name_and_never_the_mask(tmp_path):
    """The AI reads ▇▇▇ for every name and quotes it so; on the pupil's sheet stands what the pupil wrote."""
    rows, listed = marked(tmp_path, "Gestern\nMira Muster gehen heim. Lenas Hünd bellt.", ("▇▇▇ gehen", "Gr", "▇▇▇ geht"), ("▇▇▇ Hünd", "R", "▇▇▇ Hund"),
                          ("heim", "A", "zu ▇▇▇"), names=["Mira Muster", "Lena Berg"])
    assert rows[1] == ("Mira Muster gehen heim. Lenas Hünd bellt.", "Gr A R", "Muster gehen|heim|Lenas Hünd")
    assert [x[2] for x in listed] == ["Muster gehen → Muster geht", "heim → zu …", "Lenas Hünd → Lenas Hund"]


def test_an_error_whose_name_is_not_found_is_left_out_and_the_teacher_told():
    _, aid = assessed()
    with library.editing(aid) as a:
        next(iter(a["submissions"].values()))["errors"] += [{"quote": "▇▇▇ singt", "mark": "R", "correction": "▇▇▇ sang"}] * 2
    out, told = hand_out(aid, ["marked"])
    assert told == {"sf_marks_left_out": {"n": 2, "names": "Test Eins"}}
    assert not any("▇" in body(f) for f in out.glob("*.docx"))


def with_photos(aid, *kinds):
    """One page with a photo per pupil: 'good', 'damaged' or 'lost' (the file is gone)."""
    from PIL import Image
    with library.editing(aid) as a:
        d = library.assignment_dir(aid) / "pages"
        d.mkdir(exist_ok=True)
        for i, (sub, kind) in enumerate(zip(a["submissions"].values(), kinds)):
            a["pages"].append({"id": f"p{i}", "file": f"p{i}.jpg", "status": "read", "text": "Der Text."})
            sub["pages"] = [f"p{i}"]
            if kind == "good":
                Image.new("RGB", (300, 400), "white").save(d / f"p{i}.jpg")
            elif kind == "damaged":
                (d / f"p{i}.jpg").write_bytes(b"no picture")


def pictures(out):
    return [len(docx.Document(str(f)).inline_shapes) for f in sorted(out.glob("*Text.docx"))]


def test_a_page_deleted_during_the_output_is_skipped_and_the_pupil_named():
    _, aid = assessed(["Test Eins", "Test Zwei", "Test Vier"])
    with_photos(aid, "good", "good", "good")

    def delete(ev):  # the teacher deletes a page of this pupil while the output runs
        if ev.get("name") == "Test Zwei":
            with library.editing(aid) as a:
                a["pages"] = [p for p in a["pages"] if p["id"] != "p1"]
    out, told = hand_out(aid, ["marked"], delete)
    assert pictures(out) == [1, 1, 0] and told == {"sf_photos_missing": {"names": "Test Zwei"}}  # files by name: Eins, Vier, Zwei


def test_a_photo_that_is_lost_or_damaged_is_skipped_and_the_pupil_named():
    _, aid = assessed(["Test Eins", "Test Zwei", "Test Drei"])
    with_photos(aid, "lost", "damaged", "good")
    out, told = hand_out(aid, ["marked"])
    assert pictures(out) == [1, 0, 0] and told == {"sf_photos_missing": {"names": "Test Eins, Test Zwei"}}


def test_photos_the_teacher_deleted_to_save_data_are_not_reported_as_missing():
    c, aid = assessed()
    with_photos(aid, "good", "good")
    library.delete_photos(c["id"])
    out, told = hand_out(aid, ["marked"])
    assert pictures(out) == [0, 0] and told == {}


def test_the_page_of_the_syllabus_is_cited_in_the_language_of_the_sheet(tmp_path):
    c, aid = assessed()
    a = library.get_assignment(aid) | {"curriculum_refs": [{"title": "Topic", "doc": "Syllabus", "page": 4}]}
    sheet = lambda lang: body(export.feedback_doc(tmp_path / f"{lang}.docx", c, a, c["students"][0], a["submissions"][c["students"][0]["id"]], DE, lang))  # noqa: E731
    assert "(Syllabus, p. 4)" in sheet("en") and "(Syllabus, S. 4)" in sheet("de")


def test_the_preview_knows_the_language_of_the_sheet():
    """The window cites the syllabus in it (p. 4 / S. 4), as the sheet does."""
    _, aid = assessed()
    assert Api().get_assignment(aid)["sheet_lang"] == "de"
    with library.editing(aid) as a:
        a["template"]["feedback_lang"] = "en"
    assert Api().get_assignment(aid)["sheet_lang"] == "en"
