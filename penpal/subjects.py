"""Subject profiles: starting template, language categories and correction marks.

Modelled on two real feedback sheets of the teacher who commissioned PenPal
(history: exam sheet; English: mediation sheet). A new subject = a new entry here.
"""

import copy
import json
from functools import lru_cache
from pathlib import Path

from .es_subjects import ROWS


def new_part(id: str, title: str = "", max: float = 0, task: str = "", expectations: str = "", unit: str = "BE", **more) -> dict:
    """A task of an assignment with the fields every task has (#188; the window's 'add task' writes the same ones)."""
    return {"id": id, "title": title, "max": max, "unit": unit, "task": task, "expectations": expectations, **more}

# German correction marks (common in German schools)
MARKS_DE = [
    {"code": "R", "en": "spelling", "de": "Rechtschreibung"},
    {"code": "Gr", "en": "grammar", "de": "Grammatik"},
    {"code": "Z", "en": "punctuation", "de": "Zeichensetzung"},
    {"code": "A", "en": "expression", "de": "Ausdruck"},
    {"code": "Sb", "en": "sentence structure", "de": "Satzbau"},
    {"code": "W", "en": "word choice", "de": "Wortwahl"},
    {"code": "Bz", "en": "reference", "de": "Bezug"},
    {"code": "Fs", "en": "subject terminology", "de": "Fachsprache"},
]

# English as a second language (common marks in German classrooms)
MARKS_EN = [
    {"code": "sp", "en": "spelling", "de": "Rechtschreibung"},
    {"code": "gr", "en": "grammar", "de": "Grammatik"},
    {"code": "voc", "en": "vocabulary", "de": "Wortschatz"},
    {"code": "wo", "en": "word order", "de": "Wortstellung"},
    {"code": "t", "en": "tense", "de": "Zeitform"},
    {"code": "prep", "en": "preposition", "de": "Präposition"},
    {"code": "art", "en": "article", "de": "Artikel"},
    {"code": "exp", "en": "expression / idiom", "de": "Ausdruck / Idiomatik"},
    {"code": "p", "en": "punctuation", "de": "Zeichensetzung"},
    {"code": "^", "en": "missing word", "de": "fehlendes Wort"},
]

_SOCIAL_LANGUAGE = [  # comment-only, as in the history sheet
    {"id": "grammar", "en": "Grammar", "de": "Grammatik"},
    {"id": "terms", "en": "Subject terminology / expression", "de": "Fachsprache / Ausdruck"},
    {"id": "form", "en": "Spelling / presentation", "de": "Rechtschreibung / äußere Form"},
]

# European Schools, Human Sciences S1–S3 (syllabus 2017-04-D-1, chapter 5): the four assessment
# objectives. Each task can be tagged with the objective(s) it assesses → per-objective profile A–FX.
ES_HS_CRITERIA = [
    {"id": "1", "code": {"en": "AO1", "de": "BK1"},
     "name": {"en": "Knowledge and understanding", "de": "Wissen und Verstehen"},
     "covers": {"en": "identify and describe relevant historical and geographical knowledge; understand historical "
                      "and geographical contexts; accurate, relevant, detailed knowledge",
                "de": "relevantes historisches und geografisches Wissen erkennen und beschreiben; Kontexte erfassen; "
                      "exaktes, relevantes, detailliertes Wissen"}},
    {"id": "2", "code": {"en": "AO2", "de": "BK2"},
     "name": {"en": "Analysis and application", "de": "Analyse und Anwendung"},
     "covers": {"en": "read and analyse historical and geographical documents; identify questions, scales and issues; "
                      "seek causes of events or phenomena; distinguish fact and opinion; apply ideas to other situations",
                "de": "historische und geografische Dokumente lesen und analysieren; Fragen, Maßstäbe, Probleme "
                      "erkennen; Ursachen erklären; Tatsachen und Ansichten unterscheiden; auf andere Situationen anwenden"}},
    {"id": "3", "code": {"en": "AO3", "de": "BK3"},
     "name": {"en": "Discussion and evaluation", "de": "Diskussion und Auswertung"},
     "covers": {"en": "identify and discuss arguments and draw conclusions; similarities and differences; links between "
                      "geography and history and between scales; discuss the reliability of sources",
                "de": "Argumente erkennen, diskutieren, Schlüsse ziehen; Gemeinsamkeiten und Unterschiede; "
                      "Verknüpfungen Geografie–Geschichte und zwischen Maßstabsebenen; Richtigkeit von Quellen diskutieren"}},
    {"id": "4", "code": {"en": "AO4", "de": "BK4"},
     "name": {"en": "Communication, organisation and attitude", "de": "Kommunikation, Organisation und Arbeitsverhalten"},
     "covers": {"en": "structured, logical, coherent writing; appropriate geographical and historical terminology; "
                      "(in class also: independence, responsibility, cooperation)",
                "de": "strukturiert, logisch, schlüssig schreiben; Fachbegriffe angemessen benutzen; "
                      "(im Unterricht außerdem: Selbstständigkeit, Verantwortung, Zusammenarbeit)"}},
]


def _crit(i, en_code, de_code, en, de, cov_en, cov_de):
    return {"id": i, "code": {"en": en_code, "de": de_code}, "name": {"en": en, "de": de}, "covers": {"en": cov_en, "de": cov_de}}


