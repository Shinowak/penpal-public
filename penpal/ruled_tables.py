"""Attainment-descriptor tables read along their drawn lines (#133): every cell exactly as the PDF rules it, no AI, no guessing
from distances. Two layouts of the European Schools: the bands as rows (Political Sciences, Philosophy, Myth and Society) and the
bands as columns (Economics, Sustainability). syllabus_tables.find decides which result counts."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

BANDS = ("A", "B", "C", "D", "E", "F", "FX")
_RANGE = re.compile(r"(?<![\d.,])(10|\d)(?:[.,]\d)?\s*[-–]\s*(10|\d)(?:[.,]\d)?(?![\d.,]*\d)")
_FROM = {"9": "A", "8": "B", "7": "C", "6": "D", "5": "E", "3": "F", "0": "FX"}
_NEAR = 3.0  # lines this close are one line


def turned(page):
    """A page shown turned (a wide table on an upright sheet) keeps its places unturned: → a function that turns a box
    (left, bottom, right, top) as the reader sees it."""
    rotation, (width, height) = page.get_rotation(), page.get_size()
    return {90: lambda b: (b[1], height - b[2], b[3], height - b[0]),
            180: lambda b: (width - b[2], height - b[3], width - b[0], height - b[1]),
            270: lambda b: (width - b[3], b[0], width - b[1], b[2])}.get(rotation, lambda b: b)


def _lines(page) -> tuple[list[tuple], list[tuple]]:
    """Drawn lines, y from the top: horizontal (y, x0, x1) and vertical (x, y0, y1). Word draws them as thin boxes."""
    import pypdfium2.raw as raw
    turn = turned(page)
    _, height = page.get_size()
    hor, ver = [], []
    for ob in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=4):
        try:
            x0, y0, x1, y1 = ob.get_bounds() if hasattr(ob, "get_bounds") else ob.get_pos()
        except Exception:  # noqa: BLE001 – an object without a place draws nothing
            continue
        x0, y0, x1, y1 = turn((x0, y0, x1, y1))
        w, h = x1 - x0, y1 - y0
        if h < 2.5 and w > 3:
            hor.append((height - (y0 + y1) / 2, x0, x1))
        elif w < 2.5 and h > 3:
            ver.append(((x0 + x1) / 2, height - y1, height - y0))
        elif w > 8 and h > 8 and _stroked(ob):  # a box drawn as a whole: its four sides (a filled one is a background)
            hor += [(height - y1, x0, x1), (height - y0, x0, x1)]
            ver += [(x0, height - y1, height - y0), (x1, height - y1, height - y0)]
    return hor, ver


def _stroked(ob) -> bool:
    import ctypes

    import pypdfium2.raw as raw
    fill, stroke = ctypes.c_int(), ctypes.c_int()
    return bool(raw.FPDFPath_GetDrawMode(ob.raw, fill, stroke)) and bool(stroke.value)


def _merge(values: list[float]) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] > _NEAR:
            out.append(v)
    return out


def _runs(hor: list[tuple]) -> list[tuple]:
    """Pieces of one line, drawn cell by cell, put together."""
    out: list[list[float]] = []
    level = _merge([y for y, *_ in hor])  # pieces a hair apart are one line
    for y, a, b in sorted((max(v for v in level if v <= y + 0.01), a, b) for y, a, b in hor):
        if out and abs(out[-1][0] - y) <= 1.5 and a <= out[-1][2] + _NEAR:
            out[-1][2] = max(out[-1][2], b)
        else:
            out.append([y, a, b])
    return [tuple(o) for o in out]


def _covered(spans: list[tuple], lo: float, hi: float) -> bool:
    """Do the pieces of a line run from lo to hi (small gaps at the corners aside)?"""
    at = lo + _NEAR
    for a, b in sorted(spans):
        if a <= at + _NEAR:
            at = max(at, b)
    return at >= hi - _NEAR


def rows_of(page, words: list[dict]) -> list[list[dict]]:
    """The ruled rows of a page, top to bottom: [{x0, x1, words}] from left to right. A line across the whole table parts two rows."""
    hor, ver = _lines(page)
    # a line of the table runs from one upright line to another – an underlined word does not
    edges = [x for x, *_ in ver]
    ys = _merge([y for y, a, b in _runs(hor) if sum(any(abs(e - x) <= _NEAR for x in edges) for e in (a, b)) == 2])
    # a line missing in the PDF still shows where all upright lines end and start anew (Sustainability)
    columns = len(_merge(edges))
    for y in _merge([b for _, _, b in ver]):
        ends = len(_merge([x for x, _, b in ver if abs(b - y) <= _NEAR]))
        starts = len(_merge([x for x, t, _ in ver if abs(t - y) <= _NEAR]))
        if columns >= 3 and ends == starts == columns and all(abs(y - v) > _NEAR for v in ys):
            ys.append(y)
    ys.sort()
    rows = []
    for top, bottom in zip(ys, ys[1:]):
        mid = (top + bottom) / 2
        xs = _merge([x for x, a, b in ver if a <= mid <= b and min(b, bottom) - max(a, top) > 0.6 * (bottom - top)])
        if len(xs) < 3:
            continue
        cells = []
        for a, b in zip(xs, xs[1:]):
            inside = [w for w in words if top < w["y"] - w["h"] / 2 <= bottom and a <= (w["x0"] + w["x1"]) / 2 < b]
            open_top = not _covered([(p, q) for y, p, q in hor if abs(y - top) <= _NEAR], a, b)  # goes on from the row above
            cells.append({"x0": a, "x1": b, "top": top, "words": inside, "open": open_top})
        rows.append(cells)
    _hidden_back(rows, words)
    return rows


def _hidden_back(rows: list[list[dict]], words: list[dict]) -> None:
    """Text longer than its cell runs on, hidden, under the row below (Geography, #286). In the PDF it still follows the words
    of its own cell directly, and lies over the words of the cell below: it goes back to its cell."""
    at = {id(w): i for i, w in enumerate(words)}
    for upper, lower in zip(rows, rows[1:]):
        for a, b in zip(upper, lower):
            if len(upper) != len(lower) or not a["words"] or abs(a["x0"] - b["x0"]) > _NEAR:
                continue
            last, here = max(at[id(w)] for w in a["words"]), {at[id(w)]: w for w in b["words"]}
            run = []
            while last + 1 + len(run) in here:
                run.append(here[last + 1 + len(run)])
            own = [w for w in b["words"] if all(w is not r for r in run)]
            if run and own and min(w["y"] for w in own) < max(w["y"] for w in run):
                a["words"], b["words"] = a["words"] + run, own


def _cell(row: list[dict], x: float) -> dict | None:
    return next((c for c in row if c["x0"] <= x < c["x1"]), None)


def _band(text: str) -> str | None:
    if sum(len(t) == 1 and t.isalpha() for t in text.split()) > 1:  # a heading printed upright, letter by letter
        return None
    if m := _RANGE.search(text):
        return _FROM.get(m.group(1))
    return next((b for t in text.split() if (b := "FX" if t == "Fx" else t) in BANDS), None)


def _add(store: dict, key, words: list[dict], page: int) -> None:
    store.setdefault(key, []).extend(dict(w, page=page) for w in words)


def read(pdf_bytes: bytes, pages: list[list[dict]], join) -> list[dict]:
    """[{page, criteria: [{name, covers, descriptors}]}] of every ruled table with all seven bands."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        rows = [(n, [c | {"text": join([dict(w, page=0) for w in c["words"]])} for c in r])
                for n, page in enumerate(pdf) for r in rows_of(page, pages[n])]
    finally:
        pdf.close()
    return sorted(_across(rows, join) + _down(rows, join, pages), key=lambda t: t["page"])


