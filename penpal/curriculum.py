"""Curriculum entries put in order: what kind each entry is (topic, content of a topic, skill, assessment
criterion, EU key competence, other), which topic it belongs to, its strand (History / Geography in Human Sciences)
and the teaching time ('8 Wochen'). First fixed rules (no AI), then one AI pass per year group for what only meaning
can decide (which keyword belongs to which topic). Titles are cleaned; quote and page stay as the evidence."""
from __future__ import annotations

import hashlib
import re

from . import documents, library, ollama

KINDS = ("topic", "content", "skill", "assessment", "key", "other")
VERSION = 4  # raise when the rules change: curricula are put in order again (2: table keywords, 3: year groups, areas, 4: column heads)

# the strands a subject's curriculum is split into (European Schools Human Sciences: history and geography)
STRANDS = {"human_sciences": {"de": ["Geschichte", "Geografie"], "en": ["History", "Geography"],
                              "fr": ["Histoire", "Géographie"]}}

_WEEKS = re.compile(r"\s*:?\s*\(\s*(\d+(?:\s*[/–-]\s*\d+)?)\s*(Wochen?|weeks?|semaines?|Std\.?|Stunden|hours?|lessons?)\s*\)\s*:?\s*$", re.I)
_ASSESS = re.compile(r"^(Bewertungs(ziel|kriteri)|Beurteilungskriteri|Assessment (objective|criteri)|Critères? d'évaluation|"
                     r"Objectifs? d'évaluation|Lernziele?\b|Learning objectives?\b)", re.I)
_SECTION = re.compile(r"^S\s?(\d)\s*:?\s*(geografisch\w*|geographisch\w*|historisch\w*|geographical|historical|"
                      r"géographique|historique)\s*(Thema|topic|thème)?\s*:?\s*(.*)$", re.I)
_GRADE = re.compile(r"^(A|B|C|D|E|F|FX)$")
# '7–9 1.2 Stoff- und Energieumwandlung' (Hamburg): years and number in front of the topic
_NUMBERED = re.compile(r"^(?:\d{1,2}(?:\s*[–-]\s*\d{1,2})?\s+)?(\d{1,2}\.\d{1,2})\s+([A-ZÄÖÜ].*)$")
# a heading above several topics ('Themenbereich 1: Lebewesen bestehen aus Zellen') – not a topic itself
_AREA = re.compile(r"^(Themenbereich|Themenfeld|Inhaltsfeld|Lernbereich|Sachgebiet|Area|Domain|Unit group)\s*\d*\s*:", re.I)
_KEY = [r"Muttersprache|mother tongue|langue maternelle", r"Fremdsprachen|foreign languages|langues étrangères",
        r"Mathematische Kompetenz|mathematical competence|compétence mathématique",
        r"elektronischen Medien|digitale? Kompetenz|digital competence|compétence numérique",
        r"Lernen lernen|learning to learn|apprendre à apprendre", r"Sozial- und Bürger|social and civic|sociales et civiques",
        r"Unternehmer|entrepreneurship|esprit d'entreprise", r"Kulturbewusstsein|cultural awareness|sensibilité culturelle"]
_ORG = re.compile(r"^(Bewertungsmöglichkeit|Möglichkeit|mögliche Zugänge|Jede Gruppe|Fokus liegt|Projektziel|Den Lernenden|"
                  r"Wahl der Präsentation|Struktur des Projekt|Zusammenfassung der|Assessment opportunit|Possible approach|"
                  r"Each group)", re.I)


_SHORT_WORDS = {"in", "an", "am", "im", "um", "zu", "ob", "ab", "so", "ja", "es", "er", "du", "wo", "of", "to", "at",
                "on", "by", "is", "it", "as", "or", "an", "la", "le", "de", "et", "ou", "en", "un", "y", "à", "a", "i"}


def uid(it: dict) -> str:
    return hashlib.sha1(f"{it.get('page')}|{it.get('quote', '')}|{it.get('title', '')}".encode()).hexdigest()[:10]


