"""Marking scheme read from a file (#155): lines the AI reading dropped come back, the teacher is told."""
import copy

import pytest

from penpal import assess, ollama

# test data shaped like the biology test: the pupils' sheet first, then the marking scheme ("EHZ")
DOC = """Zellbiologie und Sexualerziehung
Ordne den Funktionsräumen einer Zelle die passende Funktion zu. | /5
Definiere folgende Begriffe: Mitose, Stammzelle, differenzierte Zelle, Gewebe, Organ | /10
Aufgabe 2
Ordne jedem Funktionsraum die passende Funktion zu. Trage den Buchstaben in die Tabelle ein.
Funktionsraum (Kompartiment) | Funktion (Buchstabe)
Zellkern
Aufgabe 3
Mitose:
__________________________________________________________________________________
Stammzelle:
__________________________________________________________________________________
Aufgabe 7
Erkläre diese Aussage kurz.
EHZ:
Aufgabe 2 (je 1 P):
Funktionsraum (Kompartiment) | Funktion
Zellkern | B – Steuerzentrale
Zellplasma | F – Produktion von Stoffen
Mitochondrium | D – Energiebereitstellung
Zellmembran | A – Ein- und Ausfuhrkontrolle
Zellwand | E – Stabilität und Formgebung
Aufgabe 3:
Mitose: Zellkernteilung mit vorheriger DNA-Verdopplung
Stammzelle: unspezialisierte und teilungsfähige Zelle eines Organismus
differenzierte Zelle: spezialisierte, kaum teilungsfähige Zelle eines Organismus
Gewebe: Verband gleichartiger Zellen mit gleicher Funktion
Organ: Funktionseinheit aus verschiedenen Geweben
Aufgabe 7 (2 P):
Kondome schützen vor einer ungewollten Schwangerschaft (1 P), und zugleich vor sexuell übertragbaren Infektionen (1 P).
"""

TEMPLATE = {"blocks": [{"id": "content", "kind": "parts",
                        "parts": [{"id": f"A{i}", "max": 0, "expectations": ""} for i in (2, 3, 7)]}]}

# what the AI reading gave back in the teacher's case: only the first line of each task
DROPPED = {"parts": [
    {"id": "A2", "task": "Ordne zu", "max": 5, "expectations": "• Zellkern: B – Steuerzentrale"},
    {"id": "A3", "task": "Definiere", "max": 10, "expectations": "• Mitose: Zellkernteilung mit vorheriger DNA-Verdopplung"},
    {"id": "A7", "task": "Erkläre", "max": 2, "expectations": "• Kondome schützen vor einer ungewollten Schwangerschaft (1 P), "
     "und zugleich vor sexuell übertragbaren Infektionen (1 P)."}],
    "has_material": False}


def _read(monkeypatch, answer):
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **kw: copy.deepcopy(answer))
    r = assess.read_marking_scheme("m", DOC, TEMPLATE, "de")
    return r, {p["id"]: assess.expectation_items(p["expectations"]) for p in r["parts"]}


def test_dropped_lines_of_the_scheme_come_back(monkeypatch):
    r, items = _read(monkeypatch, DROPPED)
    assert len(items["A3"]) == 5
    assert any(i.startswith("Organ: Funktionseinheit") for i in items["A3"])
    assert len(items["A2"]) == 5  # the five rows of the table, without its header
    assert not any(i.startswith("Funktionsraum") for i in items["A2"])


def test_the_teacher_is_told_what_was_added(monkeypatch):
    r, _ = _read(monkeypatch, DROPPED)
    assert r["added"] == {"A2": 4, "A3": 4}


def test_lines_the_ai_kept_are_not_doubled(monkeypatch):
    # the AI split A7 differently; its wording is in the document, so nothing is added
    r, items = _read(monkeypatch, DROPPED)
    assert len(items["A7"]) == 1
    assert "A7" not in r["added"]


