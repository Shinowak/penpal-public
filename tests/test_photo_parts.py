"""Photos go along with a part only where something is drawn, labelled, ticked or filled in."""
import pytest

from penpal import assess


@pytest.mark.parametrize("task", [
    "Zeichne ein Klimadiagramm für Rom.",
    "Beschrifte die Teile der Zelle.",
    "Kreuze die richtige Antwort an.",
    "Trage die Werte in die Tabelle ein.",
    "Erstelle eine Mindmap zum Thema Wasser.",
    "Ergänze die Tabelle.",
    "Draw and label a diagram of the heart.",
    "Complète le tableau.",
    "Markiere die Kontinente in der Karte.",
])
def test_parts_with_something_on_the_page_get_the_photos(task):
    assert assess.part_needs_photo({"title": "", "task": task, "expectations": ""})


@pytest.mark.parametrize("task", [
    "Erkläre den Begriff Mitose.",
    "Werte das Klimadiagramm aus und beschreibe das Klima.",
    "Beschreibe die Karte M2.",
    "Nenne Ursachen der Kreuzzüge.",
    "Erläutere die chemische Verbindung Wasser.",
    "Describe the graph in source B.",
    "Vergleiche Sachsen und Bayern.",
    "Beurteile, ob die Strafe angemessen war.",
])
def test_pure_text_tasks_are_assessed_from_the_text(task):
    assert not assess.part_needs_photo({"title": "", "task": task, "expectations": "- Fachbegriffe richtig\n- zwei Beispiele"})


def test_the_marking_scheme_can_ask_for_the_photo_too():
    part = {"title": "Klima", "task": "Bearbeite Aufgabe 3.", "expectations": "- Temperaturkurve rot\n- Achsen beschriftet"}
    assert assess.part_needs_photo(part)


def test_how_a_drawing_looks_needs_the_photo():
    # the real S3 climate chart: 'Darstellung' is judged by neatness, ruler and colours – only visible in the photo
    part = {"title": "A3", "task": "Darstellung",
            "expectations": "• sauber: Lineal, richtige Farben, gut lesbar, Format eingehalten und Fläche gut genutzt?"}
    assert assess.part_needs_photo(part)
    assert assess.part_needs_photo({"title": "", "task": "Presentation", "expectations": "- drawn neatly with a ruler"})


def test_the_setting_decides_and_empty_work_is_looked_at():
    text_part = {"title": "", "task": "Erkläre den Begriff Mitose.", "expectations": ""}
    long_text = "wort " * 60
    assert not assess.photos_for({"image_analysis": True}, text_part, long_text)
    assert assess.photos_for({"image_analysis": "all"}, text_part, long_text)
    assert assess.photos_for({"image_analysis": True}, text_part, "nur drei Wörter")      # hardly any text: the photo is all there is
    assert not assess.photos_for({"image_analysis": False}, text_part, "nur drei Wörter")