def _norm(s: str) -> str:
    return documents.normalise(re.sub(r"^(die|der|das|the|le|la|les)\s+", "", s.strip(), flags=re.I))


def clean_title(title: str) -> tuple[str, str]:
    """('Planet Erde (4 Wochen)') → ('Planet Erde', '4 Wochen'); also joins words split at a line end
    ('Klimadiagramm e' → 'Klimadiagramme') and trims stray colons."""
    t = " ".join(title.split())
    t = re.sub(r"^[•●▪◦·*–-]\s+", "", t)  # bullet points
    weeks = ""
    m = _WEEKS.search(t)
    if m:
        weeks = f"{m.group(1).replace(' ', '')} {m.group(2)}"
        t = t[:m.start()]
    m2 = re.search(r"(\w{3,}) ([a-zäöüß]{1,2})$", t)  # 'Klimadiagramm e', 'Lebenswelte n' – not 'Migration in'
    if m2 and m2.group(2) not in _SHORT_WORDS:
        t = t[:m2.start()] + m2.group(1) + m2.group(2)
    return t.strip(" :–-"), weeks


def rules(items: list[dict], subject: str, lang: str) -> list[dict]:
    """Fixed rules – fast, no AI. Returns new items (kind may still be None = for the AI to decide)."""
    strands = STRANDS.get(subject, {}).get(lang) or STRANDS.get(subject, {}).get("en") or []
    out = []
    for it in items:
        it = dict(it)
        it["uid"] = it.get("uid") or uid(it)
        title, weeks = clean_title(it.get("title", ""))
        it["title"], it["weeks"] = title or it.get("title", ""), weeks or it.get("weeks", "")
        num = _NUMBERED.match(it["title"])
        if num and not it.get("code"):
            it["code"], it["title"] = num.group(1), num.group(2).strip()
        kind = it.get("kind_by_teacher") and it.get("kind")
        if not kind:
            if _GRADE.match((it.get("code") or "").strip().upper()) and len(it["title"]) > 25:
                kind = "other"  # grade descriptors ('Gute Leistung …') – they live in PenPal's grading scales
            elif _ASSESS.match(it["title"]) or _ASSESS.match(it.get("quote", "")):
                kind = "assessment"
            elif it.get("page", 99) <= 4 and any(re.search(k, it["title"], re.I) for k in _KEY):
                kind = "key"
            elif _AREA.match(it["title"]) or _COL_HEAD.match(it["title"]):
                kind = "other"
            elif _ORG.match(it["title"]):
                kind = "other"  # organisational notes and long sentences, not something a test refers to
            elif weeks:
                kind = "topic"  # a teaching unit with its time
        it["kind"] = kind
        m = _SECTION.match(it.get("quote", "")) or _SECTION.match(it["title"])
        if m and strands and not it.get("strand"):
            hist = m.group(2).lower().startswith(("hist", "histor"))
            it["strand"] = strands[0] if hist else strands[1]
            it["section"] = True  # the detailed chapter about a topic of the table
            rest = clean_title(m.group(4) or it["title"])[0]
            if rest:
                it["title"] = rest
            it["kind"] = it["kind"] or "topic"
        out.append(it)
    return merge_twins(out, [x for x in out if x.get("section")])


def _stems(title: str) -> set[str]:
    return {w[:5] for w in re.findall(r"\w+", documents.normalise(title)) if len(w) >= 4}


def _same_topic(a: str, b: str) -> bool:
    """'Global Klimawandel und Umweltprobleme' ~ 'Globaler Klimawandel und Umweltprobleme',
    'der Fall des römischen Imperiums' ~ 'Der Fall des weströmischen Imperiums' (by word stems)."""
    x, y = _stems(a), _stems(b)
    small = min(len(x), len(y))
    return small >= 2 and len(x & y) / small >= 0.66


