"""The window speaks like GLOSSARY.md (#66): words it avoids do not come back. Words with a second, right meaning
(test of an AI engine, suggestion for this computer) are left out here."""
import re
from pathlib import Path

import pytest

TEXTS = "\n".join((Path(__file__).parents[1] / "web" / f).read_text(encoding="utf-8") for f in ("i18n.js", "i18n-app.js", "i18n-hints.js"))


@pytest.mark.parametrize("word", ["Teilaufgabe", "Deckname", "Testpapier", "Leitlinie", "Einreichung", "Musterlösung", "KI-Note", "Checklisten-Note",
                                  "Schnellcheck", "Schnellkontrolle", "Denkstufe", "Gegenprüfung", "Stufenbeschreibung", "Einheitlichkeits-Check",
                                  "Was dir wichtig ist", "code name", "quickcheck", "your guidelines"])
def test_the_window_does_not_use_a_word_the_glossary_avoids(word):
    said = re.findall(r'"((?:[^"\\]|\\.)*)"', TEXTS)
    assert [s[:90] for s in said if word.lower() in s.lower()] == []