_VERDICT = re.compile(r"(?:excellent|very good|good|satisfactory|sufficient|failed|fail|very weak|weak|ausgezeichnet|exzellent|sehr gut|gut|"
                      r"befriedigend|ausreichend|mangelhaft|ungenügend|nicht bestanden|sehr schwach|schwach|très bien|très faible|bien|"
                      r"satisfaisant|suffisant|échec|faible|[\W\d_])+", re.I)


_REST = re.compile(r"(?:\d\s+)?(?:Competences?|Kompetenz(?:en)?|Compétences?)")  # 'Digital and Information' / 'Competences'


def _only_marks(cells: list[dict]) -> bool:
    """The rest of a head: '9-10 Excellent', '8-8.9 Very good' … – repeated on every page or above every criterion."""
    return all(re.search(r"\w", c["text"]) and _VERDICT.fullmatch(c["text"]) for c in cells)


def _across(rows: list[tuple], join) -> list[dict]:
    """The bands as columns, one criterion per row."""
    out, i = [], 0

    def head(row):  # the x-middles of the seven band columns
        at = [((c["x0"] + c["x1"]) / 2, _band(c["text"])) for c in row if len(c["text"]) < 60]
        at = [(x, b) for x, b in at if b]
        return [x for x, _ in at] if tuple(b for _, b in at) == BANDS else None
    while i < len(rows):
        n, row = rows[i]
        i += 1
        xs = head(row)
        if not xs:
            continue
        width = len(row)
        crit: list[dict] = []
        begun = ""  # a name that starts beside the repeated head ('AD2' / 'Der/die Schüler/in' / 'kann …')
        while i < len(rows) and rows[i][0] <= n + (1 if crit else 0):
            page, row = rows[i]
            i += 1
            if page != n and len(row) == width:  # the same table with other column widths on the next page
                xs = [(c["x0"] + c["x1"]) / 2 for c in row[-7:]]
            side = [c for c in row if c["x1"] <= xs[0]]  # left of band A: the criterion's name
            left = lambda: _name([w for c in side for w in c["words"]], join)  # noqa: E731,B023
            if head(row):  # the head repeated on the next page
                n, begun = page, f"{begun} {left()}".strip()
                continue
            cells = [_cell(row, x) for x in xs]
            if None in cells or len({id(c) for c in cells}) < 7:
                i -= 1
                break
            n = page
            if _only_marks(cells):
                begun = f"{begun} {left()}".strip()
                continue
            words, label = [w for c in side for w in c["words"]], left()
            if label and begun and (label[0].islower() or re.match(r"[A-Z]{1,3}\s?\d+\b", begun)):
                label = f"{begun} {label}"
            begun = ""
            rest = label[:1].islower() or crit and crit[-1]["name"].endswith("-") or _REST.fullmatch(label)
            if label and rest and crit and side[0]["open"] and page == crit[-1]["page"]:  # one name beside two rows
                crit[-1]["words"] += words
                crit[-1]["name"] = _name(crit[-1]["words"], join)
            elif label or not crit:
                crit.append({"name": label, "cells": {}, "words": words, "page": page})
            for b, c in zip(BANDS, cells):
                _add(crit[-1]["cells"], b, c["words"], page)
        done = [{"name": c["name"], "covers": "", "descriptors": {b: _text(c["cells"].get(b), join) for b in BANDS}} for c in crit]
        done = [c for c in done if c["name"] and sum(len(t) > 2 for t in c["descriptors"].values()) >= 5]
        if done:
            out.append({"page": n + 1 if not crit else min(w["page"] for c in crit for ws in c["cells"].values() for w in ws) + 1, "criteria": done})
    return out