def merge_twins(items: list[dict], candidates: list[dict]) -> list[dict]:
    """A detailed chapter about a topic ('S3 historisches Thema: Politik', p. 30) and the topic in the overview table
    ('Politik (6/7 Wochen)', p. 9) are ONE topic: the chapter is kept as further evidence of the table topic."""
    for sec in candidates:
        twin = next((x for x in items if x is not sec and not x.get("merged") and x.get("weeks") and x.get("kind") == "topic"
                     and (x.get("year") or "") == (sec.get("year") or "")
                     and (_norm(x["title"]) == _norm(sec["title"]) or _same_topic(x["title"], sec["title"]))), None)
        if twin:
            twin["strand"] = twin.get("strand") or sec.get("strand", "")
            twin.setdefault("also", []).append({"page": sec["page"], "quote": sec["quote"]})
            sec["merged"] = twin["uid"]
            for x in items:  # entries the AI put under the chapter move to the table topic
                if x.get("parent") == sec["uid"]:
                    x["parent"] = twin["uid"]
    return [x for x in items if not x.get("merged")]


# ------------------------------------------------------------------ keywords from table pages
# Overview tables (topic | contents | skills) arrive column by column, one cell spread over several short lines. Asked
# for an overview, the model skips most single keywords ('Polis', 'Demokratie', 'Tektonik'). A second look at each
# table page lists the cells one by one; every cell must be on that page (checked letter by letter).

def table_pages(pages: list[dict]) -> list[int]:
    """Pages that are (mostly) a table: many lines, and the typical line is short (cells, not running text).
    Human Sciences S1–S3: 89–98 % short lines; Hamburg Biology: about half, typical line 16 characters."""
    import statistics
    out = []
    for p in pages:
        lines = [x.strip() for x in (p.get("text") or "").split("\n") if x.strip()]
        if len(lines) < 15:
            continue
        short = sum(len(x) < 20 for x in lines) / len(lines)
        if short >= 0.5 or statistics.median(len(x) for x in lines) <= 20:
            out.append(p["page"])
    return out


def _compact(s: str) -> str:
    return re.sub(r"[\s\-]", "", documents.normalise(s))


CELLS_SCHEMA = {"type": "object", "properties": {"cells": {"type": "array", "items": {"type": "string"}}},
                "required": ["cells"]}


def read_cells(model: str, page: dict, cancel=None, **kw) -> list[str]:
    prompt = ("This is one page of a curriculum that is a TABLE (e.g. skills | topic | contents | links). The text was "
              "read column by column, so each cell is spread over several short lines and words are broken at line "
              "ends ('Klassengesellsch' + 'aft', 'Satelliten-' + 'bilder'). Put the cells back together and list EVERY "
              "cell as its own entry, word for word in the document's language – also single keywords (e.g. 'Polis', "
              "'Tektonik', 'Steinzeit'). Join only the broken lines and words; do not add, explain or translate "
              "anything. Leave out column headings (e.g. 'Kompetenzen', 'Verknüpfungen', 'Geografie (20 Wochen)'), "
              "page headers and footnotes.\n\n" + page["text"])
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], CELLS_SCHEMA, salvage=True,
                           options={"num_predict": 3000}, cancel=cancel, **kw)
    here = _compact(page["text"])
    out = []
    for c in res.get("cells") or []:
        c = " ".join(str(c).split()).strip(" ,;")
        if 3 <= len(c) <= 120 and _compact(c) and _compact(c) in here:  # only what really is on the page
            out.append(c)
    return out