# European Schools, Integrated Science S1–S3 (syllabus 2018-12-D-6, chapter 5.1 "Attainment descriptors"): the rows
# of the official table. In written tests mostly 1 (subject competences) and 5 (communication) apply.
ES_IS_CRITERIA = [
    _crit("1", "SC", "FK", "Subject competences", "Fachkompetenz",
          "recall and use scientific knowledge and vocabulary; analyse familiar and unfamiliar problems; draw, describe and analyse graphs",
          "naturwissenschaftliches Wissen und Fachbegriffe wiedergeben und anwenden; bekannte und neue Probleme analysieren; Diagramme zeichnen, beschreiben, auswerten"),
    _crit("2", "IW", "UA", "Investigative work", "Untersuchendes Arbeiten",
          "plan and carry out investigations; follow procedures; write structured reports",
          "Untersuchungen planen und durchführen; Anleitungen folgen; strukturierte Protokolle schreiben"),
    _crit("3", "MS", "PS", "Manipulation skills and safety", "Praktische Fertigkeiten und Sicherheit",
          "practical skills with equipment; attention to safety", "praktischer Umgang mit Geräten; Achten auf Sicherheit"),
    _crit("4", "DI", "MI", "Digital and information competences", "Medien- und Informationskompetenz",
          "find and evaluate information; use digital tools for scientific purposes",
          "Informationen finden und bewerten; digitale Werkzeuge naturwissenschaftlich nutzen"),
    _crit("5", "CO", "KO", "Communication", "Kommunikation",
          "clear, structured communication with correct scientific terminology", "klare, strukturierte Darstellung mit korrekter Fachsprache"),
    _crit("6", "TW", "TA", "Teamwork", "Teamarbeit", "works constructively in a team", "arbeitet konstruktiv im Team"),
]

# European Schools, Biology S4–S5 (2019-05-D-27) and S6–S7 (2020-12-D-27): the same rows in both cycles. Official
# German names from the syllabus glossary (note: "Analysis" is called "Bewertung" there).
ES_BIO_CRITERIA = [
    _crit("1", "K/C", "FK/V", "Knowledge and comprehension", "Fachkenntnisse und Verständnis",
          "recall facts and definitions; name, identify, draw and label; describe, distinguish, explain concepts and principles",
          "Fakten und Definitionen wiedergeben; nennen, identifizieren, zeichnen und beschriften; beschreiben, unterscheiden, Konzepte und Prinzipien erklären"),
    _crit("2", "App", "Anw", "Application", "Anwendung",
          "use knowledge in new situations; relate, discuss, construct", "Wissen in neuen Situationen anwenden; verknüpfen, erörtern, entwerfen"),
    _crit("3", "An", "Bew", "Analysis", "Bewertung",
          "analyse and explain data; compare, deduce, predict, model", "Daten analysieren und erklären; vergleichen, ableiten, vorhersagen, modellieren"),
    _crit("4", "Exp", "Exp", "Experimental work", "Experimentelle Arbeit",
          "plan and carry out experiments; record and evaluate results", "Experimente planen und durchführen; Ergebnisse festhalten und auswerten"),
    _crit("5", "DI", "MI", "Digital and information competences", "Medien- und ICT-Kompetenz",
          "find and evaluate information; use digital tools for scientific purposes",
          "Informationen finden und bewerten; digitale Werkzeuge naturwissenschaftlich nutzen"),
    _crit("6", "Com", "Kom", "Communication", "Kommunikation",
          "clear, structured oral and written communication with correct terminology", "mündlich und schriftlich klar und strukturiert, mit korrekter Fachsprache"),
    _crit("7", "TW", "TA", "Teamwork", "Teamarbeit", "works constructively in a team", "arbeitet konstruktiv im Team"),
]

_SCIENCE_FOCUS = {
    "en": "Correct subject knowledge and terminology (precise definitions), labelling figures (cells, organs, schemes), "
          "explaining structure and function, reading data and diagrams, describing and evaluating experiments. Sex "
          "education: factual and age-appropriate.",
    "de": "Korrektes Fachwissen und Fachbegriffe (genaue Definitionen), Beschriften von Abbildungen (Zellen, Organe, "
          "Schemata), Struktur und Funktion erklären, Daten und Diagramme auswerten, Experimente beschreiben und "
          "auswerten. Sexualerziehung: sachlich und altersgerecht.",
}


def _science_template(criteria_ids=None):
    parts = [new_part(f"A{i}", f"Aufgabe {i}", m)
             for i, m in ((1, 30), (2, 40), (3, 30))]
    if criteria_ids:
        for part, c in zip(parts, criteria_ids):
            part["criteria"] = c
    return {
        "blocks": [{"id": "content", "kind": "parts", "weight": 100, "name": {"en": "Content", "de": "Inhalt"}, "parts": parts}],
        # spelling usually not marked in science – subject terminology is commented; the teacher can switch it on
        "language": {"mode": "comment", "influence": "comment", "max_deduction": 2, "categories": _SOCIAL_LANGUAGE,
                     "mark_errors": False},
        "sections": ["header", "curriculum", "result"] + (["criteria"] if criteria_ids else [])
                    + ["reasoning", "overall", "strengths_dev", "language", "key"],
        "address": "du",
        "focus": dict(_SCIENCE_FOCUS),
    }