def _with_bands(rows: list[tuple]) -> list[tuple]:
    """(page, row, band): the band stands once in a cell that may span several rows – every one of them has it."""
    out, i = [], 0
    while i < len(rows):
        j = i + 1  # no line above the first cell: it goes on from the row before
        while j < len(rows) and rows[j][0] == rows[i][0] and rows[j][1][0]["open"] and rows[j - 1][1][0]["x1"] == rows[j][1][0]["x1"]:
            j += 1
        band = next((b for _, r in rows[i:j] if (b := _row_band(r))), None)
        out += [(n, r, band) for n, r in rows[i:j]]
        i = j
    return out


def _edges(row: list[dict]) -> list[float]:
    return [c["x0"] for c in row] + [row[-1]["x1"]]


def _within(row: list[dict], shape: list[float]) -> bool:
    """A row whose cells are joined cells of the table ('For oral performance only' over three columns)."""
    return len(row) < len(shape) - 1 and all(any(abs(x - e) <= _NEAR for e in shape) for x in _edges(row))


def _down(plain_rows: list[tuple], join, pages: list[list[dict]]) -> list[dict]:
    """The bands as rows, one criterion per column – or per sub-row with its own name ('Reading', 'Writing'), then a table for
    every column beside it (the three cycles of the languages)."""
    rows, out, i = _with_bands(plain_rows), [], 0
    texts = lambda row: [re.sub(r"\s", "", c["text"]) for c in row]  # noqa: E731
    while i < len(rows):
        if rows[i][2] != "A":
            i += 1
            continue
        start, band, cells, order, n = i, None, {}, [], rows[i][0]
        j = i
        while j < len(rows) and rows[j][2] == "A":
            j += 1
        shape = _edges(max((r for _, r, _ in rows[i:j]), key=len))
        heads = []  # the rows above the first band: the table's head, repeated on every page
        while start - len(heads) - 1 >= 0 and len(heads) < 3 and rows[start - len(heads) - 1][0] == n \
                and rows[start - len(heads) - 1][2] is None:
            heads.append(rows[start - len(heads) - 1][1])
        head_texts = [texts(r) for r in heads]
        header = next((r for r in heads if len(r) == len(shape) - 1 and any(texts(r))), [])
        while i < len(rows) and rows[i][0] <= n + 1:
            page, row, b = rows[i]
            if texts(row) in head_texts or (i > start and _within(row, shape)):
                i += 1
                continue
            if band == "FX" and (b not in (None, "FX") or b is None and row[0]["text"]):  # the last band is through
                break
            if len(row) != len(shape) - 1 and i == start and _within(row, shape):
                band, i = "A", i + 1
                continue
            if len(row) != len(shape) - 1 or b and band and BANDS.index(b) not in (BANDS.index(band), BANDS.index(band) + 1):
                break
            band, n = b or band, page
            order.append((band, page, row))
            i += 1
        i = max(i, start + 1)
        if band != "FX":
            continue
        for band, page, row in order:
            for k, c in enumerate(row):
                _add(cells.setdefault(k, {}), band, c["words"], page)
        text = {k: {b: _text(by.get(b), join) for b in BANDS} for k, by in cells.items()}
        long = [k for k, by in text.items() if sum(len(t) >= 25 for t in by.values()) >= 5
                and sum(len(t) <= 80 and bool(_RANGE.search(t)) for t in by.values()) < 5]  # the marks themselves, with a longer verdict
        letters = next((k for k, by in text.items() if sum(t == b for b, t in by.items()) >= 5), -1)
        long = [k for k in long if k > letters]  # left of the letters stands the verdict in words ('Excellent though not flawless …')
        first = rows[start]
        named = _sub_rows(order, long, join)
        if named:
            above = join([dict(w, page=0) for w in pages[first[0]] if w["y"] < first[1][0]["top"]])
            for k, crit in named.items():
                title = _name(header[k]["words"], join) if header else ""
                cycle = cycle_of(title) or (cycle_of(above) if len(named) == 1 else None)
                t = {"page": first[0] + 1, "criteria": crit, "by_row": True, "to": n + 1}
                out.append(t | ({"cycle": cycle} if cycle else {}))
        elif long:
            name = lambda k: _name(header[k]["words"], join) if header else ""  # noqa: E731
            out.append({"page": first[0] + 1, "top": first[1][0]["top"], "criteria": [{"name": name(k), "covers": "", "descriptors": text[k]} for k in long]})
    return out


