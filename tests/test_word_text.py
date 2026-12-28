"""Word files are read with every word the pupil or teacher wrote, none glued to the next (#235)."""
import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from penpal import export, typed

W = nsdecls("w")


@pytest.fixture
def read(tmp_path, monkeypatch):
    """The text of a Word file with these paragraphs (text or XML) in its body."""
    monkeypatch.setattr(export, "office", lambda: None)  # the text comes from the file, not from its layout

    def _read(*parts):
        d = Document()
        for p in parts:
            if p.startswith("<"):
                d.element.body.insert(len(d.element.body) - 1, parse_xml(p.replace(">", f" {W}>", 1)))
            else:
                d.add_paragraph(p)
        d.save(tmp_path / "Anna.docx")
        return "\n".join(typed.pages(tmp_path / "Anna.docx"))
    return _read


def _field(content, props=""):
    return f"<w:sdt><w:sdtPr>{props}</w:sdtPr><w:sdtContent>{content}</w:sdtContent></w:sdt>"


def _p(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def test_line_breaks_and_tabs_separate_words(read):
    assert read("Der Mond ist aufgegangen\ndie goldnen Sternlein", "Vorteile\tNachteile") == \
        "Der Mond ist aufgegangen\ndie goldnen Sternlein\nVorteile\tNachteile"


def test_tab_stops_set_for_a_paragraph_are_no_text(read):
    assert read('<w:p><w:pPr><w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs></w:pPr><w:r><w:t>Text</w:t></w:r></w:p>') == "Text"


def test_text_in_form_fields_is_read(read):
    cell = lambda x: f"<w:tc>{x}</w:tc>"  # noqa: E731
    assert read("Name: Anna Berg", _field(_field(_p("Meine Antwort"))),
                f"<w:tbl><w:tr>{cell(_p('Frage'))}{cell(_field(_p('im Feld')))}{_field(cell(_p('Feld als Zelle')))}</w:tr></w:tbl>") == \
        "Name: Anna Berg\nMeine Antwort\nFrage | im Feld | Feld als Zelle"


def test_the_prompt_of_an_empty_form_field_is_not_the_pupils_text(read):
    empty = _field(_p("Klicken Sie hier, um Text einzugeben."), "<w:showingPlcHdr/>")
    assert read("Name: Anna Berg", empty) == "Name: Anna Berg"


@pytest.mark.parametrize("off", ["0", "false"])
def test_a_form_field_marked_as_filled_is_read(read, off):
    assert read(_field(_p("Meine Antwort"), f'<w:showingPlcHdr w:val="{off}"/>')) == "Meine Antwort"


@pytest.mark.parametrize("chosen, text", [('<w:result w:val="1"/>', "stimmt nicht"), ('<w:default w:val="1"/>', "stimmt nicht"), ("", "stimmt")])
def test_the_choice_in_an_old_dropdown_field_is_read(read, chosen, text):
    entries = '<w:listEntry w:val="stimmt"/><w:listEntry w:val="stimmt nicht"/>'
    assert read(f'<w:p><w:r><w:t xml:space="preserve">Das </w:t></w:r><w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:ddList>{chosen}{entries}'
                '</w:ddList></w:ffData></w:fldChar></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>') == f"Das {text}"


def test_a_non_breaking_hyphen_stays(read):
    assert read("<w:p><w:r><w:t>Baden</w:t><w:noBreakHyphen/><w:t>Baden</w:t></w:r></w:p>") == "Baden-Baden"


def test_a_text_box_is_read_once_and_line_by_line(read):
    box = f"<w:txbxContent>{_p('Merke')}{_p('Quelle M1')}</w:txbxContent>"
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    assert read(f"<w:p><w:r><w:t>Text</w:t></w:r><w:r><mc:AlternateContent {mc}><mc:Choice Requires=\"wps\">{box}</mc:Choice>"
                f"<mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r><w:r><w:t>Mein Aufsatz</w:t></w:r></w:p>") == \
        "Text\nMerke\nQuelle M1\nMein Aufsatz"
