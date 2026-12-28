"""Read a class list (Excel/CSV, Word, PDF, photo) into "First Last" names.

Spreadsheets are read directly (no AI). Text documents and photos go through the
model; every name it returns must literally appear in the document, otherwise it
is dropped – no invented pupils.
"""

import csv
import re
from pathlib import Path

from . import documents, ollama, transcribe

FIRST = re.compile(r"^(vorname|first ?name|given ?name|rufname)", re.I)
LAST = re.compile(r"^(nachname|familienname|last ?name|surname|family ?name)", re.I)
# a header cell is the word alone ("Name", "Schüler:in") – a title like "Schülerliste Klasse 5a" is no header (#33)
FULL = re.compile(r"^(name|namen|sch(ü|ue)ler([:/*_(]?-?in(nen)?\)?)?|pupils?|students?|schülername|(nach|familien)?name, ?vorname|"
                  r"vor(name)?-? ?(und|&|\+|/) ?(nach|zu)name|(first|full) ?(and last )?name|last ?name, ?first ?name)\s*:?$", re.I)
SKIP = re.compile(r"(klasse|class|datum|date|lehrer|teacher|nr\.?|no\.?|#|geb|birth|e-?mail)", re.I)
# lines that name the class, the teacher, a date or a room – never a pupil (#33)
# … only with a colon or a number ("Lehrer: Herr X", "Klasse 5a", "Raum 12") – "Lehrer, Max" is a pupil
NOT_PUPIL = re.compile(r"^(klasse|class|klassenlehrer(in)?|lehrer(in)?|teacher|tutor|datum|date|schuljahr|"
                       r"school ?year|raum|room|schülerliste|class ?list|liste)\b.*(:|\d)", re.I)
LETTER = re.compile(r"[^\W\d_]")  # a letter of any script – Greek, Cyrillic … (#33)
LAST_FIRST = re.compile(r"^(nachname|familienname|name|last ?name|surname)\s*,\s*(vorname|first ?name)\s*$", re.I)


def _flip(name: str) -> str:
    """'Muster, Max' -> 'Max Muster'."""
    if "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
        if first and last:
            return f"{first} {last}"
    return name.strip()


def _clean(names) -> list[str]:
    """Names as written, in order. Two pupils with the same name stay two (#33) – same_names() tells the teacher."""
    out = []
    for n in names:
        n = re.sub(r"\s+", " ", str(n or "")).strip(" ;\t-•*0123456789.)")
        if len(n) < 2 or not LETTER.search(n) or SKIP.fullmatch(n) or NOT_PUPIL.match(n) or FULL.match(n):
            continue
        out.append(_flip(n))
    return out


def same_names(names: list[str]) -> list[str]:
    """Names that occur more than once – the class window says so, the teacher decides (#33)."""
    seen, twice = set(), []
    for n in names:
        if n.lower() in seen and n not in twice:
            twice.append(n)
        seen.add(n.lower())
    return twice


def in_document(part: str, text: str) -> bool:
    """A name part stands in the document as a whole word ('Ann' is not in 'Anna', #33)."""
    return bool(re.search(rf"(?<!\w){re.escape(documents.normalise(part))}(?!\w)", documents.normalise(text)))


def _from_rows(rows: list[list], headed: bool = False, notes: list[dict] | None = None) -> list[str] | None:
    """The names of a table. headed: only if a heading says where they are. notes: gets what the teacher should check."""
    rows = [[str(c).strip() if c is not None else "" for c in r] for r in rows if any(c not in (None, "") for c in r)]
    if not rows:
        return None
    for hi, row in enumerate(rows[:10]):  # look for a header row
        f = next((i for i, c in enumerate(row) if FIRST.match(c)), None)
        l = next((i for i, c in enumerate(row) if LAST.match(c)), None)
        n = next((i for i, c in enumerate(row) if FULL.match(c) and i not in (f, l)), None)
        if f is not None and (l is not None or n is not None):
            li = l if l is not None else n
            return _clean(f"{r[f]} {r[li]}" for r in rows[hi + 1:] if len(r) > max(f, li) and (r[f] or r[li]))
        if n is not None:
            return _clean(r[n] for r in rows[hi + 1:] if len(r) > n)
    if headed:
        return None
    # no header: the column with the most name-like cells
    best, score = 0, -1
    for col in range(max(len(r) for r in rows)):
        vals = [r[col] for r in rows if len(r) > col]
        sc = sum(1 for v in vals if re.fullmatch(r"[^\W\d_'’\- ,.]?[\w'’\- ,.]{2,60}", v) and LETTER.search(v)
                 and " " in v.strip() or "," in v)
        if sc > score:
            best, score = col, sc
    beside = _names_beside(rows, best)
    if beside == "split" or (score <= 0 and beside):
        raise NeedsAI
    if score <= 0:
        return None
    if beside == "unsure" and notes is not None:
        notes.append({"key": "c_import_surnames", "p": {}})
    return _clean(r[best] for r in rows if len(r) > best)


class NeedsAI(Exception):
    """The names stand in several columns without headings: which one holds the surnames only the AI can tell (#235)."""


def _names_beside(rows: list[list[str]], best: int) -> str:
    """Do surnames stand next to the column taken for whole names? 'split': yes, it has first names alone too; 'unsure': each
    of its cells has two words, "Anna Lena | Berg" or "Anna Schmidt | Trier"; '': no other names – or the same few words again
    and again ("Latein"), or the comma says which is the surname."""
    word = re.compile(r"[^\W\d_][^\W\d_'’. -]+([ '’.-]+[^\W\d_'’. -]+)*")
    found = ""
    for col in range(max(map(len, rows))):
        pairs = [(r[best], r[col]) for r in rows if len(r) > max(best, col) and r[best] and word.fullmatch(r[col]) and not r[col].islower()]
        if col == best or len(pairs) * 2 < sum(len(r) > best and bool(r[best]) for r in rows):
            continue
        if any(" " not in name and "," not in name for name, _ in pairs):
            return "split"
        if not all("," in name for name, _ in pairs) and len({x for _, x in pairs}) * 2 >= len(pairs):
            found = "unsure"
    return found