@lru_cache(maxsize=None)
def _descriptors(name: str) -> dict:
    return json.loads((Path(__file__).parent / "data" / name).read_text(encoding="utf-8"))


SUBJECTS = {
    "history": {
        "name": {"en": "History", "de": "Geschichte"},
        "aliases": ["geschichte", "gesch", "ge", "g", "history", "hist"],
        "text_language": "de",
        "text_languages": ["de", "en"],  # bilingual classes, European Schools S4+ (taught in L2)
        "marks": MARKS_DE,
        "template": {
            "blocks": [
                {"id": "content", "kind": "parts", "weight": 100,
                 "name": {"en": "Content", "de": "Inhalt"},
                 "parts": [
                     new_part("A1", "Aufgabe 1", 30),
                     new_part("A2", "Aufgabe 2", 70),
                 ]},
            ],
            # not a language subject: language is not assessed – the teacher can switch it on (#95)
            "language": {"mode": "comment", "influence": "comment", "max_deduction": 2, "categories": _SOCIAL_LANGUAGE,
                         "mark_errors": False},
            "sections": ["header", "curriculum", "result", "reasoning", "overall", "strengths_dev", "language", "key"],
            "address": "du",
            "focus": {
                "en": "Source work and historical argument: correct use of the source, causes vs. events, "
                      "subject terminology, well-founded judgement.",
                "de": "Quellenarbeit und historische Argumentation: korrekter Quellenbezug, Ursachen statt "
                      "bloßer Ereignisse, Fachbegriffe, begründetes Urteil.",
            },
        },
    },
    "geography": {
        "name": {"en": "Geography", "de": "Geografie"},
        "aliases": ["geografie", "geographie", "erdkunde", "ek", "geo", "geography", "geog"],
        "text_language": "de",
        "text_languages": ["de", "en"],
        "marks": MARKS_DE,
        "template": {
            "blocks": [
                {"id": "content", "kind": "parts", "weight": 100,
                 "name": {"en": "Content", "de": "Inhalt"},
                 "parts": [
                     new_part("A1", "Aufgabe 1", 30),
                     new_part("A2", "Aufgabe 2", 70),
                 ]},
            ],
            # not a language subject: language is not assessed – the teacher can switch it on (#95)
            "language": {"mode": "comment", "influence": "comment", "max_deduction": 2, "categories": _SOCIAL_LANGUAGE,
                         "mark_errors": False},
            "sections": ["header", "curriculum", "result", "reasoning", "overall", "strengths_dev", "language", "key"],
            "address": "du",
            "focus": {
                "en": "Working with materials (maps, diagrams, tables, texts), spatial reference, explaining "
                      "relationships, subject terminology, well-founded evaluation.",
                "de": "Materialarbeit (Karten, Diagramme, Tabellen, Texte), Raumbezug, Zusammenhänge erklären, "
                      "Fachbegriffe, begründete Beurteilung.",
            },
        },
    },
    "english_l2": {
        "name": {"en": "English (second language)", "de": "Englisch (Fremdsprache)"},
        "language_subject": True,
        "aliases": ["englisch", "english", "eng", "e", "l2"],
        "text_language": "en",
        "marks": MARKS_EN,
        "template": {
            "blocks": [
                {"id": "content", "kind": "parts", "weight": 40,
                 "name": {"en": "Content", "de": "Inhalt"},
                 "parts": [
                     new_part("A1", "Assignment 1", 40),
                     new_part("A2", "Assignment 2", 60),
                 ]},
                {"id": "language", "kind": "grades", "weight": 60,
                 "name": {"en": "Language", "de": "Sprache"},
                 "parts": [
                     {"id": "vocab", "title": "Vocabulary", "hint": "range & accuracy"},
                     {"id": "grammar", "title": "Grammar", "hint": "range & accuracy"},
                     {"id": "structure", "title": "Structure", "hint": "text organisation & appropriateness"},
                 ]},
            ],
            "language": {"mode": "scored", "influence": "scored"},
            "sections": ["header", "curriculum", "content_parts", "result", "overall", "strengths_dev", "key_strip"],
            "address": "you",
            "focus": {
                "en": "Mediation and writing: task fulfilment and text type, mediated (not translated) content, "
                      "own words; language assessed for range and accuracy of vocabulary and grammar, and text structure.",
                "de": "Mediation und Schreiben: Aufgabenerfüllung und Textsorte, sinngemäß vermittelt (nicht "
                      "übersetzt), eigene Worte; Sprache nach Bandbreite und Korrektheit von Wortschatz und "
                      "Grammatik sowie Textaufbau.",
            },
        },
    },
    "human_sciences": {
        "name": {"en": "Human Sciences (European Schools)", "de": "Humanwissenschaften (Europäische Schulen)"},
        "short": {"en": "Human Sciences", "de": "Humanwissenschaften"},
        "aliases": ["humanwissenschaften", "humanwiss", "huwi", "humwi", "hw", "human sciences", "humsci", "hum sci", "human"],
        "text_language": "de",
        # taught in the language of the section → the teacher chooses per class
        "text_languages": ["de", "en"],
        "marks": MARKS_DE,
        "defaults": {"scale_id": "es-s1-3", "system": "es", "level": "s1-3", "school_type": "europaeisch"},
        "criteria": ES_HS_CRITERIA,
        "descriptors": "es_human_sciences_descriptors.json",
        "template": {
            "blocks": [
                {"id": "content", "kind": "parts", "weight": 100,
                 "name": {"en": "Content", "de": "Inhalt"},
                 "parts": [
                     new_part("A1", "Aufgabe 1", 30, criteria=["1"]),
                     new_part("A2", "Aufgabe 2", 40, criteria=["2"]),
                     new_part("A3", "Aufgabe 3", 30, criteria=["3"]),
                 ]},
            ],
            "language": {"mode": "comment", "influence": "comment", "max_deduction": 2, "categories": _SOCIAL_LANGUAGE,
                         "mark_errors": False},  # not assessed in Human Sciences – the teacher can switch it on
            "sections": ["header", "curriculum", "result", "criteria", "reasoning", "overall", "strengths_dev", "language", "key"],
            "address": "du",
            "focus": {
                "en": "Human Sciences (European Schools S1–S3): history and geography taught together. Knowledge and "
                      "understanding of historical contexts and geographical concepts; working with historical and "
                      "geographical documents (sources, maps, climate charts, images, tables); explaining causes; fact "
                      "vs. opinion; links between history and geography and between scales (local, regional, European, "
                      "global); clear structure and subject terminology. Pupils are about 11–14 years old – judge "
                      "accordingly and keep feedback encouraging and concrete.",
                "de": "Humanwissenschaften (Europäische Schulen S1–S3): Geschichte und Geografie integriert. Wissen und "
                      "Verstehen historischer Kontexte und geografischer Konzepte; Arbeit mit historischen und "
                      "geografischen Dokumenten (Quellen, Karten, Klimadiagramme, Bilder, Tabellen); Ursachen erklären; "
                      "Tatsachen und Ansichten unterscheiden; Verknüpfungen zwischen Geschichte und Geografie und "
                      "zwischen Maßstabsebenen (lokal, regional, europäisch, global); klare Struktur und Fachbegriffe. "
                      "Die Lernenden sind etwa 11–14 Jahre alt – entsprechend beurteilen, Rückmeldung ermutigend und konkret.",
            },
        },
    },
    "biology": {
        "name": {"en": "Biology", "de": "Biologie"},
        "aliases": ["biologie", "biology", "bio", "biol", "bi"],
        "text_language": "de",
        "text_languages": ["de", "en"],
        "marks": MARKS_DE,
        "template": _science_template(),
    },
    "biology_es": {
        "name": {"en": "Biology (European Schools S4–S7)", "de": "Biologie (Europäische Schulen S4–S7)"},
        "short": {"en": "Biology", "de": "Biologie"},
        "aliases": [],  # chosen explicitly – "Bio" alone means the general subject
        "text_language": "de",
        "text_languages": ["de", "en"],
        "marks": MARKS_DE,
        "defaults": {"system": "es", "level": "s4-5", "school_type": "europaeisch"},
        "criteria": ES_BIO_CRITERIA,
        "descriptors": "es_biology_descriptors.json",
        "template": _science_template([["1"], ["2"], ["3"]]),
    },
    "integrated_science": {
        "name": {"en": "Integrated Science (European Schools S1–S3)", "de": "Integrierte Naturwissenschaften (Europäische Schulen S1–S3)"},
        "short": {"en": "Integrated Science", "de": "Naturwissenschaften"},
        "aliases": ["integrated science", "int sci", "intsci", "science", "naturwissenschaften", "nawi"],
        "text_language": "de",
        "text_languages": ["de", "en"],
        "marks": MARKS_DE,
        "defaults": {"scale_id": "es-s1-3", "system": "es", "level": "s1-3", "school_type": "europaeisch"},
        "criteria": ES_IS_CRITERIA,
        "descriptors": "es_integrated_science_descriptors.json",
        "template": _science_template([["1"], ["1"], ["5"]]),
    },
}


