"""Subjects: science for German schools and the European Schools (official criteria, official syllabi)."""
from penpal import subjects, syllabi


def test_biology_for_german_schools_has_no_es_criteria():
    tpl = subjects.template_for("biology")
    assert "criteria" not in tpl and "criteria" not in tpl["sections"]


def test_es_science_subjects_bring_their_official_criteria():
    assert [c["name"]["de"] for c in subjects.criteria_for("biology_es")][:3] == ["Fachkenntnisse und Verständnis", "Anwendung", "Bewertung"]
    assert len(subjects.criteria_for("integrated_science")) == 6
    for k in ("biology_es", "integrated_science"):
        tpl = subjects.template_for(k)
        assert "criteria" in tpl["sections"]
        assert all(p.get("criteria") for b in tpl["blocks"] for p in b["parts"])


def test_es_science_syllabi_are_in_the_catalogue():
    assert syllabi.find("es", "s1-3", "integrated_science")
    assert syllabi.find("es", "s4-5", "biology_es")
    s67 = syllabi.find("es", "s6-7", "biology_es")
    assert "D-27" in s67["match"]  # not the reference booklet on the same page


def test_hesse_biology_in_the_catalogue():
    assert syllabi.find("he", "sek1-gym", "biology") and syllabi.find("he", "go", "biology")


def test_links_with_query_protocol_relative_and_underscore_dates(monkeypatch):
    html = ('<a href="/x/Teil_C_Mod_Fremdsprachen_2015_11_16.pdf">old</a>'
            '<a href="/x/Teil_C_Mod_Fremdsprachen_2025_01_28.pdf?ts=17">new</a>'
            '<a href="//dokumente.example.org/blob/1/biologie-data.pdf">hh</a>')
    monkeypatch.setattr(syllabi, "_get", lambda url, **kw: html.encode())
    url, _ = syllabi.resolve({"index": "https://a.example.org/page", "match": r"Teil_C_Mod_Fremdsprachen_[\d_]+\.pdf$"})
    assert url.endswith("_2025_01_28.pdf")
    url, _ = syllabi.resolve({"index": "https://a.example.org/page", "match": r"/biologie[^/]*-data\.pdf$"})
    assert url == "https://dokumente.example.org/blob/1/biologie-data.pdf"


def test_new_plan_is_preferred_when_both_are_listed(monkeypatch):
    html = '<a href="/o/rahmenlehrplan-geschichte-go-teil-c.pdf?ts=1">alt</a><a href="/o/rlp-go-teil-c-geschichte-neu_26-27.pdf">neu</a>'
    monkeypatch.setattr(syllabi, "_get", lambda url, **kw: html.encode())
    url, _ = syllabi.resolve(syllabi.find("be", "go", "history"))
    assert url.endswith("-neu_26-27.pdf")


def test_berlin_brandenburg_hamburg_in_the_catalogue():
    for sys_, lvl in (("be", "sek1"), ("bb", "sek1"), ("be", "go"), ("hh", "sek1-gym"), ("hh", "sek1-sts"), ("hh", "go")):
        for subj in ("history", "geography", "biology", "english_l2"):
            assert syllabi.find(sys_, lvl, subj), (sys_, lvl, subj)
        assert lvl in syllabi.SYSTEMS[sys_]["levels"]


def test_es_science_subjects_have_official_descriptors_for_every_criterion_and_band():
    from penpal import scales
    bands = [b[0] for b in scales._ES_BANDS]
    for subj in ("biology_es", "integrated_science"):
        for c in subjects.criteria_for(subj):
            for lang in ("de", "en"):
                for b in bands:
                    assert len(subjects.descriptor(subj, c["id"], b, lang)) > 15, (subj, c["id"], b, lang)
        assert subjects.descriptor_source(subj, "de")["url"].startswith("https://www.eursc.eu/")


def test_self_test_finds_everything_the_app_needs(tmp_path):
    import json
    from penpal.__main__ import self_test
    out = tmp_path / "selftest.json"
    assert self_test(str(out)) == 0
    assert json.loads(out.read_text())["ok"] is True


def test_es_geography_s4_5_is_the_syllabus_not_the_newer_attainment_descriptors(monkeypatch):
    """The page lists the syllabus (2015-01-D-38) and the attainment descriptors (2016-12-D-20, newer) – checked
    against the live page on 2026-12-08: PenPal fetched the descriptors as 'curriculum'."""
    html = ('<a href="/Syllabuses/2015-01-D-38-en-2.pdf">Geography</a>'
            '<a href="/Syllabuses/2016-12-D-20-en-3.pdf">Geography – Attainment descriptors</a>')
    monkeypatch.setattr(syllabi, "_get", lambda url, **kw: html.encode())
    url, _ = syllabi.resolve(syllabi.find("es", "s4-5", "geography"), "en")
    assert url.endswith("2015-01-D-38-en-2.pdf")