def add_table_keywords(model: str, items: list[dict], pages: list[dict], cancel=None, progress=None, **kw) -> list[dict]:
    """Adds the keywords of the table pages that the first reading skipped (each with its page and year)."""
    tp = table_pages(pages)
    if not tp:
        return items
    marks = documents.year_marks(pages)
    have = {p: [_compact(x.get("quote", "")) + "|" + _compact(x.get("title", "")) for x in items if x.get("page") == p] for p in tp}
    items = list(items)
    found: list[tuple[str, str]] = []  # (year, compact text) of every cell taken – the same keyword on two pages once
    for k, n in enumerate(tp):
        if cancel and cancel():
            break
        if progress:
            progress(k, len(tp), n)
        page = next(p for p in pages if p["page"] == n)
        try:
            cells = read_cells(model, page, cancel=cancel, **kw)
        except ollama.Cancelled:
            raise
        except ollama.OllamaError:
            continue
        for c in cells:
            cc = _compact(c)
            # already there (also as part of a longer entry, or a longer cell around a shorter entry)
            if any(cc in h or any(part and part in cc and len(part) >= len(cc) * .8 for part in h.split("|")) for h in have[n]):
                continue
            title, weeks = clean_title(c)
            if not title or _COL_HEAD.match(title):
                continue
            year = documents.year_of(pages, marks, c, n)
            ct = _compact(title)
            # the same keyword elsewhere in this year group, or a piece cut off at a page end ('Wandel der' next to
            # 'Wandel der politischen und sozialen Struktur') – taken once, the longer form wins
            if any(y == year and (f == ct or (f.startswith(ct) and len(ct) < len(f))) for y, f in found) or \
                    any(_compact(x.get("title", "")) == ct and (x.get("year") or "") == year for x in items):
                continue
            longer = [x for x in items if x.get("cell") and (x.get("year") or "") == year and ct.startswith(_compact(x["title"]))]
            for x in longer:
                items.remove(x)
            found.append((year, ct))
            it = {"code": "", "title": title, "quote": c, "page": n, "cell": True, "year": year}
            if weeks:
                it["weeks"] = weeks
            it["uid"] = uid(it)
            items.append(it)
            have[n].append(cc + "|" + _compact(title))
    return items


# column headings of curriculum tables – never entries of their own
_COL_HEAD = re.compile(r"^(Kompetenz\w*|Schlüsselw\w*|Verknüpfung\w*|Geografie|Geschichte|Geography|History|Skills|Links|"
                       r"Key ?words|Key terms|Vocabulary|Contents?|Inhalte?|Themen?|Topics?|Fachbegriffe|Fachinterne Bezüge|"
                       r"Fachübergreifende Bezüge|Fachübergreifend|Fachbezogen|Umsetzungshilfen|Leitperspektiven?|"
                       r"Aufgabengebiete|Hinweise|Bemerkungen|Notes?|Remarks)(\s*/\s*\w+)?:?$", re.I)


ORDER_SCHEMA = {"type": "object", "properties": {
    "items": {"type": "array", "items": {"type": "object", "properties": {
        "n": {"type": "integer"}, "kind": {"type": "string", "enum": ["topic", "content", "skill", "assessment", "other"]},
        "strand": {"type": "string"}}, "required": ["n", "kind"]}},
    "topics": {"type": "array", "items": {"type": "object", "properties": {
        "topic": {"type": "integer"}, "members": {"type": "array", "items": {"type": "integer"}}},
        "required": ["topic", "members"]}}},
    "required": ["items", "topics"]}