# ---------------------------------------------------------------- every other subject of the European Schools (#108)
# One starting template per family; the official criteria and attainment descriptors follow subject by subject (#110).
_ES_FOCUS = {
    "humanities": ("{en} (European Schools): knowledge and understanding, application, analysis and evaluation of "
                   "sources and material, a reasoned judgement, clear structure and subject terminology.",
                   "{de} (Europäische Schulen): Wissen und Verstehen, Anwendung, Analyse und Beurteilung von Quellen und "
                   "Material, ein begründetes Urteil, klarer Aufbau und Fachbegriffe."),
    "religion": ("{en} (European Schools): knowledge and understanding, interpretation of texts and traditions, "
                 "reflection and a reasoned personal position, respectful language.",
                 "{de} (Europäische Schulen): Wissen und Verstehen, Deutung von Texten und Traditionen, Reflexion und "
                 "eine begründete eigene Position, respektvolle Sprache."),
    "science": ("{en} (European Schools): " + _SCIENCE_FOCUS["en"], "{de} (Europäische Schulen): " + _SCIENCE_FOCUS["de"]),
    "maths": ("{en} (European Schools): correct method and result, every step shown and justified, correct notation "
              "and units; marks for the method also where the result is wrong.",
              "{de} (Europäische Schulen): richtiger Lösungsweg und richtiges Ergebnis, jeder Schritt gezeigt und "
              "begründet, korrekte Schreibweise und Einheiten; Punkte für den Weg auch bei falschem Ergebnis."),
    "arts": ("{en} (European Schools): the task fulfilled, knowledge of techniques and terms, own ideas and their "
             "realisation, reflection on the own work.",
             "{de} (Europäische Schulen): Aufgabe erfüllt, Kenntnis von Techniken und Fachbegriffen, eigene Ideen und "
             "ihre Umsetzung, Reflexion der eigenen Arbeit."),
    "language": ("{en} (European Schools): task fulfilment and text type, content and its organisation; language "
                 "assessed for range and accuracy of vocabulary and grammar, and text structure.",
                 "{de} (Europäische Schulen): Aufgabenerfüllung und Textsorte, Inhalt und Aufbau; Sprache nach "
                 "Bandbreite und Korrektheit von Wortschatz und Grammatik sowie Textaufbau."),
}
_ES_FOCUS["language_taught"] = _ES_FOCUS["language"]


