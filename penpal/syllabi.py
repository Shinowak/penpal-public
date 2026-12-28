"""Official curricula that PenPal can fetch automatically.

Instead of hard-wiring file addresses (which change with every new edition),
each entry names the OFFICIAL overview page and how to recognise the right PDF
there. PenPal reads the page, picks the newest matching file and downloads it
once. Source address and date are stored with the curriculum.

Add systems/subjects by adding entries – nothing else needs to change.
"""

import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import es_subjects

ANY_LANG = "[a-z]{2}"  # last try: the only language a syllabus exists in

HE_SEK1 = "https://kultusministerium.hessen.de/Unterricht/Sekundarstufe-I-Kerncurricula"
HE_GO = "https://kultus.hessen.de/unterricht/kerncurricula-und-lehrplaene/kerncurricula/kerncurricula-fuer-die-gymnasiale-oberstufe-kcgo"
ES = "https://www.eursc.eu/en/european-schools/studies/syllabuses/{slug}/"
BB_RLP = "https://bildungsserver.berlin-brandenburg.de/rlp-online/c-faecher/{fach}"  # Rahmenlehrplan 1–10 (Berlin + Brandenburg)
BE_GO = "https://www.berlin.de/sen/bildung/unterricht/faecher-rahmenlehrplaene/rahmenlehrplaene/oberstufe/"
HH = "https://www.hamburg.de/politik-und-verwaltung/behoerden/bsfb/veroeffentlichungen/bildungsplaene/{page}"

_GENERIC_LEVELS = {
    "primar": {"en": "Primary", "de": "Primarstufe"},
    "sek1": {"en": "Lower secondary", "de": "Sekundarstufe I"},
    "sek2": {"en": "Upper secondary", "de": "Sekundarstufe II / Oberstufe"},
    "beruf": {"en": "Vocational", "de": "Berufliche Bildung"},
}

def _land(en, de):
    return {"name": {"en": en, "de": de}, "group": "de", "levels": dict(_GENERIC_LEVELS)}

# Every German state is listed (placeholders until the catalogue covers them); Hesse and the
# European Schools already have official curricula that PenPal can fetch automatically.
SYSTEMS = {
    "bw": _land("Baden-Württemberg", "Baden-Württemberg"),
    "by": _land("Bavaria", "Bayern"),
    "be": {"name": {"en": "Berlin", "de": "Berlin"}, "group": "de",
           "levels": {"primar": _GENERIC_LEVELS["primar"],
                      "sek1": {"en": "Lower secondary (framework curriculum 1–10)", "de": "Sekundarstufe I (Rahmenlehrplan 1–10)"},
                      "go": {"en": "Upper secondary (gymnasiale Oberstufe)", "de": "Gymnasiale Oberstufe"},
                      "beruf": _GENERIC_LEVELS["beruf"]}},
    "bb": {"name": {"en": "Brandenburg", "de": "Brandenburg"}, "group": "de",
           "levels": {"primar": _GENERIC_LEVELS["primar"],
                      "sek1": {"en": "Lower secondary (framework curriculum 1–10)", "de": "Sekundarstufe I (Rahmenlehrplan 1–10)"},
                      "sek2": _GENERIC_LEVELS["sek2"], "beruf": _GENERIC_LEVELS["beruf"]}},
    "hb": _land("Bremen", "Bremen"),
    "hh": {"name": {"en": "Hamburg", "de": "Hamburg"}, "group": "de",
           "levels": {"primar": _GENERIC_LEVELS["primar"],
                      "sek1-gym": {"en": "Lower secondary – Gymnasium", "de": "Sek I – Gymnasium"},
                      "sek1-sts": {"en": "Stadtteilschule (years 5–11)", "de": "Stadtteilschule (Jg. 5–11)"},
                      "go": {"en": "Upper secondary (Studienstufe)", "de": "Gymnasiale Oberstufe (Studienstufe)"},
                      "beruf": _GENERIC_LEVELS["beruf"]}},
    "he": {"name": {"en": "Hesse", "de": "Hessen"}, "group": "de",
           "levels": {"primar": _GENERIC_LEVELS["primar"],
                      "sek1-gym": {"en": "Lower secondary – Gymnasium", "de": "Sek I – Gymnasium"},
                      "sek1-rs": {"en": "Lower secondary – Realschule", "de": "Sek I – Realschule"},
                      "sek1-hs": {"en": "Lower secondary – Hauptschule", "de": "Sek I – Hauptschule"},
                      "go": {"en": "Upper secondary (KCGO)", "de": "Gymnasiale Oberstufe (KCGO)"},
                      "beruf": _GENERIC_LEVELS["beruf"]}},
    "mv": _land("Mecklenburg-Western Pomerania", "Mecklenburg-Vorpommern"),
    "ni": _land("Lower Saxony", "Niedersachsen"),
    "nw": _land("North Rhine-Westphalia", "Nordrhein-Westfalen"),
    "rp": _land("Rhineland-Palatinate", "Rheinland-Pfalz"),
    "sl": _land("Saarland", "Saarland"),
    "sn": _land("Saxony", "Sachsen"),
    "st": _land("Saxony-Anhalt", "Sachsen-Anhalt"),
    "sh": _land("Schleswig-Holstein", "Schleswig-Holstein"),
    "th": _land("Thuringia", "Thüringen"),
    "es": {"name": {"en": "European Schools", "de": "Europäische Schulen"}, "group": "intl",
           "levels": {"s1-3": {"en": "Secondary S1–S3", "de": "Sekundarstufe S1–S3"},
                      "s4-5": {"en": "Secondary S4–S5", "de": "Sekundarstufe S4–S5"},
                      "s6-7": {"en": "Secondary S6–S7", "de": "Sekundarstufe S6–S7"}}},
    "ib": {"name": {"en": "International Baccalaureate (IB)", "de": "International Baccalaureate (IB)"}, "group": "intl",
           "levels": {"myp": {"en": "Middle Years Programme", "de": "Middle Years Programme"},
                      "dp": {"en": "Diploma Programme", "de": "Diploma Programme"}}},
    "other": {"name": {"en": "Other / upload my own", "de": "Anderes / selbst hochladen"}, "group": "other",
              "levels": dict(_GENERIC_LEVELS)},
}
SYSTEM_GROUPS = {"de": {"en": "Germany", "de": "Deutschland"}, "intl": {"en": "International", "de": "International"},
                 "other": {"en": "Other", "de": "Andere"}}