def order_with_ai(model: str, items: list[dict], subject: str, lang: str, cancel=None, progress=None, **kw) -> list[dict]:
    """One AI pass per year group: kind and strand of every entry the rules left open, and for every topic the
    entries that belong to it. Teacher's choices (kind_by_teacher / parent_by_teacher) are never changed."""
    strands = STRANDS.get(subject, {}).get(lang) or STRANDS.get(subject, {}).get("en") or []
    years = sorted({it.get("year") or "" for it in items if it.get("kind") not in ("key", "assessment", "other")})
    for k, y in enumerate(years):
        if cancel and cancel():
            break
        group = [it for it in items if (it.get("year") or "") == y and it.get("kind") not in ("key", "assessment", "other")]
        if not group:
            continue
        if progress:
            progress(k, len(years), y)
        listing = "\n".join(
            f"{n}: [p. {it.get('page')}] {it['title']}" + (f"  (TOPIC, {it['weeks']})" if it.get("weeks") else
                                                          "  (TOPIC)" if it.get("kind") == "topic" else "")
            + (f"  [{it['strand']}]" if it.get("strand") else "") for n, it in enumerate(group))
        fixed = [n for n, it in enumerate(group) if it.get("kind") == "topic"]
        prompt = (
            f"Entries of a school curriculum ({'year group ' + y if y else 'not tied to one year group'}), in the "
            "order they were read from the document. Tables were read column by column, so neighbours often belong "
            "to different topics – decide by meaning.\n"
            "1) items: for EACH entry n its kind = topic (a teaching unit or main theme; entries marked TOPIC are "
            "topics), content (a keyword, fact or sub-point taught within a topic), skill (a competence or method "
            "pupils practise, e.g. reading or drawing maps, working with sources, timelines, critical thinking), "
            "assessment (an assessment objective or criterion) or other (notes on organisation or assessment options)"
            + (f"; strand = one of {', '.join(strands)}" if strands else "") + ".\n"
            "2) topics: for EACH topic, members = the numbers of ALL content and skill entries that belong to it. "
            "Every content entry belongs to exactly one topic – choose the one it fits best (e.g. 'Mesopotamien' → "
            "'Frühe Hochkulturen', 'Rotationsachse' → 'Planet Erde', 'Klimadiagramme' → 'Wetter und Klima'). A skill "
            "belongs to the topic it is practised in; leave a skill out only if it is general for all topics."
            + (f" The topics are at least: {', '.join(map(str, fixed))}." if fixed else "")
            + " Never invent entries.\n\n" + listing)
        try:
            res = ollama.chat_json(model, [{"role": "user", "content": prompt}], ORDER_SCHEMA, salvage=True,
                                   options={"num_predict": 6000}, cancel=cancel, **kw)
        except ollama.Cancelled:
            raise
        except ollama.OllamaError:
            continue
        got = {r["n"]: r for r in res.get("items", []) if isinstance(r.get("n"), int) and 0 <= r["n"] < len(group)}
        for n, it in enumerate(group):
            r = got.get(n)
            if r and not it.get("kind_by_teacher") and not it.get("kind"):
                it["kind"] = r["kind"] if r["kind"] in KINDS else "content"
            it["kind"] = it.get("kind") or "content"
            if strands and not it.get("strand") and (r or {}).get("strand") in strands:
                it["strand"] = r["strand"]
        topics = {n for n, it in enumerate(group) if it["kind"] == "topic"}
        parent: dict[int, int] = {}
        for g in res.get("topics", []):
            t = g.get("topic")
            if t not in topics:
                continue
            for m in g.get("members") or []:
                if isinstance(m, int) and 0 <= m < len(group) and m not in topics and m not in parent:
                    parent[m] = t
        for n, it in enumerate(group):
            if it.get("parent_by_teacher") or it["kind"] == "topic":
                continue
            it["parent"] = group[parent[n]]["uid"] if n in parent else None
        # a content entry takes the strand of its topic
        by = {it["uid"]: it for it in group}
        for it in group:
            if it.get("parent") in by and by[it["parent"]].get("strand"):
                it["strand"] = by[it["parent"]]["strand"]
    for it in items:
        it["kind"] = it.get("kind") or "content"
    # chapters the rules could not tie to their table topic, now that every entry has a kind
    items = merge_twins(items, [x for x in items if x["kind"] in ("topic", "other") and not x.get("weeks")])
    # a topic named twice (overview table and detail page) where only one copy got contents: one topic
    for e in [x for x in items if x["kind"] == "topic" and not children(items, x)]:
        full = next((x for x in items if x is not e and x["kind"] == "topic" and not x.get("merged") and children(items, x)
                     and (_norm(x["title"]) == _norm(e["title"]) or _same_topic(x["title"], e["title"]))), None)
        if full:
            full.setdefault("also", []).append({"page": e["page"], "quote": e["quote"]})
            e["merged"] = full["uid"]
    return [x for x in items if not x.get("merged")]