def test_task_wording_of_the_pupils_sheet_is_no_expectation(monkeypatch):
    _, items = _read(monkeypatch, DROPPED)
    every = " ".join(" ".join(v) for v in items.values())
    assert "Erkläre diese Aussage" not in every and "Trage den Buchstaben" not in every


def test_a_cut_off_expectation_is_completed_and_a_line_with_two_point_marks_split(monkeypatch):
    cut = copy.deepcopy(DROPPED)
    cut["parts"][2]["expectations"] = "• Kondome schützen vor einer ungewollten Schwangerschaft (1 P)"
    r, items = _read(monkeypatch, cut)
    assert items["A7"] == ["Kondome schützen vor einer ungewollten Schwangerschaft (1 P)",
                           "und zugleich vor sexuell übertragbaren Infektionen (1 P)."]
    assert r["added"]["A7"] == 1


def test_a_grid_or_table_with_task_names_adds_nothing(monkeypatch):
    # assessment criteria laid out as a table: rows start with 'A1', 'Frage 1' – no task headings of a scheme
    doc = ("Bewertungskriterien: Aufsatz\nFrage 1 | BEURTEILEN | Beurteilen Sie die Klimapolitik.\n"
           "A1  Einleitung | / 2 | Thema und Leitfrage genannt. | Thema vage. | Keine Einleitung.\n"
           "A2  Hauptteil | / 2 | Jeder Absatz nach PEEL. | teilweise | fehlt\n"
           "Umrechnung in die Note\n28 bis 30 | 9,5 bis 10\n")
    answer = {"parts": [{"id": "A1", "task": "x", "max": 2, "expectations": "• Legt Kriterien offen\n• Prüft mit Daten"},
                        {"id": "A2", "task": "y", "max": 2, "expectations": "• Bezieht alle drei Werte ein"}],
              "has_material": False}
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **kw: copy.deepcopy(answer))
    r = assess.read_marking_scheme("m", doc, TEMPLATE, "de")
    assert r["added"] == {}
    assert [p["expectations"] for p in r["parts"]] == [p["expectations"] for p in answer["parts"]]


def test_reading_the_file_tells_the_teacher_in_the_activity_log(sandbox, monkeypatch):
    from penpal import library, pipeline
    c = library.create_class("7 Bio", "biology", "7", "de-sek1", ["Pupil One"])
    tpl = {"blocks": [{"id": "content", "kind": "parts", "parts": [
        {"id": "A1", "max": 4, "expectations": ""}, {"id": "A2", "max": 5, "expectations": ""},
        {"id": "A3", "max": 10, "expectations": ""}, {"id": "A7", "max": 2, "expectations": ""}]}]}
    a = library.create_assignment(c["id"], "Zellen", "", tpl)
    a["materials"] = [{"file": "ehz.docx", "kind": "scheme", "name": "ehz.docx", "state": "reading"}]
    library.save_assignment(a)
    (library.assignment_dir(a["id"]) / "material").mkdir(exist_ok=True)
    answer = copy.deepcopy(DROPPED)
    answer["parts"].insert(0, {"id": "A1", "task": "Beschrifte", "max": 4, "expectations": "• Beschriftung der Tierzelle"})
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **kw: copy.deepcopy(answer))
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    pipeline.Runner(lambda e: None).understand_material(lambda **kw: None, a["id"], 0, DOC)
    log = {e["key"]: e.get("p") for e in library.get_assignment(a["id"])["ai_log"]}
    assert log["act_scheme_lines_added"] == {"n": 8, "tasks": "A2, A3"}
    assert log["act_scheme_thin"] == {"tasks": "A1"}
    parts = {p["id"]: p for p in library.get_assignment(a["id"])["template"]["blocks"][0]["parts"]}
    assert len(assess.expectation_items(parts["A3"]["expectations"])) == 5


SCHEME_ONLY = """Erwartungshorizont
Aufgabe 1:
Zellkern: Steuerzentrale der Zelle
Hinweis: Rechtschreibung nicht werten
Summe: 4 P
Lösungsweg siehe Heft
Mitochondrium: Energiebereitstellung
3. Definitionen
Mitose: Zellkernteilung mit vorheriger DNA-Verdopplung
"""


