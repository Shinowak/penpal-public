"""Every secondary subject of the European Schools (#107, #108): one row per subject – names, family, and for each
of its years the official syllabus page with the syllabus's document number. From the rows come the subjects
(subjects.SUBJECTS) and the curriculum downloads (syllabi.CATALOG).

The document number (e.g. '2019-01-D-46') picks the syllabus itself: several pages also list attainment
descriptors, reference booklets or exam arrangements, and a newer companion file must never be taken for the
syllabus (#18, Geography S4–S5). A new edition gets a new number – tools/check_syllabi.py then reports the entry.
Read from the eursc.eu syllabus pages on 2026-12-08.

Subjects PenPal knew before (history, geography, Human Sciences, Biology, Integrated Science, English L2) stay in
subjects.py with their criteria; here are the others. Careers guidance is left out – it gives no marks.
"""

from typing import NamedTuple

ES_PAGE = "https://www.eursc.eu/en/european-schools/studies/syllabuses/{}/"
# Language 1: one syllabus per language taught – {language of the class: (page, document number)}
L1 = {"de": ("secondary-language-1-german", "2016-09-D-45"), "en": ("secondary-language-1-english", "2016-11-D-2"),
      "fr": ("secondary-language-1-french", "2017-09-D-9")}
L1_ADV = {lang: ("secondary-3-advanced-language-1", doc)
          for lang, doc in (("de", "2020-05-D-18"), ("en", "2016-11-D-3"), ("fr", "2018-04-D-12"))}


class Row(NamedTuple):
    id: str
    en: str
    de: str
    family: str  # humanities | science | maths | language | language_taught (syllabus of the language taught) | arts | religion
    aliases: list
    levels: dict  # {level: (page, document number)} or, for Language 1, {level: {language: (page, document number)}}