SCHOOL_TYPES = {
    "general": {"name": {"en": "General education", "de": "Allgemeinbildend"}, "types": {
        "grundschule": {"en": "Primary school", "de": "Grundschule"},
        "hauptschule": {"en": "Hauptschule", "de": "Hauptschule"},
        "realschule": {"en": "Realschule", "de": "Realschule"},
        "gymnasium": {"en": "Gymnasium", "de": "Gymnasium"},
        "gesamtschule": {"en": "Comprehensive school (IGS/KGS)", "de": "Gesamtschule (IGS/KGS)"},
        "gemeinschaft": {"en": "Community / secondary school", "de": "Gemeinschafts-/Ober-/Sekundarschule"},
        "foerder": {"en": "Special needs school", "de": "Förderschule"}}},
    "vocational": {"name": {"en": "Vocational", "de": "Beruflich"}, "types": {
        "berufsschule": {"en": "Vocational school", "de": "Berufsschule"},
        "berufsfachschule": {"en": "Full-time vocational school", "de": "Berufsfachschule"},
        "fos": {"en": "Fachoberschule", "de": "Fachoberschule"},
        "bgym": {"en": "Vocational Gymnasium", "de": "Berufliches Gymnasium"}}},
    "other": {"name": {"en": "Other", "de": "Weitere"}, "types": {
        "europaeisch": {"en": "European School", "de": "Europäische Schule"},
        "international": {"en": "International school", "de": "Internationale Schule"},
        "frei": {"en": "Independent / private school", "de": "Freie / Privatschule"},
        "erwachsene": {"en": "Adult education", "de": "Erwachsenenbildung"},
        "andere": {"en": "Other", "de": "Andere"}}},
}

_SEK1_FILE = {"sek1-gym": "gymnasium", "sek1-rs": "realschule", "sek1-hs": "hauptschule"}

