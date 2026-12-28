"""'Your best sentence' and 'even better like this' quote the pupil's own words (#239): the AI reads the text without
names – what it quotes is found again in the pupil's text, never handed out with ▇▇▇."""
import docx
import pytest
from PIL import Image

from penpal import export, library, ollama, pipeline, scales

TPL = {"sheet": [{"id": "best_sentence", "on": True, "w": "full"}, {"id": "improve", "on": True, "w": "full"}],
       "language": {"mark_errors": False}, "blocks": [{"id": "content", "kind": "parts", "weight": 100, "name": {"en": "Content", "de": "Inhalt"},
                   "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10}]}]}
TEXT = "Ich lebe gern hier. Mein Name ist Lena\nSchmidt und mein Freund heißt Ben. Lenas Hund bellt."


@pytest.fixture
def w(sandbox, monkeypatch, tmp_path):
    c = library.create_class("10a", "history", "10", "de-np15-he", ["Lena Schmidt", "Ben Kaya"])
    sid = c["students"][0]["id"]
    aid = library.create_assignment(c["id"], "Arbeit", "", TPL)["id"]
    with library.editing(aid) as a:
        Image.new("RGB", (30, 40), "white").save(tmp_path / "p.jpg")
        page = library.add_page(a, tmp_path / "p.jpg", (tmp_path / "p.jpg").read_bytes())
        page.update(student_id=sid, text=TEXT, status="read")
        library.submission(a, sid).update(transcript=TEXT, pages=[page["id"]], transcript_status="checked",
                                          assessment={"parts": {"A1": {"points": 6, "ai_points": 6}}, "feedback": {"overall": "Gut."}})
    r = pipeline.Runner(lambda e: None)
    monkeypatch.setattr(r, "_wake", lambda *a, **k: None)
    monkeypatch.setattr(r, "model", lambda: "m")
    notes = []
    monkeypatch.setattr(ollama, "notice", lambda key, **k: notes.append(key))

    def sheet(best: str, before: str = "", after: str = "", assess: bool = False) -> str:
        """What stands on the sheet when the AI, which reads ▇▇▇ for every name, quotes these sentences."""
        monkeypatch.setattr(ollama, "chat_json", lambda *a, **k: {
            "best_sentence": {"quote": best, "why": "Klar."}, "improve": {"before": before, "after": after}, "overall": "Gut.", "points": 6})
        r.assess_students(lambda **k: None, aid, [sid]) if assess else r.write_feedback_blocks(lambda **k: None, aid)
        a = library.get_assignment(aid)
        f = export.feedback_doc(sandbox["library"] / "s.docx", c, a, c["students"][0], a["submissions"][sid], scales.for_class(c), "de")
        d = docx.Document(str(f))
        return "\n".join([p.text for p in d.paragraphs] + [x.text for t in d.tables for row in t.rows for x in row.cells])
    return sheet, notes


@pytest.mark.parametrize("assess", [False, True])
def test_the_best_sentence_holds_the_pupils_own_words(w, assess):
    sheet, notes = w
    t = sheet("Mein Name ist ▇▇▇ ▇▇▇ und mein Freund heißt ▇▇▇.", assess=assess)
    assert "„Mein Name ist Lena Schmidt und mein Freund heißt Ben.“" in t and "▇" not in t and not notes


def test_the_sentence_to_improve_and_its_better_version_hold_the_name(w):
    t = w[0]("Ich lebe gern hier.", "▇▇▇ Hund bellt", "▇▇▇ Hund bellt laut.")
    assert "Lenas Hund bellt laut." in t and "Ich lebe gern hier." in t and "▇" not in t


def test_a_quote_that_is_not_in_the_text_is_left_out_and_said(w):
    sheet, notes = w
    t = sheet("▇▇▇ ist Königin von ▇▇▇.", "▇▇▇ Hund bellt", "▇▇▇ und ▇▇▇ bellen.")
    assert "▇" not in t and "Königin" not in t and "bellen" not in t
    assert notes == ["nt_own_words"]


@pytest.mark.parametrize("before, after", [
    ("Mein Name ist ▇▇▇ ▇▇▇ und mein Freund heißt ▇▇▇", "Mein Freund heißt ▇▇▇ und ich heiße ▇▇▇ ▇▇▇"),   # other order
    ("Mein Name ist ▇▇▇ ▇▇▇ und mein Freund heißt ▇▇▇", "Mein Freund heißt ▇▇▇."),                        # fewer names
    ("Ich lebe gern hier", "Ich lebe gern hier bei ▇▇▇.")])                                               # a new one
def test_a_better_version_where_it_is_not_certain_who_is_meant_is_left_out(w, before, after):
    sheet, notes = w
    t = sheet("Ich lebe gern hier.", before, after)
    assert "Mein Freund" not in t and "hier bei" not in t and "▇" not in t and notes == ["nt_own_words"]