# Language 2, European Schools: the official grid for written production (Syllabus for all LII Languages,
# 2015-01-D-33-en-7, Annex 1 p. 28 and rubric pp. 29–30, wording verbatim). "It is recommended that this assessment
# grid be used for the assessment of all written production exercises" (Annex 2). Language counts through the
# points of Accuracy and Style, not as a separate grade (#44).
_L2_GRID = [
    ("content", "Content", 10,
     "Requirements of task fulfilled; coherence/development of thoughts and ideas.",
     [("10", "Requirements of task excellently and fully met; excellent evidence of coherence/development of thoughts and ideas"),
      ("9", "Requirements of task very well and almost fully met; very good evidence of coherence/development of thoughts and ideas"),
      ("8", "Requirements of task well met; good evidence of coherence/development of thoughts and ideas"),
      ("7-6", "Requirements of task satisfactorily met; satisfactory evidence of coherence/development of thoughts and ideas"),
      ("5", "Requirements of task sufficiently met; sufficient evidence of coherence/development of thoughts and ideas"),
      ("4-3", "Requirements of task insufficiently met; related insufficient evidence of coherence/development of thoughts and ideas"),
      ("2-0", "Requirements of task not met; no evidence therefore of coherence/development of thoughts and ideas")]),
    ("organisation", "Organisation", 8,
     "Structure (introduction – development – conclusion); cohesion between sentences and between paragraphs; "
     "conventions of text type respected (layout, addressee taken into account, register etc.).",
     [("8", "Answer excellently structured demonstrating very skilful cohesion between sentences & paragraphs with conventions of text type fully and excellently met"),
      ("7", "Answer very well structured demonstrating skilful cohesion between sentences and paragraphs with conventions of text type very well met"),
      ("6", "Answer well-structured demonstrating clear cohesion between sentences and paragraphs with conventions of text type well met"),
      ("5", "Answer quite well-structured demonstrating clear cohesion between sentences and paragraphs with conventions of text type reasonably well met"),
      ("4", "Answer sufficiently well-structured demonstrating some cohesion between sentences and paragraphs with conventions of text type fairly well met"),
      ("3-2", "Answer insufficiently well-structured demonstrating insufficient cohesion between sentences and paragraphs with conventions of text type insufficiently met"),
      ("1-0", "Answer shows no evidence of structure; a related lack of cohesion between sentences and paragraphs and no evidence of the respecting of text type")]),
    ("accuracy", "Accuracy", 8,
     "Vocabulary; spelling; grammar/syntax.",
     [("8", "An excellent level of accuracy of vocabulary, spelling and grammar; almost no errors"),
      ("7", "A very good level of accuracy of vocabulary, spelling and grammar; some occasional errors"),
      ("6", "A good level of accuracy of vocabulary, spelling and grammar; very few errors"),
      ("5", "A satisfactory level of accuracy of vocabulary, spelling and grammar; few errors"),
      ("4", "A sufficient level of accuracy of vocabulary, spelling and grammar; some errors"),
      ("3-2", "An insufficient level of accuracy of vocabulary, spelling and grammar; quite a number of errors"),
      ("1-0", "No evidence of any accuracy of vocabulary, spelling and grammar; many errors")]),
    ("style", "Style", 4,
     "Range of vocabulary, structures; readability.",
     [("4", "Excellent to very good use of a wide range of vocabulary and structures; most/very readable"),
      ("3", "Good to satisfactory use of quite a range of vocabulary and structures; quite readable"),
      ("2", "Sufficient use of some range of vocabulary and structures; fairly readable"),
      ("1", "Weak use of a limited range of vocabulary and structures; insufficiently readable"),
      ("0", "No evidence of any range of vocabulary and structures; largely unreadable")]),
]


