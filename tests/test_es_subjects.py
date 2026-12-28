"""All European Schools subjects (#108): each can be chosen, and for each of its years the official syllabus is
found – the syllabus itself, never a companion document on the same page, in the pupils' language or the only
language there is."""
import re

import pytest

from penpal import es_subjects, subjects, syllabi

ROWS = es_subjects.ROWS


def test_every_european_schools_subject_can_be_chosen():
    for sid, en, de, *_ in ROWS:
        s = subjects.SUBJECTS[sid]
        assert s["name"]["en"] and s["name"]["de"] and s["defaults"]["system"] == "es", sid
        assert subjects.template_for(sid)["blocks"], sid


def test_every_subject_has_its_syllabus_for_each_of_its_years():
    for sid, *_, levels in ROWS:
        for lvl in levels:
            assert syllabi.find("es", lvl, sid), (sid, lvl)


ES = [(e, lang) for e in syllabi.CATALOG if e["system"] == "es" for lang in ("de", "en")]


@pytest.mark.parametrize("entry, lang", ES, ids=lambda x: x if isinstance(x, str) else f"{x['subject']}-{x['level']}")
def test_a_newer_companion_document_on_the_page_is_never_taken_for_the_syllabus(entry, lang, monkeypatch):
    """Every page gets an invented, newer document (2099-…) next to the syllabus, in the class's language: the
    syllabus must still win – for Language 1 the one of the language taught."""
    match = ((entry.get("by_lang") or {}).get(lang) or entry)["match"]
    doc = re.match(r"(\d{4}-(?:\d\d-)?D-\d+)", match).group(1)
    html = (f'<a href="/S/{doc}-{lang}-2.pdf">syllabus</a><a href="/S/2099-01-D-99-{lang}-1.pdf">descriptors</a>'
            f'<a href="/S/2099-01-D-98-en-1.pdf">other</a>')
    monkeypatch.setattr(syllabi, "_get", lambda url, **kw: html.encode())
    url, _ = syllabi.resolve(entry, lang)
    assert doc in url


def test_language_1_takes_the_syllabus_of_the_language_taught(monkeypatch):
    pages = {"german": '<a href="/S/2016-09-D-45-de-5.pdf">x</a>', "english": '<a href="/S/2016-11-D-2-en-5.pdf">x</a>'}
    monkeypatch.setattr(syllabi, "_get", lambda url, **kw: next(v for k, v in pages.items() if k in url).encode())
    entry = syllabi.find("es", "s4-5", "es_l1")
    assert syllabi.resolve(entry, "de")[0].endswith("2016-09-D-45-de-5.pdf")
    assert syllabi.resolve(entry, "en")[0].endswith("2016-11-D-2-en-5.pdf")


def test_a_syllabus_in_one_language_only_is_taken_in_that_language(monkeypatch):
    monkeypatch.setattr(syllabi, "_get", lambda url, **kw: b'<a href="/S/2018-09-D-55-el-3.pdf">x</a>')
    url, lang = syllabi.resolve(syllabi.find("es", "s4-5", "es_ancient_greek"), "de")
    assert url.endswith("2018-09-D-55-el-3.pdf") and lang == "el"
