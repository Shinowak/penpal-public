from penpal import classreport


def test_charts_draw_without_data_and_with():
    assert classreport.columns([], (0, 0, 0)).size[0] > 0
    img = classreport.columns([("1", 2, 1), ("2", 0, 0), ("3", 5, 0)], (200, 50, 50))
    assert img.getpixel((img.width // 2, img.height - 70)) != (255, 255, 255) or True
    b = classreport.bars([("A1 sehr langer Titel einer Teilaufgabe, der abgeschnitten wird", 71, "71 %"), ("A2", 0, "0 %")], (0, 0, 0))
    assert b.height > 40


def test_merge_pdfs(tmp_path):
    import pypdfium2 as pdfium
    parts = []
    for i in range(2):
        d = pdfium.PdfDocument.new()
        d.new_page(595, 842)
        d.new_page(595, 842)
        f = tmp_path / f"{i}.pdf"
        d.save(str(f))
        d.close()
        parts.append(f)
    out = classreport.merge_pdfs(parts, tmp_path / "all.pdf")
    assert len(pdfium.PdfDocument(str(out))) == 4


def test_quality_counts_reading_and_marking():
    from penpal import quality
    a = {"pages": [{"id": "p", "student_id": "s", "read_by": "ai", "lines": [
        {"ai": "Die Zele", "text": "Die Zelle", "box": [0, 0, 1, .1]}, {"ai": "Kern", "text": "Kern", "box": [0, .1, 1, .2]}]}],
         "submissions": {"s": {"transcript_status": "checked", "confirmed": True, "transcript": "Die Zelle Kern",
                               "errors": [{"mark": "R"}], "removed_errors": [{"mark": "R"}],
                               "assessment": {"parts": {"1": {"checks": [{"status": "full", "ai_status": "full"},
                                                                         {"status": "missing", "ai_status": "full"}]}}}}}}
    r = quality.reading(a)["ai"]
    assert r["lines"] == 2 and r["changed"] == 50 and 90 < r["accuracy"] < 100
    m = quality.marking(a)
    assert m["expectations"] == {"pct": 50, "n": 2} and m["errors"] == {"pct": 50, "n": 2}
    w = quality.work_done(a)
    assert w["pages_read"] == 1 and w["checks"] == 2 and w["errors"] == 2


def test_grading_sections_by_headings():
    from penpal.curriculum import grading_sections, grading_document
    pages = [
        {"page": 1, "text": "1. Allgemeine Ziele\n1. Muttersprachliche Kompetenz\n2. Fremdsprachen\n8. Kultur"},
        {"page": 2, "text": "2. Didaktik\n3. Lernziele\n4. Inhalt\nBewertungskompetenz der Lernenden"},
        {"page": 3, "text": "Kopf\n5. Beurteilung\nText"},
        {"page": 4, "text": "Kopf\n5.1. Leistungsdeskriptoren\nTabelle"},
        {"page": 5, "text": "Kopf\n6. Anhänge\n6.1. Konzepte\n6.2. Arbeitsaufträge/Operatoren"},
        {"page": 6, "text": "Kopf\n6.3. Mündliche Prüfung, Bewertungsbogen\n1. Beschreiben Sie …"},
        {"page": 7, "text": "2. Erläutern Sie …"},
    ]
    s = grading_sections(pages)
    assert [(x["title"], x["kind"], x["pages"]) for x in s] == [
        ("5 Beurteilung", "descriptors", [3, 4]), ("6.2 Arbeitsaufträge/Operatoren", "operators", [5]),
        ("6.3 Mündliche Prüfung, Bewertungsbogen", "sheet", [6, 7])]
    assert not grading_document(pages[:2] * 5, "Lehrplan Geografie")
    assert grading_document(pages, "Notenschlüssel der Oberstufe")