# Language 4, European Schools: "Baccalaureate Written Exam L4 Rubric Written Production" (Syllabus for all LIV
# Languages, 2016-07-D-12-en-4, Annex pp. 39–40, wording verbatim; the bands '11-12' … '0-3' written high-low as for L2).
_L4_DESCR = {
    "content": [
        "Requirements of task excellently & fully met; excellent evidence of coherence/development of thoughts & ideas",
        "Requirements of task very well and fully met; very good evidence of coherence/development of thoughts & ideas",
        "Requirements of task well met; good evidence of coherence/development of thoughts & ideas",
        "Requirements of task satisfactorily met; satisfactory evidence of coherence/development of thoughts & ideas",
        "Requirements of task sufficiently met; sufficient evidence of coherence/development of thoughts & ideas",
        "Requirements of task insufficiently met; related insufficient evidence of coherence/development of thoughts & ideas",
        "Requirements of task not met; no evidence therefore of coherence/development of thoughts & ideas"],
    "organisation": [
        "Answer excellently structured demonstrating very skilful cohesion between sentences & paragraphs with conventions of text type fully & excellently met",
        "Answer very well structured demonstrating skilful cohesion between sentences & paragraphs with conventions of text type very well met",
        "Answer well structured demonstrating clear cohesion between sentences & paragraphs with conventions of text type well met",
        "Answer satisfactorily structured demonstrating clear cohesion between sentences & paragraphs with conventions of text type well met",
        "Answer sufficiently well structured demonstrating some cohesion between sentences & paragraphs with conventions of text type fairly well met",
        "Answer insufficiently well structured demonstrating insufficient cohesion between sentences & paragraphs with conventions of text type insufficiently met",
        "Answer shows no evidence of structure; a related lack of cohesion between sentences & paragraphs & no evidence of the respecting of text type"],
    "accuracy": [
        "An excellent level of accuracy of vocabulary, spelling & grammar",
        "A very good level of accuracy of vocabulary, spelling & grammar",
        "A good level of accuracy of vocabulary, spelling & grammar",
        "A satisfactory level of accuracy of vocabulary, spelling & grammar",
        "A sufficient level of accuracy of vocabulary, spelling & grammar",
        "An insufficient level of accuracy of vocabulary, spelling & grammar",
        "No evidence of any accuracy of vocabulary, spelling & grammar"],
    "expression": [
        "Excellent to very good use of a wide range of vocabulary & structures; most readable",
        "Good to satisfactory use of quite a range of vocabulary & structures; quite readable",
        "Sufficient use of some range of vocabulary & structures; fairly readable",
        "Weak use of a limited range of vocabulary & structures; insufficiently readable",
        "No evidence of any range of vocabulary & structures; largely unreadable"],
}
_LANG_ASPECTS = {
    "content": ("Content", "Requirements of task fulfilled; coherence/development of thoughts & ideas."),
    "organisation": ("Organisation", "Structure (introduction – development – conclusion); cohesion between sentences and "
                     "between paragraphs; conventions of text type respected (layout, addressee taken into account, register etc.)."),
    "accuracy": ("Accuracy", "Vocabulary; spelling; grammar/syntax."),
    "expression": ("Expression", "Range of vocabulary & structures; readability."),
}
_L4_BANDS = {"main": ["12-11", "10-9", "8", "7", "6", "5-4", "3-0"], "expression": ["4", "3", "2", "1", "0"]}
# Language 3 (Syllabus for all L3 Languages, 2022-11-D-33-en-2, Annex 2: Content 9, Organisation 9, Accuracy 9,
# Expression 3) names no level descriptors of its own ("Agreed Rubric"). The teacher's decision (2026-12-18, #136): the
# official wording of the L4 rubric at the same rank. PenPal's bands for 9 points follow the European Schools' marks
# (A 9 · B 8 · C 7 · D 6 · E 5 · F 4-3 · FX 2-0); for Expression's 3 points the two weakest L4 levels make 0.
_L3_BANDS = {"main": ["9", "8", "7", "6", "5", "4-3", "2-0"], "expression": ["3", "2", "1", "0"]}


def _lang_grid(bands: dict, maxima: dict) -> list:
    out = []
    for pid, (title, aspects) in _LANG_ASPECTS.items():
        texts = _L4_DESCR[pid]
        labels = bands["expression" if pid == "expression" else "main"]
        if len(texts) > len(labels):  # fewer points than L4 levels: the weakest levels share the lowest band
            texts = texts[:len(labels) - 1] + ["; ".join(texts[len(labels) - 1:])]
        out.append((pid, title, maxima[pid], aspects, list(zip(labels, texts))))
    return out


_L4_GRID = _lang_grid(_L4_BANDS, {"content": 12, "organisation": 12, "accuracy": 12, "expression": 4})
_L3_GRID = _lang_grid(_L3_BANDS, {"content": 9, "organisation": 9, "accuracy": 9, "expression": 3})


def _l2_grid_template(grid: list | None = None) -> dict:
    """Written production in Language 2 (3, 4): a grid block (#44) – one task for the whole text; each criterion of the
    official grid with its points and level descriptors, judged on the whole text by its levels (no checklist)."""
    parts = [new_part(pid, title, mx, aspects=aspects, levels=[[pts, text] for pts, text in levels])
             for pid, title, mx, aspects, levels in (grid or _L2_GRID)]
    return {"blocks": [{"id": "writing", "kind": "parts", "grid": True, "task": "", "weight": 100,
                        "name": {"en": "Written production", "de": "Schriftliche Produktion"}, "parts": parts}],
            "language": {"mode": "comment", "influence": "comment"},
            "sections": ["header", "curriculum", "result", "reasoning", "overall", "strengths_dev", "language", "key_strip"],
            "address": "you"}


