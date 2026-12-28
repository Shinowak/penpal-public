"""Curriculum entries in order (fixed rules, no AI): teaching time, kinds, chapters merged into their table topic."""
from penpal import curriculum


def _it(title, page=5, year="S1", quote=None, code=""):
    return {"title": title, "quote": quote or title, "page": page, "year": year, "code": code}


def test_titles_and_teaching_time():
    assert curriculum.clean_title("Planet Erde (4 Wochen)") == ("Planet Erde", "4 Wochen")
    assert curriculum.clean_title("Politik (6/7 Wochen)") == ("Politik", "6/7 Wochen")
    assert curriculum.clean_title("Einführung: Orientierung und Topografie: (8 Wochen)")[0] == "Einführung: Orientierung und Topografie"
    assert curriculum.clean_title("Klimadiagramm e")[0] == "Klimadiagramme"
    assert curriculum.clean_title("Migration in")[0] == "Migration in"  # a real short word stays
    assert curriculum.clean_title("Ur- und Frühgeschichte")[0] == "Ur- und Frühgeschichte"


def test_kinds_by_rule():
    items = [_it("Kommunikation in der Muttersprache", page=2, year=""), _it("Bewertungsziel 1: Wissen und Verstehen", page=11, year=""),
             _it("Gute Leistung. Globale Übereinstimmung mit den vorausgesetzten Kompetenzen", page=27, code="C"),
             _it("Wetter und Klima (8 Wochen)"), _it("Rotationsachse"), _it("Fokus liegt auf allen acht Schlüsselkompetenzen")]
    out = curriculum.rules(items, "human_sciences", "de")
    assert [x["kind"] for x in out] == ["key", "assessment", "other", "topic", None, "other"]
    assert out[3]["weeks"] == "8 Wochen" and all(x["uid"] for x in out)


def test_chapter_merged_into_table_topic_with_strand():
    items = [_it("Politik (6/7 Wochen)", page=9, year="S3"),
             _it("S3 historisches Thema: Politik", page=30, year="S3", quote="S3 historisches Thema: Politik"),
             _it("Globaler Klimawandel und Umweltprobleme (4 Wochen)", page=7, year="S2"),
             _it("Global Klimawandel und Umweltprobleme", page=24, year="S2", quote="S2 geografisches Thema: Global Klimawandel und Umweltprobleme")]
    out = curriculum.rules(items, "human_sciences", "de")
    assert [x["title"] for x in out] == ["Politik", "Globaler Klimawandel und Umweltprobleme"]
    assert out[0]["strand"] == "Geschichte" and out[1]["strand"] == "Geografie"
    assert out[0]["also"][0]["page"] == 30


def test_reference_seen_with_contents_and_old_refs_found():
    items = curriculum.rules([_it("Planet Erde (4 Wochen)"), _it("Rotationsachse"), _it("Jahreszeiten")], "human_sciences", "de")
    items[1].update(kind="content", parent=items[0]["uid"])
    items[2].update(kind="content", parent=items[0]["uid"])
    old_ref = {"title": "Planet Erde (4 Wochen)", "quote": "Planet Erde (4 Wochen)", "page": 5}  # saved before ordering
    text = curriculum.for_prompt(old_ref, items)
    assert text.startswith("Planet Erde (4 Wochen)") and "contents: Rotationsachse; Jahreszeiten" in text
    assert "part of the topic 'Planet Erde'" in curriculum.for_prompt(items[1], items)


def test_table_pages_by_shape():
    table = {"page": 5, "text": "\n".join(["Polis", "Demokratie", "Republik", "Imperium", "Karten lesen", "und gestalten"] * 4)}
    prose = {"page": 6, "text": "\n".join(["Die Schülerinnen und Schüler beschreiben den Blutkreislauf als geschlossenes System."] * 20)}
    hamburg = {"page": 7, "text": "\n".join(["• Vereinfachte Fotosynthese und Zellatmung und ihre Bedeutung", "aerob,", "anaerob,",
                                             "das Chlorophyll,", "der Chloroplast,", "Fachbegriffe"] * 4)}
    assert curriculum.table_pages([table, prose, hamburg]) == [5, 7]


def test_table_cells_only_if_on_the_page(monkeypatch):
    from penpal import ollama
    page = {"page": 9, "text": "Politik (6/7 Wochen)\nPolis\nDemokratie\nKlassengesellsch\naft\nSatelliten-\nbilder"}
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **k: {"cells": ["Polis", "Demokratie", "Klassengesellschaft",
                                                                        "Satellitenbilder", "Oligarchie", "Politik (6/7 Wochen)"]})
    assert curriculum.read_cells("m", page) == ["Polis", "Demokratie", "Klassengesellschaft", "Satellitenbilder",
                                                "Politik (6/7 Wochen)"]  # 'Oligarchie' is not on the page
    items = [{"title": "Politik", "quote": "Politik (6/7 Wochen)", "page": 9, "year": "S3", "code": ""}]
    got = curriculum.add_table_keywords("m", items, [dict(page, text=page["text"] * 3)])
    assert [x["title"] for x in got] == ["Politik", "Polis", "Demokratie", "Klassengesellschaft", "Satellitenbilder"]
    assert all(x.get("cell") for x in got[1:])


def test_year_headings_not_from_codes_or_sentences():
    from penpal import documents
    pages = [{"page": 15, "text": "Erkenntnisgewinnung\nE1.1 gehen mit Labormaterial sachgerecht um\nE2.3 planen Experimente"},
             {"page": 23, "text": "Jahrgangsstufen 5 und 6 (NWT) bereits grundlegende Kompetenzen erworben haben, die hier …"},
             {"page": 25, "text": "Themenbereich 1: Lebewesen bestehen aus Zellen\n7–9 1.2 Stoff- und Energieumwandlung bei Lebewesen\nFotosynthese"},
             {"page": 26, "text": "Jahrgangsstufe 10\nZelle als lebendes System"},
             {"page": 27, "text": "Einführungsphase\nE1\nQ2 Genetik"}]
    labels = [lab for _, _, lab in documents.year_marks(pages) if lab]
    assert labels == ["Jg. 7–9", "Jg. 10", "E1", "Q2"]


def test_numbered_topic_areas_and_bullets():
    out = curriculum.rules([_it("7–9 1.2 Stoff- und Energieumwandlung bei Lebewesen", page=25),
                            _it("Themenbereich 1: Lebewesen bestehen aus Zellen", page=25),
                            _it("• Bau der DNA und der RNA", page=30)], "biology", "de")
    assert (out[0]["code"], out[0]["title"]) == ("1.2", "Stoff- und Energieumwandlung bei Lebewesen")
    assert out[1]["kind"] == "other" and out[2]["title"] == "Bau der DNA und der RNA"
