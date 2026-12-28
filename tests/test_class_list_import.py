"""Reading a class list (#33): every pupil once – no name lost, none merged, no heading or teacher taken for a pupil.
Test data only."""
import openpyxl
import pytest

from penpal import documents, students


@pytest.fixture(autouse=True)
def no_ai(monkeypatch):
    """A list that is read without the AI never starts it – here it would only hide a wrong reading for a minute."""
    from penpal import ollama

    def start(*a, **k):
        raise AssertionError("the AI was asked")
    monkeypatch.setattr(ollama, "start", start)


def csv(tmp_path, text):
    p = tmp_path / "liste.csv"
    p.write_text(text, encoding="utf-8")
    return students.read(str(p), "")


def test_greek_and_cyrillic_names_stay(tmp_path):
    assert csv(tmp_path, "Name\nΝίκος Παπαδόπουλος\nИван Петров\nAnna Berg\n") == \
        ["Νίκος Παπαδόπουλος", "Иван Петров", "Anna Berg"]


def test_two_pupils_with_the_same_name_stay_two(tmp_path):
    assert csv(tmp_path, "Name\nAnna Berg\nAnna Berg\nJonas Klein\n") == ["Anna Berg", "Anna Berg", "Jonas Klein"]
    assert students.same_names(["Anna Berg", "Anna Berg", "Jonas Klein"]) == ["Anna Berg"]


def test_one_column_last_name_comma_first_name_keeps_the_first_names(tmp_path):
    assert csv(tmp_path, "Nachname, Vorname\nBerg, Anna\nKlein, Jonas\n") == ["Anna Berg", "Jonas Klein"]


def test_a_title_row_and_teacher_or_class_lines_are_no_pupils(tmp_path):
    p = tmp_path / "liste.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in (["Schülerliste Klasse 5a", None], ["Klassenlehrer: Herr Muster", None], [None, None],
                ["Name", "Geburtstag"], ["Anna Berg", "2014-03-01"], ["Jonas Klein", "2014-05-02"], ["Klasse 5a", None]):
        ws.append(row)
    ws.merge_cells("A1:B1")
    wb.save(p)
    assert students.read(str(p), "") == ["Anna Berg", "Jonas Klein"]


def test_the_ai_check_compares_whole_words():
    assert students.in_document("Ann", "Anna Berg sitzt vorne") is False
    assert students.in_document("Anna", "Anna Berg sitzt vorne") is True


def test_an_ordinary_comma_csv_with_several_columns(tmp_path):
    assert csv(tmp_path, "Nachname,Vorname,Klasse\nBerg,Anna,5a\nLehrer,Max,5a\n") == ["Anna Berg", "Max Lehrer"]


def test_surnames_that_are_also_words_stay(tmp_path):
    assert csv(tmp_path, 'Name\n"Lehrer, Max"\n"Raum, Peter"\n"Date, Kenji"\nTutor Ben\n') == \
        ["Max Lehrer", "Peter Raum", "Kenji Date", "Tutor Ben"]


def test_last_name_comma_first_name_under_the_header_name(tmp_path):
    assert csv(tmp_path, "Name\nBerg, Anna\nKlasen, Jonas\n") == ["Anna Berg", "Jonas Klasen"]


# ------------------------------------------------------------------ the files teachers really have (#28)

NAMES = ["Zoë Müller", "Jürgen Groß", "Ana-María O'Brien"]


def test_a_german_excel_csv_keeps_umlauts_and_sharp_s(tmp_path):
    """Excel's ordinary 'CSV (Trennzeichen-getrennt)' is Windows-1252 with semicolons, not UTF-8."""
    p = tmp_path / "liste.csv"
    p.write_bytes("Nachname;Vorname\r\nMüller;Zoë\r\nGroß;Jürgen\r\nO'Brien;Ana-María\r\n".encode("cp1252"))
    assert students.read(str(p), "") == NAMES


def test_excels_unicode_text_is_read_too(tmp_path):
    p = tmp_path / "liste.csv"
    p.write_bytes("Vorname\tNachname\r\nZoë\tMüller\r\nJürgen\tGroß\r\nAna-María\tO'Brien\r\n".encode("utf-16"))
    assert students.read(str(p), "") == NAMES