def grid_parts(grid: dict) -> list[dict]:
    """The criteria of an official grid read from a syllabus (official_grids.find) as the parts of a grid block."""
    return [new_part(f"r{grid['page']}_{i}", c["title"], c["max"], aspects=c["aspects"], levels=[list(lv) for lv in c["levels"]])
            for i, c in enumerate(grid["criteria"], 1)]


def _es_template(family: str, en: str, de: str, sid: str = "") -> dict:
    if sid == "es_l2":
        tpl = _l2_grid_template()
    elif sid in ("es_l3", "es_l4"):  # #136: the official grids for written production
        tpl = _l2_grid_template(_L3_GRID if sid == "es_l3" else _L4_GRID)
    elif family in ("language", "language_taught"):
        tpl = copy.deepcopy(SUBJECTS["english_l2"]["template"])
    elif family == "science":
        tpl = _science_template()
    else:  # humanities, religion, maths, arts: as history (language switched off, #95)
        tpl = copy.deepcopy(SUBJECTS["history"]["template"])
    f_en, f_de = _ES_FOCUS[family]
    tpl["focus"] = {"en": f_en.format(en=en), "de": f_de.format(de=de)}
    return tpl


def _es_subject(sid, en, de, family, aliases, levels) -> dict:
    only = next(iter(levels)) if len(levels) == 1 else None
    defaults = {"system": "es", "level": next(iter(levels)), "school_type": "europaeisch"}
    if only == "s1-3":
        defaults["scale_id"] = "es-s1-3"
    language = family in ("language", "language_taught")
    return {
        "name": {"en": f"{en} (European Schools)", "de": f"{de} (Europäische Schulen)"},
        "short": {"en": en, "de": de},
        "in_group": {"en": en, "de": de},  # the name inside the European Schools group of the subject list
        "aliases": aliases,
        "text_language": "en" if language else "de",
        "text_languages": ["en", "de"] if language else ["de", "en"],
        "marks": MARKS_EN if language else MARKS_DE,
        "defaults": defaults,
        "group": "es",
        "language_subject": language,
        "template": _es_template(family, en, de, sid),
    }


for _row in ROWS:
    SUBJECTS[_row[0]] = _es_subject(*_row)
for _sid, _en, _de in (("human_sciences", "Human Sciences", "Humanwissenschaften"),
                       ("biology_es", "Biology (S4–S7)", "Biologie (S4–S7)"),
                       ("integrated_science", "Integrated Science (S1–S3)", "Integrierte Naturwissenschaften (S1–S3)")):
    SUBJECTS[_sid] |= {"group": "es", "in_group": {"en": _en, "de": _de}}

PART_WORD = {"de": "Aufgabe", "en": "Task"}


def text_language(cls: dict) -> str:
    """Language the pupils write in: chosen per class (where the subject allows it), else the subject's."""
    subj = SUBJECTS[cls["subject"]]
    lang = cls.get("text_language")
    return lang if lang in subj.get("text_languages", [subj["text_language"]]) else subj["text_language"]


def feedback_language(template: dict, cls: dict) -> str:
    """Language of feedback and AI notes: chosen per task, else the language the pupils write in."""
    return template.get("feedback_lang") or text_language(cls)


def marks_for(subject: str, text_lang: str | None = None) -> list[dict]:
    subj = SUBJECTS[subject]
    if text_lang and text_lang != subj["text_language"]:
        return MARKS_EN if text_lang == "en" else MARKS_DE
    return subj["marks"]


def criteria_for(subject: str) -> list[dict]:
    return SUBJECTS[subject].get("criteria") or []


def descriptor(subject: str, criterion: str, band: str, lang: str) -> str:
    """Official attainment descriptor for one criterion and grade band (empty if the subject has none)."""
    name = SUBJECTS[subject].get("descriptors")
    if not name:
        return ""
    d = _descriptors(name)["descriptors"]
    return (d.get(lang) or d["en"]).get(criterion, {}).get(band, "")


# European Schools subjects whose official criteria PenPal already reads and checks (#110, teacher 2026-12-10); the
# others are marked „Kriterien in Arbeit“ in the subject list and on the class page until they are done
CRITERIA_READY = {"human_sciences", "history", "geography", "es_geography_4p", "biology_es", "integrated_science",
                  "es_economics", "es_philosophy", "es_philosophy_2p", "es_political_sciences", "es_sociology",
                  "es_myth_society", "es_sustainability",
                  "es_l1", "es_l1_adv", "es_l2", "es_l2_adv", "es_l3", "es_l4", "es_l5", "es_latin",
                  "es_onl_fi", "es_onl_sv", "es_onl_ca", "es_onl_ga", "es_onl_mt",
                  "es_maths", "es_maths_6p", "es_maths_3p", "es_maths_adv", "es_ict", "es_physics", "es_chemistry", "es_sts",
                  "es_bio_lab", "es_chem_lab", "es_phys_lab", "es_electronics_lab", "es_art", "es_art_history", "es_art_lab",
                  "es_music", "es_pe", "es_sport", "es_theatre", "es_technical_drawing", "es_ethics", "es_rel_catholic",
                  "es_rel_protestant", "es_rel_orthodox", "es_rel_islamic",
                  "es_ancient_greek"}  # no table with bands: Islamic religion; Ancient Greek has grids with points for the exam
_CYCLE = {"s1-3": 1, "s4-5": 2, "s6-7": 3}


