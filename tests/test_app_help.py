"""The assistant knows the workflow as it is today and what is missing next (#231)."""
import re
from pathlib import Path

import pytest

from penpal import apphelp, chat, library

I18N = "".join((Path(__file__).parents[1] / "web" / f).read_text(encoding="utf-8") for f in ("i18n.js", "i18n-app.js"))
# what a teacher may ask about; a new main function goes here and into the help
FUNCTIONS = {
    "de": ["Schnellkorrektur", "Nachdenken", "gründliches Nachdenken", "Ganze Klasse neu lesen", "Zeile neu lesen", "erste Einschätzung", "Einheitlichkeit prüfen",
           "Anonym", "Klassen-PDF", "Rückmeldebogen je Schüler:in", "Text mit Korrekturzeichen", "Übersichtstabelle", "Papierkorb", "Gelerntes",
           "Textbausteine", "Live ansehen", "Aktuellen Lehrplan holen", "Vorgaben", "Nach Aufgabe", "Alle Fotos", "Handschrift-Turbo", "Rückgängig"],
    "en": ["Quick marking", "Thinking", "Thorough thinking", "Read the whole class again", "Read line again", "first impression", "Check consistency",
           "Anonymous", "Class PDF", "Feedback sheet per pupil", "Text with correction marks", "Overview table", "Bin", "Learned",
           "Your phrases", "Watch live", "Fetch current curriculum", "guidance", "By task", "All photos", "Handschrift-Turbo", "Undo"],
}


@pytest.mark.parametrize("lang", ["de", "en"])
def test_the_help_covers_every_section_and_function_by_its_name_in_the_window(lang):
    text = " ".join(apphelp.text(lang).split())
    tabs = dict(re.findall(r'tab_(\w+): "([^"]+)"', next(line for line in I18N.splitlines() if f'"{apphelp.SECTIONS[lang]["subs"]}"' in line)))
    assert apphelp.SECTIONS[lang] == {k: tabs[k] for k in apphelp.SECTIONS[lang]}
    assert all(name in text for name in [*tabs.values(), *FUNCTIONS[lang]]), [n for n in FUNCTIONS[lang] if n not in text]
    labels = re.findall(r"„([^“]+)“" if lang == "de" else r"“([^”]+)”", text)
    assert len(labels) > 15 and [x for x in labels if x not in I18N] == []      # no button that does not exist


@pytest.fixture
def a(sandbox):
    c = library.create_class("7a", "history", "7", "de-1-6", ["Zyxa Quorbel", "Brimo Talvek"])
    tpl = {"blocks": [{"id": "b", "kind": "parts", "weight": 100, "name": {"en": "C"}, "parts": [{"id": "A1", "title": "", "max": 4}]}]}
    x = library.create_assignment(c["id"], "KA", "", tpl)
    x["sids"] = [s["id"] for s in c["students"]]
    return x


def test_what_is_next_is_in_the_state_at_every_stage(a):
    part, (one, two) = a["template"]["blocks"][0]["parts"][0], a["sids"]
    step = lambda: apphelp.state(a, "de").split("NEXT STEP: ")[1]  # noqa: E731
    assert step() == "'Arbeit & Kriterien' – no tasks or marking scheme yet."
    part.update(task="Erkläre.", max=0)
    assert step() == "'Arbeit & Kriterien' – no maximum points for A1."
    part["max"] = 4
    assert step() == "'Abgaben' – no photos or files yet."
    a["pages"] = [{"id": "p1", "status": "read", "student_id": one}, {"id": "p2", "status": "read", "student_id": None}]
    library.submission(a, one).update(pages=["p1"], transcript="Text", transcript_status="auto")
    assert step() == "'Abgaben' – 1 page(s) without a pupil."
    a["pages"][1]["student_id"] = two
    assert step() == "'Texte prüfen' – 1 text(s) not checked."
    a["submissions"][one]["transcript_status"] = "checked"
    assert step().startswith("'Bewerten' – the teacher's guidance is missing")
    a["template"]["teacher_focus"] = "streng"
    assert step() == "'Bewerten' – 1 work(s) not assessed."
    a["submissions"][one]["assessment"] = {"parts": {}}
    assert step() == "'Bewerten' – 1 proposal(s) not confirmed."
    a["submissions"][one]["confirmed"] = True
    assert "MISSING: nothing" in apphelp.state(a, "de") and step() == "'Ausgeben & Drucken'."


def test_the_state_and_the_open_section_are_sent_to_the_ai(a):
    sent = chat.context(a, library.get_class(a["class_id"]), "de", False, "subs")
    assert "section 'Abgaben' open" in sent and "NEXT STEP: 'Arbeit & Kriterien'" in sent and "strictly by the marking scheme" in sent


def test_the_assistant_knows_that_spelling_in_handwriting_is_not_reliable():
    """Asked whether language can be assessed, it must not promise it (#296)."""
    de, en = (" ".join(apphelp.text(x).split()) for x in ("de", "en"))
    assert "Schülerfehler bleiben stehen" not in de and "zur Bewertung der Sprache taugt PenPal noch nicht" in de
    assert "Pupils' mistakes stay" not in en and "not yet suited to assessing language" in en