CATALOG = []
for lvl, school in _SEK1_FILE.items():
    CATALOG += [
        {"system": "he", "level": lvl, "subject": "history", "index": HE_SEK1,
         "match": rf"kerncurriculum_geschichte_{school}\.pdf$", "title": f"KC Geschichte Sek I ({school.capitalize()}), Hessen"},
        {"system": "he", "level": lvl, "subject": "geography", "index": HE_SEK1,
         "match": rf"kerncurriculum_erdkunde_{school}\.pdf$", "title": f"KC Erdkunde Sek I ({school.capitalize()}), Hessen"},
        {"system": "he", "level": lvl, "subject": "biology", "index": HE_SEK1,
         "match": rf"kerncurriculum_biologie_{school}\.pdf$", "title": f"KC Biologie Sek I ({school.capitalize()}), Hessen"},
        {"system": "he", "level": lvl, "subject": "english_l2", "index": HE_SEK1,
         "match": rf"moderne_fremdsprachen.*{school}\.pdf$", "title": f"KC Moderne Fremdsprachen Sek I ({school.capitalize()}), Hessen"},
    ]
CATALOG += [
    {"system": "he", "level": "go", "subject": "history", "index": HE_GO,
     "match": r"gymnasiale_oberstufe-geschichte\.pdf$", "title": "KCGO Geschichte, Hessen"},
    {"system": "he", "level": "go", "subject": "geography", "index": HE_GO,
     "match": r"(kern|kern?k)urriculum_gymnasiale_oberstufe-(geographie|erdkunde)\.pdf$", "title": "KCGO Geographie, Hessen"},
    {"system": "he", "level": "go", "subject": "biology", "index": HE_GO,
     "match": r"gymnasiale_oberstufe-biologie\.pdf$", "title": "KCGO Biologie, Hessen"},
    {"system": "he", "level": "go", "subject": "english_l2", "index": HE_GO,
     "match": r"gymnasiale_oberstufe-englisch\.pdf$", "title": "KCGO Englisch, Hessen"},
    {"system": "es", "level": "s1-3", "subject": "human_sciences", "index": ES.format(slug="secondary-1-human-sciences"),
     "match": r"2017-04-D-1-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Human Sciences S1–S3"},
    {"system": "es", "level": "s4-5", "subject": "history", "index": ES.format(slug="secondary-2-history"),
     "match": r"2016-09-D-21-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – History S4–S5"},
    {"system": "es", "level": "s6-7", "subject": "history", "index": ES.format(slug="secondary-3-history"),
     "match": r"2022-11-D-32-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – History S6–S7"},
    # European Schools: the document number picks the syllabus – pages also list attainment descriptors (Geography
    # S4–S5 …-D-20-…, newer), reference booklets (Biology S6–S7) or teachers' guides (#18, #108)
    {"system": "es", "level": "s4-5", "subject": "geography", "index": ES.format(slug="secondary-2-geography"),
     "match": r"2015-01-D-38-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Geography S4–S5"},
    {"system": "es", "level": "s6-7", "subject": "geography", "index": ES.format(slug="secondary-3-geography-2-periods"),
     "match": r"2022-01-D-45-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Geography S6–S7 (2 periods)"},
    {"system": "es", "level": "s1-3", "subject": "integrated_science", "index": ES.format(slug="secondary-1-integrated-sciences"),
     "match": r"2018-12-D-6-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Integrated Science S1–S3"},
    {"system": "es", "level": "s4-5", "subject": "biology_es", "index": ES.format(slug="secondary-2-biology"),
     "match": r"2019-05-D-27-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Biology S4–S5"},
    {"system": "es", "level": "s6-7", "subject": "biology_es", "index": ES.format(slug="secondary-3-biology"),
     "match": r"2020-12-D-27-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Biology S6–S7 (4 periods)"},
    {"system": "es", "level": "s1-3", "subject": "english_l2", "index": ES.format(slug="secondary-language-2"),
     "match": r"2015-01-D-33-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Language 2"},
    {"system": "es", "level": "s4-5", "subject": "english_l2", "index": ES.format(slug="secondary-language-2"),
     "match": r"2015-01-D-33-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Language 2"},
    {"system": "es", "level": "s6-7", "subject": "english_l2", "index": ES.format(slug="secondary-language-2"),
     "match": r"2015-01-D-33-{lang}-\d+\.pdf$", "langs": ["de", "en", "fr"], "title": "European Schools – Language 2"},
]

