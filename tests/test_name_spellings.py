"""One name recogniser (#58, ADR 0014): every name of the class is found however it is written – genitive, part of a
double name, 'Last, First' lists, umlaut spellings – in what the window shows with names hidden and in what goes to
the AI. In doubt masked; a name inside another word ('Benutzer') stays, so pupils' texts are not torn apart."""
import unicodedata

import pytest

from penpal import privacy

CLS = {"id": "c1", "students": [{"id": "s1", "name": "Lena Schmidt"}, {"id": "s2", "name": "Anna-Lena Müller"},
                                {"id": "s3", "name": "Weber, Tom"}, {"id": "s4", "name": "Ben Krause"}]}
PARTS = privacy._name_parts(CLS)
M = "▇▇▇"


@pytest.mark.parametrize("text, masked", [
    ("Lenas Text", f"{M} Text"),
    ("Schmidts Aufsatz", f"{M} Aufsatz"),
    ("Lena's Heft", f"{M} Heft"),
    ("Anna schreibt", f"{M} schreibt"),
    ("Anna-Lena schreibt", f"{M} schreibt"),
    ("Tom Weber fehlt", f"{M} {M} fehlt"),
    ("Weber fehlt", f"{M} fehlt"),
    ("Mueller, Muller, Müller", f"{M}, {M}, {M}"),
    (unicodedata.normalize("NFD", "Müller fehlt"), f"{M} fehlt"),
    ("Lena_Schmidt.jpg", f"{M}_{M}.jpg"),
])
def test_every_spelling_of_a_name_is_masked(text, masked):
    assert privacy.mask_text(text, PARTS) == masked


def test_a_name_inside_another_word_stays():
    assert privacy.mask_text("Der Benutzer tomt nicht", PARTS) == "Der Benutzer tomt nicht"


def test_a_decomposed_name_in_the_class_list_is_found_too():
    cls = {"id": "c2", "students": [{"id": "s1", "name": unicodedata.normalize("NFD", "Jürgen Öz")}]}
    assert privacy.mask_text("Jürgen und Oez", privacy._name_parts(cls)) == f"{M} und {M}"


def _label(sid):
    return privacy.label(privacy.pseudonyms(CLS)[sid])


@pytest.mark.parametrize("text, sid, rest", [
    ("Bens Heft", "s4", "s Heft"), ("Schmidts Aufsatz", "s1", "s Aufsatz"),
    ("Anna schreibt", "s2", " schreibt"), ("Mueller schreibt", "s2", " schreibt"),
    ("Tom Weber fehlt", "s3", " fehlt"), ("Weber, Tom fehlt", "s3", " fehlt"), ("Weber fehlt", "s3", " fehlt"),
])
def test_for_the_ai_every_spelling_becomes_the_pupils_pseudonym(text, sid, rest):
    assert privacy.to_pseudonyms(text, CLS) == _label(sid) + rest


def test_the_genitive_comes_back_with_the_name():
    sent = privacy.to_pseudonyms("Wie steht Schmidts Text?", CLS)
    assert "Schmidt" not in sent
    assert privacy.from_pseudonyms(sent, CLS) == "Wie steht Lena Schmidts Text?"


def test_a_part_two_pupils_share_is_masked():
    assert privacy.to_pseudonyms("Lena fehlt, Lenas Heft", CLS) == "▇▇▇ fehlt, ▇▇▇s Heft"   # Lena Schmidt, Anna-Lena


def test_ss_and_sz_are_one_name_both_ways():
    cls = {"id": "c3", "students": [{"id": "s1", "name": "Jonas Weiss"}, {"id": "s2", "name": "Mia Strauß"}]}
    parts = privacy._name_parts(cls)
    assert privacy.mask_text("Weiß und Weiss, Strauss und Strauß", parts) == f"{M} und {M}, {M} und {M}"
    assert "Wei" not in privacy.to_pseudonyms("Weiß fehlt", cls)


def test_a_closing_quote_after_a_name_stays():
    assert privacy.mask_text("'Ben' sagt „Ben“", PARTS) == f"'{M}' sagt „{M}“"
    assert privacy.mask_text("Jonas' Heft", privacy.name_parts(["Jonas Weiss"])) == f"{M} Heft"


def test_observations_keep_no_name_in_any_spelling(sandbox):
    from penpal import learning
    cls = {"id": "c1", "subject": "history", "students": CLS["students"]}
    learning.note(cls, {"quotes": ["Schmidts Antwort war gut", "Mueller schreibt"], "ai": "Weber fehlt"})
    o = learning.observations()[-1]
    assert o["quotes"] == ["[Name] Antwort war gut", "[Name] schreibt"] and o["ai"] == "[Name] fehlt"