def suggested_tables(tables: list[dict], level: str) -> list[int]:
    """Which descriptor tables of a syllabus are ticked when the teacher first looks: those of the class's cycle where the
    syllabus has one per cycle (languages, #134), otherwise all but the doubtful ones. The teacher decides."""
    own = [i for i, tb in enumerate(tables) if tb.get("cycle") and tb["cycle"] == _CYCLE.get(level)]
    return own or [i for i, tb in enumerate(tables) if not tb.get("doubtful")] or list(range(len(tables)))


def criteria_ready(subject: str) -> bool:
    """False only for a European Schools subject whose criteria are not done yet."""
    return SUBJECTS.get(subject, {}).get("group") != "es" or subject in CRITERIA_READY


def descriptor_of(crit: dict, subject: str, band: str, lang: str) -> str:
    """The level descriptor of a criterion for a band: its own (read from the class's syllabus and confirmed by the
    teacher, #110) – else PenPal's bundled data for the subject."""
    own = crit.get("descriptors")
    if own:
        return own.get(band, "")
    return descriptor(subject, crit["id"], band, lang)


def class_criteria(cls: dict) -> list[dict]:
    """The criteria of the tables the teacher confirmed in the class's curricula (#110): name, what it covers, its
    level descriptors word for word and where they come from. Empty when none is confirmed."""
    out = []
    for cu in cls.get("curricula") or []:
        if cu.get("descriptors_state") != "confirmed":
            continue
        for tb in cu.get("descriptor_tables") or []:
            for cr in tb["criteria"]:
                n = len(out) + 1
                name = cr.get("name") or f"{n}"
                out.append({"id": f"k{n}", "code": {"en": f"K{n}", "de": f"K{n}"}, "name": {"en": name, "de": name},
                            "covers": {"en": cr.get("covers", ""), "de": cr.get("covers", "")},
                            "descriptors": dict(cr["descriptors"]),
                            "source": {"title": cu.get("title", ""), "page": tb.get("page")}})
    return out


def with_class_criteria(tpl: dict, cls: dict) -> dict:
    """A new assignment's template with the criteria the teacher confirmed in the class's curriculum (#110) – every
    way an assignment begins (new, quick check) alike; the tasks are tagged by her."""
    own = class_criteria(cls)
    if not own:
        return tpl
    tpl["criteria"] = own
    for b in tpl["blocks"]:
        for p in b.get("parts") or []:
            p["criteria"] = []
    secs = tpl.setdefault("sections", [])
    if "criteria" not in secs:
        secs.insert(secs.index("result") + 1 if "result" in secs else len(secs), "criteria")
    return tpl


def descriptors_text(subject: str, criteria: list[dict], lang: str) -> str:
    """The official descriptors of these criteria, all bands, as lines for the AI (empty if the subject has none)."""
    from .scales import _ES_BANDS
    out = []
    for c in criteria:
        rows = [(b[0], descriptor_of(c, subject, b[0], lang)) for b in _ES_BANDS]
        rows = [f"  {band}: {d}" for band, d in rows if d]
        if rows:
            name = c["name"].get(lang) or c["name"]["en"]
            out.append(f"{name}:\n" + "\n".join(rows))
    return "\n".join(out)


def descriptor_source(subject: str, lang: str) -> dict | None:
    name = SUBJECTS[subject].get("descriptors")
    if not name:
        return None
    d = _descriptors(name)
    return {"title": d["title"].get(lang) or d["title"]["en"], "url": d["source"].get(lang) or d["source"]["en"]}


def sync_template(tpl: dict, subject: str) -> bool:
    """After the class's subject changed (e.g. History → Human Sciences): give existing assignments the
    subject's assessment criteria and profile section. Adds only – never removes the teacher's work.
    Returns True if something was added."""
    crit = SUBJECTS.get(subject, {}).get("criteria")
    if not crit or tpl.get("criteria"):
        return False
    tpl["criteria"] = copy.deepcopy(crit)
    secs = tpl.setdefault("sections", [])
    if "criteria" not in secs:
        secs.insert(secs.index("result") + 1 if "result" in secs else len(secs), "criteria")
    return True


def template_for(subject: str, text_lang: str | None = None) -> dict:
    """A fresh, editable copy of the subject's starting template (task titles in the pupils' language)."""
    tpl = copy.deepcopy(SUBJECTS[subject]["template"])
    if SUBJECTS[subject].get("criteria"):
        tpl["criteria"] = copy.deepcopy(SUBJECTS[subject]["criteria"])
    if text_lang and text_lang != SUBJECTS[subject]["text_language"]:
        for b in tpl["blocks"]:
            if b["kind"] == "parts" and not b.get("grid"):  # a grid's criteria keep their names
                for i, part in enumerate(b["parts"], 1):
                    part["title"] = f"{PART_WORD.get(text_lang, 'Task')} {i}"
        tpl["address"] = "you" if text_lang == "en" else "du"
    return tpl


@lru_cache(maxsize=1)
def placeholder_points() -> frozenset:
    """The points empty tasks start with: those of the templates, and 10 from 'add task' in the window. Other points were
    typed by the teacher."""
    return frozenset({0, 10}) | {p["max"] for s in SUBJECTS.values() for b in s["template"]["blocks"]
                                 if b["kind"] == "parts" and not b.get("grid") for p in b["parts"]}
