"""The official grids with points of a language syllabus (#135): 'Rubric for Understanding Literature – Total 40' with Content 20,
Personal Response 10, Writing 10. Read along the drawn lines of the class's own syllabus, word for word, no AI. Only grids whose
criteria add up to the official total are given back.

find(pdf_bytes) → [{"page", "title", "total", "criteria": [{"title", "max", "aspects", "levels": [["20-19", "…"], …]}]}]"""
from __future__ import annotations

import re

from . import ruled_tables

_POINTS = re.compile(r"\d{1,2}(?:[.,]5)?(?:\s*[-–]\s*\d{1,2})?")
_TOTAL = re.compile(r"(?:Total|gesamt)\D{0,14}?(\d{2,3})\b|[-–]\s*(\d{2,3})\s*(?:Punkte|points)\b", re.I)
_WORTH = re.compile(r"\d{1,2}(?:\s*(?:points|Punkte))?")
_NO_NAME = re.compile(r"(?:Aspects? for Judge?ment|Teilbereich|Bewertungskriterien|Critères d.évaluation|Critères)?\s*", re.I)


def _high(points: str) -> float:
    return max(float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d)?", points))


def _points_row(row: list[dict], least: int = 5) -> list[str] | None:
    """'Content | 10 | 9 | 8 | 7-6 | 5 | 4-3 | 2-0' → the points, best first."""
    cells = [c["text"] for c in row[1:]]
    while cells and not cells[-1]:
        cells.pop()
    if not least <= len(cells) <= 8 or not all(_POINTS.fullmatch(c) for c in cells):
        return None
    high = [_high(c) for c in cells]
    # one official grid counts '4-3 · 3-2': equal neighbours are possible, rising ones are not
    return cells if all(a >= b for a, b in zip(high, high[1:])) and high[0] > high[-1] else None


def _first_line(cell: dict, join) -> tuple[str, str]:
    top = min(w["y"] for w in cell["words"])
    head = [w for w in cell["words"] if w["y"] < top + 3]
    name, rest = join([dict(w, page=0) for w in head]), join([dict(w, page=0) for w in cell["words"] if w["y"] >= top + 3])
    return _whole(name, rest)


def _whole(name: str, rest: str) -> tuple[str, str]:
    """A name on two lines: 'Persönliche' / 'Stellungnahme'."""
    if re.fullmatch(r"\w+(?:liche|ische)", name) and rest:
        word, _, rest = rest.partition(" ")
        name += " " + word
    if (rest[:1].islower() or re.search(r"\b(?:der|des|de|of|the)$", name)) and rest and len(rest) < 60:  # 'Identification' / 'of the syntactical structures'
        name, rest = f"{name} {rest}", ""
    return name, rest


def _label(points: str) -> str:
    """'3 – 4' → '4-3', as everywhere in PenPal: the better points first."""
    return "-".join(sorted(re.findall(r"\d+(?:[.,]\d)?", points), key=_high, reverse=True))


def find(pdf_bytes: bytes) -> list[dict]:
    import pypdfium2 as pdfium

    from .syllabus_tables import _join, _lines, _words
    pages, grids = _words(pdf_bytes), []
    pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        crit, points, bottom, named = None, [], 0.0, ""
        for n, page in enumerate(pdf):
            bottom = 0.0
            for row in ruled_tables.rows_of(page, pages[n]):
                for c in row:
                    c["text"] = _join([dict(w, page=0) for w in c["words"]])
                if len(row) == 2 and row[0]["text"] and _WORTH.fullmatch(row[1]["text"]) \
                        and not _NO_NAME.fullmatch(row[0]["text"]):  # '1. Grammar | 12 points' (Ancient Greek)
                    named = re.sub(r"ungs (?=[a-zäöüß])", "ungs", re.sub(r"^\d+\.\s*", "", row[0]["text"]))
                    continue
                got = _points_row(row, 4 if named else 5)
                if got:
                    above = [" ".join(w["text"] for w in ln) for ln in _lines(pages[n]) if bottom <= ln[0]["y"] < row[0]["top"]]
                    at = next((i for i in range(len(above) - 1, -1, -1) if _TOTAL.search(above[i])), None)
                    title = above[at] if at is not None else ""
                    total = int(next(filter(None, _TOTAL.search(title).groups()))) if title else 0
                    title = re.sub(r"(?:points|Punkte)?[\s)]*$", "", _TOTAL.sub("", title), flags=re.I).strip(" -–:,(")
                    if at and len(title) < 12:  # 'Part 2' says little: the line above it names the exam
                        title = f"{above[at - 1]} – {title}"
                    if title or not grids or _full(grids[-1]):
                        grids.append({"page": n + 1, "title": title, "total": total, "criteria": []})
                    points = got
                    crit = {"title": named or ("" if _NO_NAME.fullmatch(row[0]["text"]) else re.sub(r"^\d+\.\s*", "", row[0]["text"])), "max": _high(got[0]),
                            "aspects": "", "levels": [[_label(p), ""] for p in got]}
                    grids[-1]["criteria"].append(crit)
                    named = ""
                elif crit and len(row) > len(points) and any(c["text"] for c in row[1:]):
                    about = row[0]["text"]
                    if not crit["title"] and row[0]["words"]:
                        crit["title"], about = _first_line(row[0], _join)
                    elif not crit["aspects"]:
                        crit["title"], about = _whole(crit["title"], about)
                    crit["aspects"] = "; ".join(x for x in (crit["aspects"], about) if x)
                    for lv, c in zip(crit["levels"], row[1:]):
                        lv[1] = "; ".join(x for x in (lv[1], c["text"]) if x)
                elif sum(bool(c["text"]) for c in row) > 1:
                    crit = None  # another table
                else:
                    continue  # an empty row or the word 'Bewertungskriterien' over the points
                bottom = max([bottom] + [w["y"] for c in row for w in c["words"]])
    finally:
        pdf.close()
    out = []
    for g in grids:
        for c in g["criteria"]:
            c["max"] = int(c["max"]) if c["max"] == int(c["max"]) else c["max"]
        g["criteria"] = [c for c in g["criteria"] if c["title"] and all(t for _, t in c["levels"])]
        same = [c["levels"] for c in g["criteria"]]
        # only a grid read completely: its criteria make up the official total
        if len(same) >= 2 and sum(c["max"] for c in g["criteria"]) == g["total"] and all([c["levels"] for c in o["criteria"]] != same for o in out):
            out.append(g)
    return out


def _full(grid: dict) -> bool:
    return bool(grid["total"]) and sum(c["max"] for c in grid["criteria"]) >= grid["total"]