_CYCLE = re.compile(r"(?:Cycle|Lernstufe|Zyklus|Cicle|Ċiklu)\s*([123])\b|\b(?:S([357])\b|([357])\.\s*(?:Jahrgangsstufe|Klasse)\b)", re.I)


def cycle_of(text: str) -> int | None:
    """The cycle a column or table is for: 'End of Cycle 2', 'Lernstufe 2', 'S5' → 2. The last one named counts."""
    found = _CYCLE.findall(text)
    if not found:
        return None
    cycle, *years = found[-1]
    return int(cycle) if cycle else {"3": 1, "5": 2, "7": 3}["".join(years)]


def _row_band(row: list[dict]) -> str | None:
    """The band a row is marked with, in the short cells on the left."""
    for i, c in enumerate(row[:3]):
        if len(c["text"]) > 40 and i < 2 and any(x["text"].strip() in BANDS for x in row[i + 1:3]):
            continue  # Music: the verdict in a sentence, then the letter
        if len(c["text"]) > 40:  # a mark with a longer verdict ('9-10 Exzellente, wenn auch nicht fehlerlose Leistung')
            head = c["text"] if c["text"].split()[0] in BANDS else c["text"][:12]
            return _band(head) if len(c["text"]) <= 80 and _RANGE.search(head) else None
        if b := _band(c["text"]):
            return b
    return None