def test_a_utf8_csv_with_byte_order_mark(tmp_path):
    p = tmp_path / "liste.csv"
    p.write_bytes("Vorname;Nachname\nZoë;Müller\nJürgen;Groß\nAna-María;O'Brien\n".encode("utf-8-sig"))
    assert students.read(str(p), "") == NAMES


def _xlsx(tmp_path, *sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for i, rows in enumerate(sheets):
        ws = wb.create_sheet(f"Blatt {i + 1}")
        for row in rows:
            ws.append(row)
    p = tmp_path / "liste.xlsx"
    wb.save(p)
    return students.read(str(p), "")


def test_an_excel_list_with_number_and_birthday_columns(tmp_path):
    import datetime
    assert _xlsx(tmp_path, [["Nr.", "Nachname", "Vorname", "geb."], [1, "Müller", "Zoë", datetime.date(2014, 3, 1)],
                            [2, "Groß", "Jürgen", None], [3, "O'Brien", "Ana-María", None]]) == NAMES


def test_an_excel_list_on_the_second_sheet(tmp_path):
    assert _xlsx(tmp_path, [], [["Name"], *([n] for n in NAMES)]) == NAMES


def test_an_excel_list_without_any_heading(tmp_path):
    assert _xlsx(tmp_path, [[i, n] for i, n in enumerate(NAMES, 1)]) == NAMES


def _word(tmp_path, build):
    import docx
    d = docx.Document()
    build(d)
    p = tmp_path / "liste.docx"
    d.save(p)
    return str(p)


def _ai(monkeypatch, pupils):
    """Word lists go through the AI: only its answer is given, the document is read for real."""
    from penpal import ollama
    seen = []
    monkeypatch.setattr(ollama, "start", lambda *a, **k: None)
    monkeypatch.setattr(ollama, "chat_json", lambda model, messages, *a, **k: (seen.append(messages[0]["content"]), {
        "pupils": [{"first": f, "last": la} for f, la in pupils]})[1])
    return seen


def test_a_word_table_reaches_the_ai_whole_and_invented_pupils_are_dropped(tmp_path, monkeypatch):
    def build(d):
        d.add_paragraph("Klasse 5a")
        t = d.add_table(rows=0, cols=2)
        for n in NAMES:
            first, last = n.split(" ")
            c = t.add_row().cells
            c[0].text, c[1].text = last, first
    path = _word(tmp_path, build)
    seen = _ai(monkeypatch, [("Zoë", "Müller"), ("Jürgen", "Groß"), ("Erfundener", "Schüler"), ("Ana-María", "O'Brien")])
    assert students.read(path, "m") == NAMES
    assert all(part in seen[0] for n in NAMES for part in n.split(" "))


def test_a_word_list_of_lines(tmp_path, monkeypatch):
    path = _word(tmp_path, lambda d: [d.add_paragraph(n, style="List Number") for n in NAMES])
    _ai(monkeypatch, [tuple(n.split(" ")) for n in NAMES])
    assert students.read(path, "m") == NAMES


def test_an_empty_file_gives_no_names_and_an_unknown_one_is_refused(tmp_path):
    assert csv(tmp_path, "") == [] and _xlsx(tmp_path, []) == []
    p = tmp_path / "liste.zip"
    p.write_bytes(b"x")
    with pytest.raises(students.UnsupportedList):
        students.read(str(p), "")


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8", "utf-8-sig", "utf-16"])
def test_a_text_file_keeps_its_umlauts_whatever_program_wrote_it(tmp_path, encoding):
    p = tmp_path / "erwartungen.txt"
    p.write_bytes("Größe der Zelle – „Äußeres“ genügt\n".encode(encoding))
    assert "Größe der Zelle – „Äußeres“ genügt" in "\n".join(pg["text"] for pg in documents.extract(p))


# ------------------------------------------------------------------ found in the review: what is uncertain is said

def _notes(path):
    return students.read_with_notes(str(path), "")


@pytest.mark.parametrize("encoding, sure", [("utf-8", True), ("utf-8-sig", True), ("utf-16", True), ("cp1252", False)])
def test_the_teacher_hears_when_the_letters_could_only_be_guessed(tmp_path, encoding, sure):
    p = tmp_path / "liste.csv"
    p.write_bytes("Vorname;Nachname\nZoë;Müller\n".encode(encoding))
    names, notes = _notes(p)
    assert names == ["Zoë Müller"] and [n["key"] for n in notes] == ([] if sure else ["c_import_guessed"])


def test_names_without_special_letters_are_never_uncertain(tmp_path):
    p = tmp_path / "liste.csv"
    p.write_bytes(b"Vorname;Nachname\nAnna;Berg\n")
    assert _notes(p) == (["Anna Berg"], [])


def test_one_damaged_letter_does_not_spoil_the_other_names(tmp_path):
    p = tmp_path / "liste.csv"
    p.write_bytes("Vorname;Nachname\nZoë;Müller\nJürgen;Groß\nBj".encode() + b"\xf6" + "rn;Weiß\n".encode())
    names, notes = _notes(p)
    assert names[:2] == ["Zoë Müller", "Jürgen Groß"] and [n["key"] for n in notes] == ["c_import_guessed"]


def test_utf16_without_its_mark_is_recognised(tmp_path):
    p = tmp_path / "liste.csv"
    p.write_bytes("Vorname;Nachname\r\nZoë;Müller\r\n".encode("utf-16-le"))
    assert _notes(p)[0] == ["Zoë Müller"]


@pytest.mark.parametrize("heading, cell", [("Name, Vorname", "Müller, Zoë"), ("Vor- und Nachname", "Zoë Müller"),
                                           ("Vorname und Nachname", "Zoë Müller"), ("Familienname, Vorname", "Müller, Zoë")])
def test_a_heading_for_the_whole_name_is_no_pupil(tmp_path, heading, cell):
    assert _xlsx(tmp_path, [[heading], [cell], ["Berg, Anna" if "," in cell else "Anna Berg"]]) == ["Zoë Müller", "Anna Berg"]


def test_a_second_sheet_with_names_is_not_dropped_silently(tmp_path):
    _xlsx(tmp_path, [["Name"], ["Anna Berg"]], [["Name"], ["Jonas Klein"], ["Ben Kurz"]])
    names, notes = _notes(tmp_path / "liste.xlsx")
    assert names == ["Anna Berg"] and notes == [{"key": "c_import_sheets", "p": {"sheet": "Blatt 1", "others": "Blatt 2 (2)"}}]


def test_a_cover_sheet_before_the_list_is_no_list(tmp_path):
    assert _xlsx(tmp_path, [["Gesamtschule Musterstadt"], ["Frau Beispiel, Sekretariat"]], [["Vorname", "Nachname"], ["Zoë", "Müller"]]) == ["Zoë Müller"]


def test_a_password_protected_excel_file_says_so(tmp_path):
    from penpal.app import Api
    p = tmp_path / "liste.xlsx"
    p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    r = Api().read_students(str(p))
    assert (r["ok"], r["key"]) == (False, "err_list_password")


def test_the_window_gets_the_notes_with_the_names(tmp_path):
    from penpal.app import Api
    p = tmp_path / "liste.csv"
    p.write_bytes("Vorname;Nachname\nZoë;Müller\n".encode("cp1252"))
    r = Api().read_students(str(p))
    assert r["names"] == ["Zoë Müller"] and r["notes"][0]["key"] == "c_import_guessed"


# ------------------------------------------------------------------ surnames in a column of their own, other headings (#235)

@pytest.mark.parametrize("ben", ["Ben", "Ben Luca"])
def test_a_list_without_headings_keeps_the_surnames_next_to_two_first_names(tmp_path, monkeypatch, ben):
    """Which column holds the first names is not said: the AI gets the whole table."""
    seen = _ai(monkeypatch, [("Anna Lena", "Berg"), (ben, "Kurz"), ("Cem", "Lind")])
    names = _xlsx(tmp_path, [["Berg", "Anna Lena"], ["Kurz", ben], ["Lind", "Cem"]])
    assert names == ["Anna Lena Berg", f"{ben} Kurz", "Cem Lind"] and "Berg\tAnna Lena" in seen[0]


def test_whole_names_without_a_heading_need_no_ai_next_to_repeated_or_other_columns(tmp_path):
    assert _xlsx(tmp_path, [[n, "Französisch" if i else "Latein", "weiblich", f"7{'ab'[i % 2]}"] for i, n in enumerate(NAMES + ["Cem Lind"])]) == \
        NAMES + ["Cem Lind"]


@pytest.mark.parametrize("heading", ["Schüler", "Schüler/in", "Schüler:in", "Schüler*in", "Schüler_in", "SchülerIn", "Schüler(in)",
                                     "Schüler/-in", "Schülerinnen", "Schüler/innen", "Schüler*innen", "Schueler/in"])
def test_the_heading_for_pupils_is_no_pupil(tmp_path, monkeypatch, heading):
    assert _xlsx(tmp_path, [[heading], ["Berg, Anna"], ["Kurz, Ben"]]) == ["Anna Berg", "Ben Kurz"]
    path = _word(tmp_path, lambda d: [d.add_paragraph(x) for x in (heading, "Anna Berg")])
    _ai(monkeypatch, [(heading, ""), ("Anna", "Berg")])  # the AI took the heading of a Word list for a pupil
    assert students.read(path, "m") == ["Anna Berg"]


MISSING = "c_import_surnames"


def test_a_sheet_that_needs_the_ai_is_not_dropped_for_another_one(tmp_path, monkeypatch):
    from penpal import ollama
    seen = []
    monkeypatch.setattr(ollama, "start", lambda *a, **k: None)
    monkeypatch.setattr(ollama, "chat_json", lambda model, messages, *a, **k: (seen.append(messages[0]["content"]), {"pupils": []})[1])
    for pupils in ([["Anna Lena", "Berg"], ["Ben", "Kurz"]], [["Anna", "Berg"], ["Ben", "Kurz"]]):
        _xlsx(tmp_path, pupils, [["Maria Berg", "0151"], ["Eva Kurz", "0160"]])
        assert "Ben\tKurz" in seen[-1] and "Maria Berg" in seen[-1]


@pytest.mark.parametrize("beside, told", [(["Luxemburg", "Trier", "Arlon", "Metz"], True), (["Luxemburg"] * 4, False),
                                          (["von Berg", "de Vries", "Kurz", "Öz"], True)])
def test_a_complete_list_is_read_without_the_ai_and_the_teacher_hears_when_it_may_lack_surnames(tmp_path, beside, told):
    pupils = ["Anna Schmidt", "Ben Kurz", "Cem Lind", "Dora Weiß"]
    assert _xlsx(tmp_path, [list(r) for r in zip(pupils, beside)]) == pupils
    assert [n["key"] for n in _notes(tmp_path / "liste.xlsx")[1]] == ([MISSING] if told else [])


def test_last_name_comma_first_name_is_complete_whatever_stands_beside(tmp_path):
    assert _xlsx(tmp_path, [["Berg, Anna", "Trier"], ["Kurz, Ben", "Metz"]]) == ["Anna Berg", "Ben Kurz"]
    assert _notes(tmp_path / "liste.xlsx")[1] == []


@pytest.mark.parametrize("surnames", [["Yilmaz", "Yilmaz", "Öz", "Öz", "Kurz"], ["von Berg", "de Vries", "Öz", "Kurz", "Lind"]])
@pytest.mark.parametrize("firsts", [["Anna Lena", "Ben", "Cem", "Dora", "Eva"], ["Anna Lena", "Ben Luca", "Cem Ali", "Dora Mia", "Eva Lea"]])
def test_repeated_surnames_and_those_of_two_words_never_go_missing_silently(tmp_path, monkeypatch, surnames, firsts):
    seen = _ai(monkeypatch, list(zip(firsts, surnames)))
    names = _xlsx(tmp_path, [list(r) for r in zip(firsts, surnames)])
    if seen:
        assert names == [f"{f} {s}" for f, s in zip(firsts, surnames)]
    else:
        assert [n["key"] for n in _notes(tmp_path / "liste.xlsx")[1]] == [MISSING]