def organise(model: str | None, items: list[dict], subject: str, lang: str, pages: list[dict] | None = None,
             cells_progress=None, **kw) -> list[dict]:
    if pages:  # the year groups again, with the current rules for year headings
        marks = documents.year_marks(pages)
        items = [dict(x, year=documents.year_of(pages, marks, x.get("quote", ""), x.get("page", 0))) for x in items]
    if model and pages and not any(x.get("cell") for x in items):
        items = add_table_keywords(model, items, pages, cancel=kw.get("cancel"), progress=cells_progress)
        if kw.get("cancel") and kw["cancel"]():
            return items
    items = rules(items, subject, lang)
    if model:
        items = order_with_ai(model, items, subject, lang, **kw)
    return items


def keep_edits(before: list[dict], now: list[dict], new: list[dict]) -> list[dict]:
    """`new` – what a job made of the list `before` – with what the teacher corrected, added or deleted since (`now`,
    #244)."""
    key = lambda it: it.get("uid") or uid(it)  # noqa: E731
    says = lambda it: {k: v for k, v in it.items() if k not in ("uid", "year")}  # noqa: E731 – PenPal adds these itself
    was, mine = ({key(it): it for it in x} for x in (before, now))
    edited = {k for k, it in mine.items() if k not in was or says(it) != says(was[k])}
    gone = was.keys() - mine.keys()
    out = [library.merge3(was.get(key(it)), mine[key(it)], it) if key(it) in edited else it for it in new if key(it) not in gone]
    out += [mine[k] for k in mine if k in edited - {key(it) for it in new}]
    return [dict(it, parent=None) if it.get("parent") in gone else it for it in out]


def children(items: list[dict], topic: dict) -> list[dict]:
    return [x for x in items if x.get("parent") == topic.get("uid")]


def find(items: list[dict], ref: dict) -> dict | None:
    """The curriculum entry behind a reference (references saved before ordering have no uid)."""
    at = (ref.get("page"), ref.get("quote"))
    return next((x for x in items if ref.get("uid") and x.get("uid") == ref["uid"]), None) or \
        next((x for x in items if (x.get("page"), x.get("quote")) == at), None) or \
        next((x for x in items if any((o.get("page"), o.get("quote")) == at for o in x.get("also") or [])), None)


def for_prompt(ref: dict, items: list[dict]) -> str:
    """A curriculum reference as the AI should see it when drafting expectations: a topic with its contents and the
    skills taught with it; a content or skill entry with the topic it belongs to."""
    me = find(items, ref) or ref
    t = f"{ref.get('code', '')} {me.get('title') or ref['title']}".strip()
    if me.get("weeks"):
        t += f" ({me['weeks']})"
    if me.get("strand"):
        t += f" [{me['strand']}]"
    top = next((x for x in items if me.get("parent") and x.get("uid") == me["parent"]), None)
    if top:
        t += f" – part of the topic '{top['title']}'"
    kids = children(items, me) if me.get("uid") else []
    cont = [k["title"] for k in kids if k.get("kind") == "content"]
    sk = [k["title"] for k in kids if k.get("kind") == "skill"]
    if cont:
        t += " – contents: " + "; ".join(cont[:25])
    if sk:
        t += " – skills: " + "; ".join(sk[:12])
    return t


# --------------------------------------------------------------------------- grading parts of a curriculum
# Assessment sections (descriptor tables, grading scales, marking sheets, operators) are shown on their own,
# as the original pages – the tables exactly as printed. Found by the document's own numbered headings (no AI);
# a section runs to the next heading of the same or a higher level further on in the numbering.

_G_KINDS = [  # (kind, pattern) – first match decides
    ("descriptors", r"deskriptor|descriptor|descripteur|leistungsbeschreibung|erwartungsniveau|anforderungsbereich"),
    ("scale", r"notens|notenschl|notenstuf|bewertungsskal|benotung|grading|grade scale|marking scale|marking system|"
              r"notation|barème|punkteskal|leistungsstufe"),
    ("sheet", r"bewertungsbogen|bewertungsraster|beurteilungsbogen|marking (sheet|grid|scheme)|assessment (sheet|grid)|"
              r"grille d'évaluation|rubric"),
    ("operators", r"operator|command words?|verbes? d'action|arbeitsaufträge"),
    ("general", r"beurteilung|bewertung|leistungsbewertung|leistungsrückmeldung|leistungsfeststellung|assessment|"
                r"évaluation|examen|prüfung"),
]
_HEAD = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(\S.{2,90})$")