SHEETS = (".csv", ".xlsx", ".xlsm", ".xls")
IMAGES = (".jpg", ".jpeg", ".png", ".heic", ".webp")


class ProtectedList(Exception):
    """An Excel file with a password (shown to the teacher in plain words)."""


class UnsupportedList(Exception):
    """A file type PenPal cannot read as a class list (shown to the teacher in plain words)."""


def _sheets(path: Path, notes: list[dict]) -> list[tuple[str, list[list]]]:
    """All tables of a spreadsheet file: (title, rows of cells)."""
    suf = path.suffix.lower()
    if suf == ".csv":
        raw, sure = documents.decode_any(path.read_bytes())
        if not sure:
            notes.append({"key": "c_import_guessed", "p": {}})
        try:
            dialect = csv.Sniffer().sniff(raw[:4000], delimiters=";,\t") if raw.strip() else csv.excel
        except csv.Error:
            dialect = csv.excel
        lines = raw.splitlines()
        # one column "Nachname, Vorname" without quotes: the comma is part of the name, not a separator (#33)
        body = [x for x in lines if x.strip()]
        one_column = (getattr(dialect, "delimiter", ",") == "," and body and "," not in body[0]  # header "Name"
                      and sum(x.count(",") == 1 for x in body[1:]) >= max(1, len(body[1:]) * .6))
        if one_column or (getattr(dialect, "delimiter", ",") == "," and any(LAST_FIRST.match(x.strip()) for x in lines[:10])):
            return [("", list(csv.reader(lines, delimiter="\x1f")))]  # quotes still read, the comma kept in the name
        return [("", list(csv.reader(lines, dialect)))]
    if suf == ".xls":  # Excel 97–2003, e.g. exports of school-administration systems
        import xlrd
        book = xlrd.open_workbook(str(path))
        return [(sh.name, [sh.row_values(i) for i in range(sh.nrows)]) for sh in book.sheets()]
    from openpyxl import load_workbook
    if path.read_bytes()[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":  # an encrypted .xlsx is packed like an old .xls
        raise ProtectedList(path.name)
    wb = load_workbook(path, read_only=True, data_only=True)
    return [(ws.title, [list(r) for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]


def _spreadsheet(path: Path, notes: list[dict]) -> tuple[list[str] | None, str]:
    """Names from the name column(s) if recognisable, plus the plain text for the AI fallback. A sheet with a heading over
    the names goes before one without (a cover sheet); further sheets with names are told, not dropped silently."""
    sheets = _sheets(path, notes)
    tables = [rows for _, rows in sheets]
    for headed in (True, False):
        doubts: dict[str, list[dict]] = {}
        try:
            found = [(title, names) for title, rows in sheets if (names := _from_rows(rows, headed, doubts.setdefault(title, [])))]
        except NeedsAI:  # one sheet the AI must read: it gets them all, none is left out silently
            break
        if found:
            notes += doubts[found[0][0]]
            if len(found) > 1:
                notes.append({"key": "c_import_sheets", "p": {
                    "sheet": found[0][0], "others": ", ".join(f"{title} ({len(names)})" for title, names in found[1:])}})
            return found[0][1], ""
    text = "\n".join("\t".join(str(c) for c in r if c not in (None, "")) for rows in tables for r in rows)
    return None, text


SCHEMA = {"type": "object", "properties": {"pupils": {"type": "array", "items": {"type": "object", "properties": {
    "first": {"type": "string"}, "last": {"type": "string"}}, "required": ["first", "last"]}}}, "required": ["pupils"]}


def read(path: str, model: str) -> list[str]:
    return read_with_notes(path, model)[0]


def read_with_notes(path: str, model: str) -> tuple[list[str], list[dict]]:
    """(names, what the teacher should know about the reading: [{'key', 'p'}])"""
    notes: list[dict] = []
    return _read(Path(path), model, notes), notes


def _read(p: Path, model: str, notes: list[dict]) -> list[str]:
    suf = p.suffix.lower()
    if suf not in SHEETS and suf not in documents.DOC_TYPES:
        raise UnsupportedList(suf or p.name)

    def ocr(img_path):
        ollama.start()
        b64 = transcribe.for_model(Path(img_path))
        return transcribe.read_page(model, b64, keep=True)["text"]
    if suf in SHEETS:
        names, text = _spreadsheet(p, notes)
        if names:
            return names
    else:
        text = "\n".join(pg["text"] for pg in documents.extract(p, ocr=ocr))
        if suf in (".txt", ".md") and not documents.decode_any(p.read_bytes())[1]:
            notes.append({"key": "c_import_guessed", "p": {}})
    if not text.strip():
        return []
    ollama.start()
    prompt = ("This is a class list from a school. List every pupil exactly as written, split into first name "
              "and last name. Ignore teachers, headings, dates, numbers, room names and anything that is not a "
              "pupil's name. Do not invent or complete names.\n\n--- DOCUMENT ---\n" + text[:20000])
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], SCHEMA, options={"temperature": 0})
    out = []
    for pu in res.get("pupils", []):
        first, last = (pu.get("first") or "").strip(), (pu.get("last") or "").strip()
        parts = [x for x in (first, last) if x]
        # guard: every part of the name must appear in the document
        if parts and all(in_document(x, text) for x in parts):
            out.append(" ".join(parts))
    return _clean(out)