def _sub_rows(order: list[tuple], long: list[int], join) -> dict[int, list[dict]] | None:
    """{column: criteria} where rows have a name of their own left of the long texts, again in every band."""
    for at in dict.fromkeys(k - 1 for k in long if k):  # the column of the names stands beside the first long text
        names, cells, name = {}, {}, None
        labels = [_name(row[at]["words"], join) for _, _, row in order]
        for i, (a, b) in enumerate(zip(labels, labels[1:])):  # a name broken by the end of the page
            if a and b[:1].islower() and order[i][1] != order[i + 1][1]:
                labels[i], labels[i + 1] = a + b, ""
        for (band, page, row), label in zip(order, labels):
            if label and not _band(label):
                name = re.sub(r"\W", "", label).casefold()
                names.setdefault(name, label)
            if name:
                for k in (c for c in long if c > at):
                    _add(cells.setdefault((k, name), {}), band, row[k]["words"], page)
        for x, y in [(x, y) for x in names for y in names if x != y]:  # 'Arguing/ reasoning' in band A, '… persuading' below
            bx, by = ({b for k, n in cells if n == z for b, ws in cells[k, n].items() if ws} for z in (x, y))
            alike = re.split(r"[\s/]", names[x])[0] == re.split(r"[\s/]", names[y])[0] or SequenceMatcher(None, x, y).ratio() > 0.8
            if bx and len(bx) < len(by) and not bx & by and alike:
                for k in (c for c in long if c > at):
                    for b, ws in cells.pop((k, x), {}).items():
                        cells[k, y][b] = ws
        names = {x: label for x, label in names.items() if any(n == x for _, n in cells)}
        full = [x for x in names if any(sum(bool(ws) for ws in cells[k, x].values()) >= 5 for k in long if k > at)]
        if len(full) >= 2 and len(full) >= 0.6 * len(names):
            return {k: [{"name": names[x], "covers": "", "descriptors": {b: _text(cells[k, x].get(b), join) for b in BANDS}}
                        for x in full] for k in long if k > at}
    return None


def _text(words: list[dict] | None, join) -> str:
    return join([w | {"text": "•"} if w["text"] in ("\uf0b7", "\uf0a7") else w for w in words]) if words else ""


def _name(words: list[dict], join) -> str:
    """A criterion's name: a word broken at the end of a narrow cell is whole again ('Kommunika-' 'tion')."""
    size = max((w["h"] for w in words), default=0)
    words = [dict(w, page=0) for w in words if not (w["text"].isdigit() and w["h"] < 0.75 * size)]  # a raised footnote number
    name = re.sub(r"(?<=[a-zäöüß])-(?=[a-zäöüß])", "", join(words))
    # a long word broken without a hyphen: 'Kommunikationsko' / 'mpetenz'
    return re.sub(r"^(\w{14,}) (?!(?:and|of|und|et|de|di)\b)([a-zäöüß]{4,})$", r"\1\2", name)