def _gkind(title: str) -> str | None:
    t = title.lower()
    if re.search(r"kompetenz|competenc|compétence", t):  # "Bewertungskompetenz" is what pupils learn, not grading
        return None
    for kind, pat in _G_KINDS:
        if re.search(pat, t):
            return kind
    return None


def _num(n: str) -> tuple[int, ...]:
    return tuple(int(x) for x in n.split("."))


def _next_nums(num: tuple) -> set[tuple]:
    """The headings that may follow `num` at its level or above: 6.2 → 6.3 or 7; 5 → 6."""
    return {num[:i] + (num[i] + 1,) for i in range(len(num))}


def grading_sections(pages: list[dict]) -> list[dict]:
    """[{"title", "kind", "pages": [first, …, last]}] – the assessment parts of a curriculum, in document order."""
    heads = []  # (page, line index, number, title) – every numbered heading-like line, table of contents left out
    for pg in pages:
        for k, ln in enumerate(re.split(r"[\r\n]+", pg.get("text") or "")):
            line = ln.strip()
            m = _HEAD.match(line)
            if m and not re.search(r"\.{4,}|…{2,}", line) and m.group(2)[0].isupper():
                heads.append((pg["page"], k, _num(m.group(1)), m.group(2).strip()))
    n_pages = pages[-1]["page"] if pages else 0
    out = []
    for i, (page, _, num, title) in enumerate(heads):
        kind = _gkind(title)
        if not kind:
            continue
        nxt = _next_nums(num)
        # the section runs to the next heading that continues the numbering (numbered lists inside are skipped)
        succ = next(((p2, k2) for p2, k2, n2, _ in heads[i + 1:] if n2 in nxt and p2 >= page), None)
        if succ:
            end = succ[0] - 1 if succ[1] <= 2 and succ[0] > page else succ[0]  # at the top of its page: ends before
        else:
            end = n_pages
        out.append({"title": f"{'.'.join(map(str, num))} {title}", "num": num, "kind": kind,
                    "pages": list(range(page, max(page, end) + 1))})
    # a subsection inside a listed section (5. Bewertung ⊃ 5.1 Leistungsdeskriptoren) is named in it, not twice
    keep = []
    for sct in out:
        parent = next((k for k in keep if sct["num"][:len(k["num"])] == k["num"] and len(sct["num"]) > len(k["num"])), None)
        if parent:
            if parent["kind"] == "general":
                parent["kind"] = sct["kind"]  # "5. Bewertung" mainly holds the descriptor table
            parent.setdefault("parts", []).append(sct["title"])
            continue
        keep.append(sct)
    for k in keep:
        k.pop("num")
    return keep


def _starts_page(pages: list[dict], page: int, num: tuple) -> bool:
    """Does the heading `num` stand at the top of its page (then the page before ends the section)?"""
    pg = next((p for p in pages if p["page"] == page), None)
    if not pg:
        return False
    lines = [l.strip() for l in re.split(r"[\r\n]+", pg.get("text") or "") if l.strip()]
    head = ".".join(map(str, num))
    return any(l.startswith(head) for l in lines[:3])


def grading_document(pages: list[dict], title: str = "") -> bool:
    """The whole document is about assessment (a separate marking guide, grading scale, descriptor list)."""
    first = " ".join((pages[0].get("text") or "")[:400].split()) if pages else ""
    if _gkind(title) or _gkind(first[:160]) in ("descriptors", "scale", "sheet"):
        return True
    secs = grading_sections(pages)
    covered = {p for s in secs for p in s["pages"]}
    return bool(pages) and len(covered) >= 0.6 * len(pages)