ROWS = [Row(*r) for r in [
    # ---- languages
    ("es_l1", "Language 1", "Sprache 1 (Muttersprache)", "language_taught", ["l1", "language 1", "sprache 1"],
     {"s1-3": L1, "s4-5": L1, "s6-7": L1}),
    ("es_l1_adv", "Language 1 advanced", "Sprache 1 – Vertiefung", "language_taught", ["l1 adv", "advanced l1"],
     {"s6-7": L1_ADV}),
    ("es_l2", "Language 2 (French, German …)", "Sprache 2 (Französisch, Deutsch …)", "language", ["language 2", "sprache 2"],
     {lv: ("secondary-language-2", "2015-01-D-33") for lv in ("s1-3", "s4-5", "s6-7")}),
    ("es_l2_adv", "Language 2 advanced", "Sprache 2 – Vertiefung", "language", ["l2 adv", "advanced l2"],
     {"s6-7": ("secondary-3-advanced-language-2", "2016-12-D-22")}),
    ("es_l3", "Language 3", "Sprache 3", "language", ["l3", "language 3", "sprache 3"],
     {lv: ("secondary-language-3", "2022-11-D-33") for lv in ("s1-3", "s4-5", "s6-7")}),
    ("es_l4", "Language 4", "Sprache 4", "language", ["l4", "language 4", "sprache 4"],
     {lv: ("secondary-language-4", "2016-07-D-12") for lv in ("s4-5", "s6-7")}),
    ("es_l5", "Language 5 (complementary course)", "Sprache 5 (Ergänzungskurs)", "language", ["l5", "language 5"],
     {"s6-7": ("secondary-language-5", "2017-09-D-25")}),
    ("es_latin", "Latin", "Latein", "language", ["latin", "latein", "lat"],
     {lv: ("secondary-latin", "2014-01-D-35") for lv in ("s1-3", "s4-5", "s6-7")}),
    ("es_ancient_greek", "Ancient Greek", "Altgriechisch", "language", ["ancient greek", "altgriechisch", "griechisch"],
     {"s1-3": ("secondary-1-ancient-greek", "2019-08-D-8"), "s4-5": ("secondary-2-ancient-greek", "2018-09-D-55"),
      "s6-7": ("secondary-2-ancient-greek", "2018-09-D-55")}),
    # Other National Languages: one syllabus per language (Irish and Maltese also in English)
    *[(f"es_onl_{code}", f"ONL {en}", f"Weitere Landessprache {de} (ONL)", "language", [f"onl {code}"],
       {lv: ("secondary-other-national-languages", doc) for lv in ("s1-3", "s4-5", "s6-7")})
      for code, en, de, doc in (("fi", "Finnish", "Finnisch", "2022-01-D-17"), ("sv", "Swedish", "Schwedisch", "2022-01-D-18"),
                                ("ca", "Catalan", "Katalanisch", "2026-05-D-10"), ("ga", "Irish", "Irisch", "2020-12-D-3"),
                                ("mt", "Maltese", "Maltesisch", "2022-01-D-47"))],
    # ---- mathematics and ICT
    ("es_maths", "Mathematics", "Mathematik", "maths", ["mathematics", "mathematik", "mathe", "maths", "math", "ma"],
     {"s1-3": ("secondary-1-mathematics", "2019-01-D-47"), "s4-5": ("secondary-2-mathematics", "2019-01-D-48"),
      "s6-7": ("secondary-3-mathematics", "2021-01-D-53")}),
    ("es_maths_6p", "Mathematics 6 periods (S4–S5)", "Mathematik 6-stündig (S4–S5)", "maths", ["maths 6", "mathe 6"],
     {"s4-5": ("secondary-2-mathematics", "2019-01-D-49")}),
    ("es_maths_3p", "Mathematics elementary 3 periods (S6–S7)", "Mathematik Grundkurs 3-stündig (S6–S7)", "maths",
     ["maths 3", "mathe 3"], {"s6-7": ("secondary-3-mathematics", "2021-01-D-52")}),
    ("es_maths_adv", "Mathematics advanced (S6–S7)", "Mathematik – Vertiefung (S6–S7)", "maths", ["maths adv", "advanced maths"],
     {"s6-7": ("secondary-3-advanced-mathematics", "2021-01-D-54")}),
    ("es_ict", "ICT", "Informatik (ICT)", "maths", ["ict", "informatik", "computing"],
     {"s1-3": ("secondary-1-ict", "2014-01-D-49"), "s4-5": ("secondary-2-ict", "2014-01-D-49"),
      "s6-7": ("secondary-3-ict", "2019-05-D-24")}),
    # ---- sciences
    ("es_physics", "Physics", "Physik", "science", ["physics", "physik", "phy", "ph"],
     {"s4-5": ("secondary-2-physics", "2019-01-D-50"), "s6-7": ("secondary-3-physics", "2021-01-D-56")}),
    ("es_chemistry", "Chemistry", "Chemie", "science", ["chemistry", "chemie", "chem", "ch"],
     {"s4-5": ("secondary-2-chemistry", "2019-01-D-46"), "s6-7": ("secondary-3-chemistry", "2021-01-D-51")}),
    ("es_sts", "Science, Technology and Society", "Wissenschaft, Technik und Gesellschaft (STS)", "science", ["sts"],
     {"s6-7": ("secondary-3-science-technology-and-society", "2024-01-D-46")}),
    ("es_bio_lab", "Biology laboratory", "Biologie-Labor", "science", ["bio lab", "biology lab"],
     {"s6-7": ("secondary-biology-laboratory", "2017-01-D-65")}),
    ("es_chem_lab", "Chemistry laboratory", "Chemie-Labor", "science", ["chem lab", "chemistry lab"],
     {"s6-7": ("secondary-chemistry-laboratory", "2017-05-D-34")}),
    ("es_phys_lab", "Physics laboratory", "Physik-Labor", "science", ["phys lab", "physics lab"],
     {"s6-7": ("secondary-physics-laboratory", "2017-01-D-72")}),
    ("es_electronics_lab", "Electronics laboratory", "Elektronik-Labor", "science", ["electronics", "elektronik"],
     {"s6-7": ("secondary-electronics-laboratory", "2018-02-D-35")}),
    # ---- humanities and social sciences
    ("es_geography_4p", "Geography 4 periods (S6–S7)", "Geografie 4-stündig (S6–S7)", "humanities", ["geo 4", "geography 4"],
     {"s6-7": ("secondary-3-geography-4-periods", "2013-01-D-36")}),
    ("es_economics", "Economics", "Wirtschaft", "humanities", ["economics", "wirtschaft", "econ", "eco"],
     {"s4-5": ("secondary-2-economics", "2021-07-D-12"), "s6-7": ("secondary-3-economics", "2025-01-D-53")}),
    ("es_philosophy", "Philosophy 4 periods", "Philosophie 4-stündig", "humanities", ["philosophy", "philosophie", "philo"],
     {"s6-7": ("secondary-3-philosophy-4-periods", "2017-07-D-10")}),
    ("es_philosophy_2p", "Philosophy 2 periods", "Philosophie 2-stündig", "humanities", ["philosophy 2", "philosophie 2"],
     {"s6-7": ("secondary-3-philosophy-2-periods", "2019-01-D-51")}),
    ("es_political_sciences", "Political Sciences", "Politikwissenschaft", "humanities", ["political sciences", "politik"],
     {"s6-7": ("secondary-political-sciences", "2018-12-D-32")}),
    ("es_sociology", "Sociology", "Soziologie", "humanities", ["sociology", "soziologie"],
     {"s6-7": ("secondary-sociology", "2018-12-D-31")}),
    ("es_myth_society", "Myth and Society in the Classical World", "Mythos und Gesellschaft in der Antike", "humanities",
     ["myth"], {"s6-7": ("secondary-myth-and-society-in-classical-world", "2019-05-D-17")}),
    ("es_sustainability", "Sustainability and Active Citizenship", "Nachhaltigkeit und aktive Bürgerschaft", "humanities",
     ["sustainability", "nachhaltigkeit"], {"s6-7": ("secondary-sustainability-and-active-citizenship", "2023-01-D-28")}),
    # ---- arts and physical education
    ("es_art", "Art", "Kunst", "arts", ["art", "kunst"],
     {lv: ("secondary-art", "2016-08-D-1") for lv in ("s1-3", "s4-5", "s6-7")}),
    ("es_art_history", "Art History", "Kunstgeschichte", "arts", ["art history", "kunstgeschichte"],
     {"s6-7": ("secondary-art-history", "2017-09-D-20")}),
    ("es_art_lab", "Art laboratory", "Kunst-Labor", "arts", ["art lab"], {"s6-7": ("secondary-art-laboratory", "2017-09-D-21")}),
    ("es_music", "Music", "Musik", "arts", ["music", "musik", "mu"],
     {"s1-3": ("secondary-1-music", "2017-01-D-60"), "s4-5": ("secondary-1-music", "2017-01-D-60"),
      "s6-7": ("secondary-3-music", "2021-01-D-55")}),
    ("es_pe", "Physical Education", "Sport (Pflichtfach)", "arts", ["pe", "physical education", "sport"],
     {lv: ("secondary-physical-education", "2018-05-D-24") for lv in ("s1-3", "s4-5", "s6-7")}),
    ("es_sport", "Sport (complementary course)", "Sport (Ergänzungskurs)", "arts", ["sport complementary"],
     {"s6-7": ("secondary-sport", "2017-12-D-38")}),
    ("es_theatre", "Performing Arts and Media (Theatre Studies and Drama)", "Darstellendes Spiel und Medien", "arts",
     ["theatre", "drama", "theater"], {"s6-7": ("secondary-theatre-studies-and-drama", "2019-05-D-14")}),
    ("es_technical_drawing", "Technical Drawing", "Technisches Zeichnen", "arts", ["technical drawing", "technisches zeichnen"],
     {"s6-7": ("secondary-technical-drawing", "2017-09-D-22")}),
    # ---- religion and ethics (one syllabus per denomination)
    ("es_ethics", "Non-denominational Ethics", "Ethik", "religion", ["ethics", "ethik"],
     {lv: (f"secondary-{n}-religion-or-ethics", "2022-01-D-44") for lv, n in (("s1-3", 1), ("s4-5", 2), ("s6-7", 3))}),
    ("es_rel_catholic", "Catholic Religion", "Katholische Religion", "religion", ["catholic", "katholisch", "rk"],
     {"s1-3": ("secondary-1-religion-or-ethics", "2021-01-D-11"), "s4-5": ("secondary-2-religion-or-ethics", "2021-01-D-12"),
      "s6-7": ("secondary-3-religion-or-ethics", "2021-01-D-13")}),
    ("es_rel_protestant", "Protestant Religion", "Evangelische Religion", "religion", ["protestant", "evangelisch", "ev"],
     {"s1-3": ("secondary-1-religion-or-ethics", "2022-07-D-30"), "s4-5": ("secondary-2-religion-or-ethics", "2022-07-D-31"),
      "s6-7": ("secondary-3-religion-or-ethics", "2022-07-D-32")}),
    ("es_rel_orthodox", "Orthodox Religion", "Orthodoxe Religion", "religion", ["orthodox", "orthodoxe"],
     {lv: (f"secondary-{n}-religion-or-ethics", "2021-01-D-57") for lv, n in (("s1-3", 1), ("s4-5", 2), ("s6-7", 3))}),
    ("es_rel_islamic", "Islamic Religion", "Islamische Religion", "religion", ["islamic", "islamisch"],
     {lv: (f"secondary-{n}-religion-or-ethics", "2012-01-D-38") for lv, n in (("s1-3", 1), ("s4-5", 2), ("s6-7", 3))}),
]]

_LEVEL_NAME = {"s1-3": "S1–S3", "s4-5": "S4–S5", "s6-7": "S6–S7"}


def catalog() -> list[dict]:
    """The download entries: one per subject and year. 'langs' are the pupils' languages PenPal asks for; a syllabus
    that exists in one language only (Music: English, Ancient Greek: Greek) is taken in that language."""
    out = []
    for row in ROWS:
        for lvl, where in row.levels.items():
            entry = {"system": "es", "level": lvl, "subject": row.id, "langs": ["de", "en", "fr"],
                     "title": f"European Schools – {row.en} {_LEVEL_NAME[lvl]}"}
            if isinstance(where, dict):  # Language 1: the syllabus of the language taught
                entry |= {"index": ES_PAGE.format(where["en"][0]), "match": rf"{where['en'][1]}-{{lang}}-\d+\.pdf$",
                          "by_lang": {lang: {"index": ES_PAGE.format(page), "match": rf"{doc}-{{lang}}-\d+\.pdf$"}
                                      for lang, (page, doc) in where.items()}}
            else:
                page, doc = where
                entry |= {"index": ES_PAGE.format(page), "match": rf"{doc}-{{lang}}-\d+\.pdf$"}
            out.append(entry)
    return out