# Berlin and Brandenburg share the framework curriculum 1–10 (one page per subject, file name carries the date)
for _sys in ("be", "bb"):
    CATALOG += [
        {"system": _sys, "level": "sek1", "subject": "history", "index": BB_RLP.format(fach="geschichte"),
         "match": r"Teil_C_Geschichte_[\d_]+\.pdf$", "title": "Rahmenlehrplan 1–10 Geschichte, Berlin/Brandenburg"},
        {"system": _sys, "level": "sek1", "subject": "geography", "index": BB_RLP.format(fach="geografie"),
         "match": r"Teil_C_Geografie_[\d_]+\.pdf$", "title": "Rahmenlehrplan 1–10 Geografie, Berlin/Brandenburg"},
        {"system": _sys, "level": "sek1", "subject": "biology", "index": BB_RLP.format(fach="biologie"),
         "match": r"Teil_C_Biologie_[\d_]+\.pdf$", "title": "Rahmenlehrplan 1–10 Biologie, Berlin/Brandenburg"},
        {"system": _sys, "level": "sek1", "subject": "english_l2", "index": BB_RLP.format(fach="englisch"),
         "match": r"Teil_C_Mod_Fremdsprachen_[\d_]+\.pdf$", "title": "Rahmenlehrplan 1–10 Moderne Fremdsprachen, Berlin/Brandenburg"},
    ]
# Berlin upper secondary: new plans (from 2026/27, "…-neu_26-27") are listed next to the old ones → prefer the new
CATALOG += [
    {"system": "be", "level": "go", "subject": "history", "index": BE_GO, "prefer": r"-neu",
     "match": r"(rlp-go-teil-c-geschichte[^/]*|rahmenlehrplan-geschichte-go-teil-c)\.pdf$", "title": "Rahmenlehrplan GO Geschichte, Berlin"},
    {"system": "be", "level": "go", "subject": "geography", "index": BE_GO, "prefer": r"-neu",
     "match": r"(rlp-go-teil-c-geografie[^/]*|rahmenlehrplan-geografie-go-teil-c)\.pdf$", "title": "Rahmenlehrplan GO Geografie, Berlin"},
    {"system": "be", "level": "go", "subject": "biology", "index": BE_GO,
     "match": r"rlp_go_teil_c_biologie[^/]*\.pdf$", "title": "Rahmenlehrplan GO Biologie, Berlin"},
    {"system": "be", "level": "go", "subject": "english_l2", "index": BE_GO,
     "match": r"(rlp-go-teil-c-englisch[^/]*|rahmenlehrplan-englisch-go-teil-c)\.pdf$", "prefer": r"-neu", "title": "Rahmenlehrplan GO Englisch, Berlin"},
]
# Hamburg: one page per school type; the server sometimes drops connections (→ _get retries)
for _lvl, _page, _suffix, _kind in (("sek1-gym", "gym-seki-122942", "", "Gymnasium Sek I"),
                                    ("sek1-sts", "stadtteilschule-2022-122976", "", "Stadtteilschule"),
                                    ("go", "start-sek2-2022-123118", "-gyo", "Studienstufe")):
    CATALOG += [
        {"system": "hh", "level": _lvl, "subject": subj, "index": HH.format(page=_page),
         "match": rf"/{pat}[^/]*-data\.pdf$", "title": f"Bildungsplan {_kind} {name}, Hamburg"}
        for subj, pat, name in (("history", "geschichte", "Geschichte"), ("geography", "geographie", "Geographie"),
                                ("biology", "biologie", "Biologie"), ("english_l2", r"(fsp-)?englisch", "Englisch"))
    ]


# every other subject of the European Schools (#108): one row each in es_subjects
CATALOG += es_subjects.catalog()