# ------------------------------------------------------------------ 'von der', 'de la' (#242)

NOBLE = privacy.name_parts(["Max von der Quorbel", "Rosa de la Zyx", "Anis al-Brimo"])


def test_von_der_in_one_name_leaves_the_little_words_of_every_text():
    text = "Der Einfluss von der Sonne auf der Erde: la mer de glace, al dente."
    assert privacy.mask_text(text, NOBLE) == text


@pytest.mark.parametrize("text, masked", [
    ("Max von der Quorbel fehlt", f"{M} {M} fehlt"), ("Von der Quorbels Heft", f"{M} Heft"), ("Quorbel fehlt", f"{M} fehlt"),
    ("Rosa de la Zyx", f"{M} {M}"), ("Brimo und al-Brimo", f"{M} und {M}"),
])
def test_the_little_words_are_hidden_with_the_surname(text, masked):
    assert privacy.mask_text(text, NOBLE) == masked


@pytest.mark.parametrize("name, text", [("Van Nguyen", "Van fehlt"), ("Nguyen, Van", "Van fehlt"), ("Max Le", "Le fehlt")])
def test_a_little_word_that_is_the_whole_first_or_last_name_is_hidden(name, text):
    assert privacy.mask_text(text, privacy.name_parts([name])) == f"{M} fehlt"


def test_the_pseudonym_stands_for_the_whole_name_with_von_der():
    cls = {"id": "c4", "students": [{"id": "s1", "name": "von der Quorbel, Max"}, {"id": "s2", "name": "Mia Brimo"}]}
    me = privacy.label(privacy.pseudonyms(cls)["s1"])
    for said in ("Max von der Quorbel", "von der Quorbel, Max", "von der Quorbel", "Quorbel"):
        assert privacy.to_pseudonyms(f"{said} fehlt von der Stunde", cls) == f"{me} fehlt von der Stunde"


@pytest.mark.parametrize("asked, fits", [("von der Quorbel", True), ("Max von der Quorbel", True), ("der Quorbel", True), ("von der", False),
                                         ("von der Brimo", False)])
def test_a_pupil_is_found_by_the_name_with_von_der(asked, fits):
    assert privacy.name_fits(asked, "Max von der Quorbel") is fits


# ------------------------------------------------------------------ further spellings (#242)

@pytest.mark.parametrize("name, text", [
    ("Liam O'Zorbel", "Liam O’Zorbel"), ("Liam O’Zorbel", "Liam O'Zorbel"), ("Liam O'Zorbel", "Liam OZorbel"),
    ("Łukasz Wrzyk", "Lukasz Wrzyk"), ("Lukasz Wrzyk", "Łukasz Wrzyk"),
    ("Mia Sørvik", "Mia Sorvik"), ("Mia Sorvik", "Mia SØRVIK"), ("Mia Sørvik", "Mia Soervik"), ("Mia Kjær", "Mia Kjaer"), ("Mia Kjaer", "Mia Kjær"),
    ("Anna-Lena Quorbel", "Annalena Quorbel"), ("Annalena Quorbel", "Anna-Lena Quorbel"), ("Mia Đorđić", "Mia Dordic"),
])
def test_other_spellings_of_a_name_are_hidden(name, text):
    cls = {"id": "c", "students": [{"id": "s", "name": name}]}
    assert privacy.mask_text(f"{text} fehlt", privacy.name_parts([name])) == f"{M} {M} fehlt"
    assert privacy.to_pseudonyms(f"{text} fehlt", cls) == "S-01 fehlt"


def test_two_pupils_whose_names_differ_only_in_the_hyphen_are_not_mixed_up():
    cls = {"id": "c", "students": [{"id": "a", "name": "Annalena Zyx"}, {"id": "b", "name": "Anna-Lena Brimo"}]}
    assert privacy.to_pseudonyms("Annalena fehlt, Anna-Lena auch", cls) == f"{M} fehlt, {M} auch"


def test_a_first_name_that_is_also_an_ordinary_word_is_hidden_on_its_own():
    """ADR 0014: in doubt hidden – 'An' in 'An Thi Nguyen' is no little word of a surname."""
    assert "An " not in privacy.mask_text("An und Max lachen.", privacy._parts_of("An Thi Nguyen"))
    assert privacy.mask_text("an der Tür", privacy._parts_of("Max an der Lan")) == "an der Tür"