def _restore(doc, parts):
    parts = copy.deepcopy(parts)
    return assess.restore_scheme_lines(doc, parts), {p["id"]: assess.expectation_items(p["expectations"]) for p in parts}


def test_marking_notes_are_no_expectations_and_a_note_inside_the_scheme_is_no_scheme_start():
    added, items = _restore(SCHEME_ONLY, [{"id": "A1", "expectations": "• Zellkern: Steuerzentrale der Zelle"},
                                          {"id": "A3", "expectations": ""}])
    assert items["A1"] == ["Zellkern: Steuerzentrale der Zelle", "Mitochondrium: Energiebereitstellung"]
    assert added == {"A1": 1}


def test_a_bare_number_heading_ends_the_task_before_it():
    _, items = _restore(SCHEME_ONLY, [{"id": "A1", "expectations": "• Zellkern: Steuerzentrale der Zelle"}])
    assert not any(i.startswith("Mitose") for i in items["A1"])


def test_a_task_the_ai_left_empty_gets_nothing_from_a_sheet_without_scheme_heading():
    doc = "Aufgabe 1\nBeschrifte die Tierzelle mit allen Fachbegriffen.\nAufgabe 2\nErkläre die Aussage kurz.\n"
    added, items = _restore(doc, [{"id": "A1", "expectations": ""}, {"id": "A2", "expectations": ""}])
    assert added == {} and items == {"A1": [], "A2": []}


# ------------------------------------------------------------------ one line of a marking scheme = one expectation (#237)

def test_short_expectations_are_expectations():
    assert assess.expectation_items("• CO2\n• Wasser\n• O2\n- pH") == ["CO2", "Wasser", "O2", "pH"]


@pytest.mark.parametrize("line", ["3.10.1990 Wiedervereinigung", "3. 10. 1990 Wiedervereinigung", "3. Oktober 1990: Wiedervereinigung",
                                  "19. Jahrhundert", "3.5 cm hohe Säule für Mai", "-5 °C im Januar", "- 5 °C", "–5 °C", "-OH als Gruppe",
                                  "1914 Kriegsbeginn", "5 °C"])
def test_a_number_a_date_or_a_minus_at_the_start_belongs_to_the_expectation(line):
    assert assess.expectation_items(line) == [line]


@pytest.mark.parametrize("line,text", [("1. Kern", "Kern"), ("12) Kern", "Kern"), ("2) 3.5 cm", "3.5 cm"), ("- Kern", "Kern"), ("•Kern", "Kern"),
                                       ("– Kern", "Kern"), ("* Kern", "Kern"), ("1.Kern", "Kern"), ("1. Decke", "Decke"), ("2. Marktform", "Marktform"), ("• -5 °C", "-5 °C"),
                                       ("- 3 Beispiele nennen", "3 Beispiele nennen")])
def test_numbering_and_bullets_are_left_out(line, text):
    assert assess.expectation_items(line) == [text]


def test_empty_lines_labels_and_mere_points_are_no_expectations():
    assert assess.expectation_items("\n-\n•\n1.\na)\n/ 5\n2 P\n____\n2 BE\nKern") == ["Kern"]


def test_short_lines_and_numbers_of_the_scheme_come_back_whole():
    parts = [{"id": "A1", "expectations": "• Wasser"}, {"id": "A2", "expectations": "• Mauerfall am 9. November"}]
    assess.restore_scheme_lines("EHZ:\nAufgabe 1\n• Wasser\n• CO2\n-5 °C im Januar\n2 P\nAufgabe 2\nMauerfall am 9. November\n"
                                "3.10.1990\n3.10.1990 Wiedervereinigung\n", parts)
    assert assess.expectation_items(parts[0]["expectations"]) == ["Wasser", "CO2", "-5 °C im Januar"]
    assert assess.expectation_items(parts[1]["expectations"])[-1] == "3.10.1990 Wiedervereinigung"