# European Schools: where the level descriptors stand in a document of their own next to the syllabus (#109), it is
# fetched with it – PenPal reads its tables like the syllabus's. {lang} as in 'match'.
DESCRIPTOR_DOCS = {
    ("geography", "s4-5"): r"2016-12-D-20-{lang}-\d+\.pdf$",
    ("es_geography_4p", "s6-7"): r"2020-01-D-66-{lang}-\d+_AD_4P\.pdf$",
    ("es_ict", "s1-3"): r"2017-01-D-73-{lang}-\d+\.pdf$",
    ("es_ict", "s4-5"): r"2017-01-D-76-{lang}-\d+\.pdf$",
    ("es_l3", "s1-3"): r"2017-01-D-38-{lang}-\d+\.pdf$",
    ("es_l3", "s4-5"): r"2017-01-D-38-{lang}-\d+\.pdf$",
    ("es_l3", "s6-7"): r"2017-01-D-38-{lang}-\d+\.pdf$",
}
for _e in CATALOG:
    if _e["system"] == "es" and (_e["subject"], _e["level"]) in DESCRIPTOR_DOCS:
        _e["descriptors"] = DESCRIPTOR_DOCS[(_e["subject"], _e["level"])]


def descriptor_entry(entry: dict) -> dict | None:
    """The download entry of the separate level-descriptor document of a syllabus (#109), if there is one."""
    if not entry.get("descriptors"):
        return None
    return {k: v for k, v in entry.items() if k not in ("by_lang", "prefer", "descriptors")} | {
        "match": entry["descriptors"], "title": entry["title"] + " – attainment descriptors"}


def find(system: str, level: str, subject: str) -> dict | None:
    return next((e for e in CATALOG if e["system"] == system and e["level"] == level and e["subject"] == subject), None)


def _get(url: str, timeout: int = 40, tries: int = 5) -> bytes:
    """Some official servers drop connections now and then – try again a few times before giving up."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PenPal curriculum download)"})
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except (OSError, urllib.error.URLError):
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))
    raise OSError("unreachable")


def _edition(url: str) -> tuple:
    """Sort key 'newest first': European Schools '2022-11-D-32-en-2', Hesse '/files/2025-10/'."""
    nums = re.findall(r"(20\d\d)[-/_](\d\d)", url)  # Berlin/Brandenburg write dates with underscores
    rev = re.search(r"-[a-z]{2}-(\d+)\.pdf$", url)  # revision of any language version (…-de-2.pdf)
    return (max(nums) if nums else ("0000", "00"), int(rev.group(1)) if rev else 0)


def resolve(entry: dict, lang: str = "en") -> tuple[str, str]:
    """Read the official overview page and return (address of the newest matching PDF, its language).
    Entries with several language versions prefer the pupils' language, then English."""
    entry = entry | (entry.get("by_lang") or {}).get(lang, {})  # Language 1: the page of the language taught
    index = entry["index"]
    html = _get(index).decode("utf-8", "ignore")
    # links may carry a query (…pdf?ts=123) or start with // (other host of the same authority)
    links = {urllib.parse.urljoin(index, u) for u in re.findall(r'href="([^"?]+\.pdf)(?:\?[^"]*)?"', html, re.I)}
    # the pupils' language, then English, then the only language there is (Ancient Greek: Greek, Music: English)
    tries = [lang, "en", ANY_LANG] if "{lang}" in entry["match"] else [""]
    for l in dict.fromkeys(tries):
        pattern = entry["match"].replace("{lang}", l)
        hits = [u for u in links if re.search(pattern, u, re.I)]
        if hits:
            prefer = entry.get("prefer")
            key = lambda u: (bool(prefer and re.search(prefer, u, re.I)), _edition(u))  # noqa: E731
            best = sorted(hits, key=key, reverse=True)[0]
            if l == ANY_LANG:
                l = re.search(entry["match"].replace("{lang}", "([a-z]{2})"), best, re.I).group(1)
            return best, l or lang
    raise LookupError(f"no matching PDF on {index}")


def download(entry: dict, progress=None, lang: str = "en") -> dict:
    url, got_lang = resolve(entry, lang)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PenPal curriculum download)"})
    tmp = Path(tempfile.mkdtemp(prefix="penpal-curr-")) / Path(urllib.parse.urlparse(url).path).name
    for attempt in range(3):  # a dropped connection starts the file again
        try:
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                total, done = int(r.headers.get("Content-Length") or 0), 0
                while chunk := r.read(1 << 16):
                    f.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
            if done < total:  # a connection that ends early is no error for urllib
                raise OSError(f"the download broke off after {done} of {total} bytes")
            break
        except (OSError, urllib.error.URLError):
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    return {"path": str(tmp), "url": url, "lang": got_lang, "retrieved": time.strftime("%Y-%m-%d")}
