"""Attainment-descriptor tables read from a syllabus PDF (#110): the bands A–FX as rows, one or more criteria as
columns. Read word by word with the position on the page – no AI, so the wording stays exactly as printed.

Two layouts occur in the European Schools syllabuses and both are found:
- one table per criterion (Human Sciences S1–S3: "Assessment objective 1: …" above its own A–FX rows),
- all criteria side by side in one table (History S4–S5: four assessment objectives as columns).

Tables with drawn lines are also read along those lines (ruled_tables); where the two differ, the lines win.

find(pdf_bytes) → [{"page": 8, "criteria": [{"name": "…", "covers": "…", "descriptors": {"A": "…", …}}]}]
A table of one cycle only (languages) also says which: "cycle": 1, 2 or 3.
Nothing found → []: the caller tells the teacher."""
from __future__ import annotations

import re
from collections import Counter

from . import ruled_tables

BANDS = ("A", "B", "C", "D", "E", "F", "FX")
_MARGIN = 0.04    # the very edge of a page: nothing of a table sits there
# the foot of a European Schools document: its reference ('2016-09-D-21-en-3', 'Ref.: …') and the page count ('8/23')
_FOOT = re.compile(r"(?:(?:Ref\.?:?)?\d{4}-\d{2}-D-\d+(?:-[a-z]{2}(?:-\d+)?)?(?:_\w+)?)?(?:\d{1,3}/\d{1,3})?"
                   r"|Page\d+of\d+|Seite\d+von\d+")  # matched without spaces: '2022-1' '1-D-32-en-2' '52/88' 


def _words(pdf_bytes: bytes) -> list[list[dict]]:
    """Per page: words with x0, x1, y (from the top), h, text."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(pdf_bytes)
    pages = []
    try:
        for page in pdf:
            _, height = page.get_size()
            tp, turn = page.get_textpage(), ruled_tables.turned(page)
            words, cur = [], None
            for i in range(tp.count_chars()):
                ch = tp.get_text_range(i, 1).replace("\ufffe", "-")  # pdfium's mark for a hyphen at a line end
                x0, bottom, x1, top = turn(tp.get_charbox(i))
                _, lb, _, lt = turn(tp.get_charbox(i, loose=True))  # font box: the same for ’ , . and letters
                y = height - lb
                if cur and ch == " ":
                    cur["whole"] = True  # a blank follows, also at a line end: the word is not broken there
                if not ch.strip() or ch in "\r\n" or x1 <= x0:
                    cur = None
                    continue
                if cur and abs(cur["y"] - y) < 2.5 and -3 <= x0 - cur["x1"] < 2.6:
                    cur["text"] += ch
                    cur["x1"] = x1
                    continue
                cur = {"x0": x0, "x1": x1, "y": y, "h": top - bottom, "text": ch}
                words.append(cur)
            tp.close()
            lo, hi = height * _MARGIN, height * (1 - _MARGIN)
            # a line of the page foot (in the lower fifth) consists only of reference and page count
            foot_y = {ln[0]["y"] for ln in _lines(words)
                      if ln[0]["y"] > height * 0.8 and _FOOT.fullmatch("".join(w["text"] for w in ln))}
            foot = min(foot_y, default=hi)
            pages.append([dict(w, area=(lo, foot)) for w in words
                          if lo <= w["y"] <= hi and w["y"] < foot - 2.5])
            page.close()
    finally:
        pdf.close()
    return pages


def _lines(words: list[dict]) -> list[list[dict]]:
    out: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["y"]), w["x0"])):
        if out and abs(out[-1][0]["y"] - w["y"]) < 2.5:
            out[-1].append(w)
        else:
            out.append([w])
    for line in out:
        line.sort(key=lambda w: w["x0"])
    return out


_BULLETS = {"-", "–", "•", "·", "▪", "o", "\uf0b7", "\uf0a7"}
_RANGE = re.compile(r"(10|[0-9])(?:[.,]0)?\s*[-–]\s*(10|[0-9])(?:[.,][0-9])?")
_RANGE_BAND = {"9": "A", "8": "B", "7": "C", "6": "D", "5": "E", "3": "F", "0": "FX"}


def _band_letter(text: str) -> str | None:
    return text if text in BANDS else None


def _band_range(text: str) -> str | None:
    """'9-10', '9,0-10', '8-8.9', '3.0-4.9', '0-2,9' → the band it stands for (rows marked by marks, not letters)."""
    m = _RANGE.fullmatch(text)
    return _RANGE_BAND.get(m.group(1)) if m and m.group(1) != "10" else None


def _markers(pages: list[list[dict]], band_of=_band_letter) -> list[list[tuple]]:
    """Sequences A, B, C, D, E, F, FX at one x: each is a table. (page, y, x0, x1, band)"""
    found = [(p, w["y"], w["x0"], w["x1"], b) for p, ws in enumerate(pages) for w in ws if (b := band_of(w["text"]))]
    found.sort()
    tables, used = [], set()
    for start in found:
        if start[4] != "A" or start in used:
            continue
        seq, want = [start], 1
        for m in found:
            # one column on a page; on the next page the table may sit a little further left or right
            if (m[0], m[1]) <= (seq[-1][0], seq[-1][1]) or abs(m[2] - seq[-1][2]) > (15 if m[0] == seq[-1][0] else 45):
                continue
            if m[4] == BANDS[want]:
                seq.append(m)
                want += 1
                if want == len(BANDS):
                    break
            elif m[4] == "A":
                break
        if len(seq) == len(BANDS):
            tables.append(seq)
            used.update(seq)
    return tables


_CRIT = re.compile(r"(Assessment objective|Assessment criterion|Criterion|Beurteilungsziel|Bewertungskriterium|"
                   r"Bewertungsziel|Kompetenz|Kriterium|Critère|Objectif d'évaluation)\s*\d", re.I)
_SHORT_WORDS = {"a", "an", "and", "as", "at", "by", "for", "in", "is", "of", "on", "or", "the", "to", "with",
                "am", "auf", "aus", "bei", "das", "dem", "den", "der", "die", "ein", "im", "in", "ist", "mit", "und",
                "von", "zu", "zum", "zur", "au", "de", "des", "du", "en", "et", "la", "le", "les", "ou", "un"}


_GERMAN = re.compile(r"\b(?:und|oder|der|die|das|den|dem|des|eine?[rnms]?|mit|nicht|kann|zeigt|hat|bei|zu|von|im|für|sehr|durch|ist)\b", re.I)
_ENGLISH = re.compile(r"\b(?:and|or|the|an?|with|not|can|shows|has|of|to|for|very|is|by|on|from)\b", re.I)


def _unbroken(m) -> str:
    return m[0].replace(" ", "") if m[1].casefold() in ("nicht", "audio") else m[1] + m[2]


def _join(words: list[dict]) -> str:
    parts: list[str] = []
    prev_line: list[dict] = []
    # page by page: a cell may run on to the next page
    by_page = [_lines([w for w in words if w.get("page", 0) == p]) for p in sorted({w.get("page", 0) for w in words})]
    for line in [ln for lines in by_page for ln in lines]:
        t = " ".join(w["text"] for w in line)
        # a word too long for a narrow column, broken without a hyphen: 'wissenschaftspropädeuti' / 'sche'
        first = t.split(" ")[0]
        if parts and len(prev_line) == 1 and len(prev_line[0]["text"]) >= 12 and not prev_line[0].get("whole") and first[:1].islower() \
                and len(first.rstrip(".,;:")) <= 4 and first.rstrip(".,;:") not in _SHORT_WORDS:
            parts[-1] += t
        else:
            parts.append(t)
        prev_line = line
    text = " ".join(parts)
    if len(_GERMAN.findall(text)) > len(_ENGLISH.findall(text)):  # 'Versuchs-' / 'aufbau': German writes no hyphen before a small letter
        text = re.sub(r"(\w*[a-zäöüß])- (?!(?:und|oder|bzw|sowie|als|wie|noch|bis)\b)([a-zäöüß])", _unbroken, text)
    # "well-" + "structured" at a line end is one word; "Auswertungs- und Diskussions…" keeps its space
    text = re.sub(r"(\w)- (?!(?:und|oder|bzw|sowie|and|or|et|ou)\b)(\w)", r"\1-\2", text)
    return re.sub(r"\s+", " ", text).strip()


def _columns(words: list[dict]) -> list[float]:
    """Left edges where many lines (or line segments after a wide gap) start."""
    starts = Counter()
    for line in _lines(words):
        prev = None
        for w in line:
            if w["text"] in _BULLETS:  # a bullet belongs to the text after it
                continue
            if prev is None or w["x0"] - prev > 25:  # a line start, or a new cell after a wide gap
                starts[round(w["x0"] / 3) * 3] += 1
            prev = w["x1"]
    cols: list[float] = []
    for x, n in sorted(starts.items()):
        if n < 3:
            continue
        if cols and x - cols[-1] < 12:
            continue
        cols.append(x)
    return cols


def _table(pages: list[list[dict]], seq: list[tuple], end: tuple | None) -> dict | None:
    """One table: the rows between its band markers, cut into columns; criteria = the columns with long texts."""
    pos = lambda p, y: p * 10000 + y  # noqa: E731 – one vertical axis over the pages
    last = end[0] if end else seq[-1][0] + 1
    # the table may sit further left or right on each page – with its letters (History S6–S7), without them
    # (Geography S4–S5) or without its left columns (languages: the mark and band columns only on the first page).
    # Each page is shifted so that most of its column edges meet those of the first page; the letters decide only
    # where the edges say nothing
    ref_x, shift, words, ref_cols = seq[0][2], 0.0, [], None
    gx0 = max(m[3] for m in seq if m[0] == seq[0][0])
    for p in range(seq[0][0], min(last, len(pages) - 1) + 1):
        here = [m for m in seq if m[0] == p]
        by_letter = ref_x - here[0][2] if here else shift
        gx = max(m[3] for m in here) if here else None
        page_words = pages[p] if gx is None else [w for w in pages[p] if w["x0"] > gx + 2]
        cols_p = _columns(page_words)
        if ref_cols is None:
            ref_cols, shift = cols_p, 0.0
        else:
            best, hits = by_letter, 0
            for cand in {round(rc - c) for rc in ref_cols for c in cols_p}:
                n = sum(any(abs(c + cand - rc) <= 6 for rc in ref_cols) for c in cols_p)
                if n > hits or n == hits and abs(cand - by_letter) < abs(best - by_letter):
                    best, hits = cand, n
            shift = best if hits >= 2 else by_letter
        if gx is None:  # a page without a letter: everything right of the first page's letter column
            page_words = [w for w in pages[p] if w["x0"] + shift > gx0 + 2]
        words += [dict(w, page=p, pos=pos(p, w["y"]), x0=w["x0"] + shift, x1=w["x1"] + shift) for w in page_words]
    lines = sorted({w["pos"] for w in words})

    def gap(a, b, hi=None):
        """Over a page break: when the next row's marker is the first thing on the new page, the row before ended
        with the page – the break is the border; otherwise the cell runs on to the next page – no gap at all."""
        if int(a // 10000) == int(b // 10000):
            return b - a
        return 1000 if b == hi else 0

    def split(lo, hi):  # the widest gap between the text lines of two neighbouring rows
        inner = [lo] + [x for x in lines if lo < x < hi] + [hi]
        g = max(range(1, len(inner)), key=lambda i: gap(inner[i - 1], inner[i], hi))
        return (inner[g - 1] + inner[g]) / 2
    marks = [pos(m[0], m[1]) for m in seq]
    # where each letter stands on the first line of its row (Geography S4–S5), the row starts at its letter;
    # where it stands in the middle of the row (History), the rows part at the widest gap between two letters
    steps = sorted(b - a for a, b in zip(lines, lines[1:]) if 0 < b - a < 40)
    step = steps[len(steps) // 2] if steps else 12

    def opens_row(mk):  # a line on the letter's height with more space above it than between two lines of text
        here = [x for x in lines if abs(x - mk) < 3]
        before = [x for x in lines if x < mk - 3 and int(x // 10000) == int(mk // 10000)]
        return bool(here) and (not before or here[0] - before[-1] > 1.6 * step)
    on_top = sum(opens_row(mk) for mk in marks)
    if on_top >= len(marks) - 1:
        top = marks[0] - 3
        edges = [top] + [mk - 3 for mk in marks[1:]]
    else:
        above = [x for x in lines if marks[0] - 90 < x < marks[0]]
        top = split(above[0] - 1, marks[0]) if above else marks[0] - 3
        edges = [top] + [split(a, b) for a, b in zip(marks, marks[1:])]
    # the last row ends where the text stops for a while (a heading or the next table follows)
    tail = [x for x in lines if x > marks[-1]]
    bottom = marks[-1] + 3
    for x in tail:
        if gap(bottom, x) > 26 or int(x // 10000) != int(bottom // 10000):
            break
        bottom = x
    edges.append(bottom + 1)
    rows: dict[str, list[dict]] = {m[4]: [w for w in words if edges[i] <= w["pos"] < edges[i + 1]]
                                   for i, m in enumerate(seq)}
    every = [w for ws in rows.values() for w in ws]
    cols = _merge_indents(_columns(every), every)
    if not cols:
        return None

    def start_col(x):
        return max((i for i, c in enumerate(cols) if x >= c - 3), default=None)  # None: left of every column
    def col_of(w):
        return start_col(w["x0"])
    cells: dict[int, dict[str, str]] = {}
    for band, ws in rows.items():
        by: dict[int, list[dict]] = {}
        for w in ws:
            if col_of(w) is not None:
                by.setdefault(col_of(w), []).append(w)
        for i, cw in by.items():
            # one cell over a page break: the words of each page in reading order
            cw.sort(key=lambda w: (w["page"], round(w["y"]), w["x0"]))
            cells.setdefault(i, {})[band] = " ".join(_join([w for w in cw if w["page"] == p])
                                                     for p in dict.fromkeys(w["page"] for w in cw)).strip()
    # descriptor columns: long texts in most bands (the mark and the performance word are short)
    desc = [i for i, by in sorted(cells.items())
            if sum(len(t) >= 25 for t in by.values()) >= 5]
    if not desc:
        return None
    # the head of each criterion: the lines above band A on that page, in its column
    first = seq[0]
    top_y = top - first[0] * 10000  # above the first row's text (it may start above its letter)
    above = sorted((w for w in pages[first[0]] if w["y"] < top_y), key=lambda w: w["y"])
    head_lines = _lines(above)
    keep: list[list[dict]] = []
    for line in reversed(head_lines):  # upwards until a wide gap – a narrower one once the criterion's name is in
        named = any(_CRIT.search(" ".join(w["text"] for w in ln)) for ln in keep)
        if keep and keep[-1][0]["y"] - line[0]["y"] > (17 if named else 30):
            break
        keep.append(line)
    head = [w for line in keep for w in line]
    criteria = []
    for k, i in enumerate(desc):
        lo = cols[i] - 15
        hi = cols[desc[k + 1]] - 15 if k + 1 < len(desc) else 1e9
        hw = [w for w in head if lo <= w["x0"] < hi]
        lines = [" ".join(w["text"] for w in line) for line in _lines(hw)]
        # a heading or note above the table may reach into the head: start at the criterion's own name
        flat = " ".join(lines)
        m = _CRIT.search(flat)
        if m and m.start():
            cut = flat[m.start():]
            lines = [cut]
        # the name: the head's first lines, up to what the pupils should be able to do (a sentence or bullets)
        n = next((j for j, ln in enumerate(lines) if j and re.match(r"[-•·]|Students|Pupils|Schüler|Les élèves", ln)),
                 min(len(lines), 4))
        name = re.sub(r"\s+([:,])", r"\1", " ".join(lines[:n]))
        # the section title above the table ('5.1. Attainment descriptors') is no part of a criterion's name
        name = re.sub(r"^[\d.\s]*(?:Attainment\s+)?(?:descriptors|Leistungsdeskriptoren|Descripteurs\s+de\s+\w+)\s*",
                      "", name, flags=re.I).strip()
        name = re.sub(r"[.…_\s]*(?:[.…_]\s*){4,}", " ", name).strip()  # dots to fill in ('Candidate: ……')
        # a table running over several pages repeats its head on each: that is no part of any cell
        rep = re.compile(r"\s*" + r"\s*".join(re.escape(ch) for ch in re.sub(r"\s+", "", name)) + r"\s*") if name else None
        criteria.append({"name": name, "covers": " ".join(lines[n:]).strip(),
                         "descriptors": {b: (rep.sub(" ", cells[i].get(b, "")).strip() if rep else cells[i].get(b, ""))
                                         for b in BANDS}})
    if len(criteria) == 1:  # one column whose cells hold the criteria as sub-headings (Geography S4–S5)
        sub = _by_subheadings({b: [w for w in ws if col_of(w) == desc[0]] for b, ws in rows.items()})
        if sub:
            criteria = sub
    return {"page": first[0] + 1, "top": top_y, "criteria": criteria}


def _merge_indents(cols: list[float], words: list[dict]) -> list[float]:
    """Indented bullets and their run-on lines start further right but never share a line with the text they belong
    to: one column. Real columns stand side by side on the same lines."""
    out = list(cols)

    def starts(ln):  # the columns where the pieces of a line begin
        found, prev = set(), None
        for w in ln:
            if w["text"] in _BULLETS:
                continue
            if prev is None or w["x0"] - prev > 25 or (w["x0"] - prev > 4 and any(prev < c - 3 <= w["x0"] for c in out)):
                found.add(max((i for i, c in enumerate(out) if w["x0"] >= c - 3), default=-1))
            prev = w["x1"]
        return found
    lines = _lines(words)
    i = 1
    while i < len(out):
        together = sum(1 for ln in lines if {i - 1, i} <= starts(ln))
        alone = [sum(1 for ln in lines if k in starts(ln)) for k in (i - 1, i)]
        if min(alone) and together < 0.15 * min(alone):
            del out[i]
        else:
            i += 1
    return out


def _by_subheadings(rows: dict[str, list[dict]]) -> list[dict] | None:
    """Criteria as headings inside every cell ('Geographical Competence', 'Competence in skills'): a short line,
    no bullet, that stands in (almost) every band – the text below it up to the next one is that criterion's."""
    # page by page: a cell may run on to the next page
    lines = {b: [ln for p in sorted({w["page"] for w in ws}) for ln in _lines([w for w in ws if w["page"] == p])]
             for b, ws in rows.items()}
    text = lambda ln: " ".join(w["text"] for w in ln)  # noqa: E731
    left = {b: min((ln[0]["x0"] for ln in ls), default=0) for b, ls in lines.items()}
    # a heading starts at the left edge of the cell; bullets and run-on lines are indented
    count: Counter = Counter(t for b in lines for t in {text(ln) for ln in lines[b] if ln[0]["x0"] <= left[b] + 5})
    heads = [t for t, n in count.items() if n >= len(BANDS) - 1 and len(t) <= 60 and not re.match(r"[-•·–]", t)
             and not t.endswith((":", ".")) and not t[:1].islower()]
    if len(heads) < 2:
        return None
    order = [text(ln) for ln in lines["A"] if text(ln) in heads] or heads
    out = []
    for k, h in enumerate(order):
        desc = {}
        for b in BANDS:
            ls = [text(ln) for ln in lines.get(b, [])]
            if h not in ls:
                desc[b] = ""
                continue
            start = ls.index(h) + 1
            end = next((j for j in range(start, len(ls)) if ls[j] in order[k + 1:]), len(ls))
            desc[b] = _join([w for ln in lines[b][start:end] for w in ln])
        out.append({"name": h, "covers": "", "descriptors": desc})
    return out


READER = 3  # raise it when tables are read better: classes read by an older one are read again and the teacher is told (#292)


def find(pdf_bytes: bytes) -> list[dict]:
    pages = _words(pdf_bytes)
    seqs = _markers(pages)
    # rows marked by marks ('9-10' …) instead of letters (Geography S6–S7) – where no letter table is already
    spans = [(s[0][0] * 10000 + s[0][1], s[-1][0] * 10000 + s[-1][1]) for s in seqs]
    seqs += [s for s in _markers(pages, _band_range)
             if not any(a - 200 <= s[0][0] * 10000 + s[0][1] <= b + 200 for a, b in spans)]
    seqs.sort(key=lambda s: (s[0][0], s[0][1]))
    out = []
    for n, seq in enumerate(seqs):
        nxt = seqs[n + 1][0] if n + 1 < len(seqs) else None
        t = _table(pages, seq, nxt)
        if t:
            out.append(t)
    return _with_cycles(_along_lines(out, ruled_tables.read(pdf_bytes, pages, _join)), pages)


def _with_cycles(tables: list[dict], pages: list[list[dict]]) -> list[dict]:
    """One table per cycle, each under its own heading ('Competences – Cycle 1', 'Cycle 1 (S1-S3)'): the table says which."""
    tops = [t.pop("top", None) for t in tables]
    if any("cycle" in t for t in tables):  # already told by their columns; the others are for the exam
        return tables
    found = {}
    for i, (t, top) in enumerate(zip(tables, tops)):
        above = [" ".join(w["text"] for w in ln) for ln in _lines([w for w in pages[t["page"] - 1] if top and w["y"] < top])]
        names = " ".join(c["name"] for c in t["criteria"])
        if c := ruled_tables.cycle_of(names) or next((c for x in reversed(above) if (c := ruled_tables.cycle_of(x))), None):
            found[i] = c
    for i, c in found.items():
        if len(set(found.values())) > 1 or ruled_tables.cycle_of(" ".join(x["name"] for x in tables[i]["criteria"])):
            tables[i]["cycle"] = c
    return tables


def _along_lines(guessed: list[dict], ruled: list[dict]) -> list[dict]:
    """Tables with drawn lines are read along them (#133). Where both readings found one, the reading by distances stays (its
    headings part name and explanation, checked word for word) – unless the lines show that it is wrong."""
    out = list(guessed)
    for r in ruled:
        if r.pop("by_row", False):  # criteria as rows inside every band: distances alone cannot part them
            to = r.pop("to")
            out = [g for g in out if g in ruled or not r["page"] <= g["page"] <= to] + [r]
            continue
        same = next((g for g in out if g["page"] == r["page"]), None)
        if same is None:
            out.append(r)
        elif _misread(same["criteria"], r["criteria"]):
            out[out.index(same)] = r
    # beside tables read along their lines, one read by distances alone is often an example or a record sheet
    if any(t in ruled for t in out):
        out = [t if t in ruled or any(r["page"] == t["page"] for r in ruled) else t | {"doubtful": True} for t in out]
    return sorted(out, key=lambda t: (t["page"], t.get("cycle") or 0))


def _misread(guess: list[dict], ruled: list[dict]) -> bool:
    """Criteria side by side whose words fell into a neighbouring band or into the heading (the letter stands in the middle of
    its row) – or the one column of a table without criteria of its own, whose heading is no criterion's name."""
    if len(guess) != len(ruled):
        return False
    plain = lambda c: [re.sub(r"\W", "", t) for t in c["descriptors"].values()]  # noqa: E731
    if len(guess) == 1:
        if re.match(r"Assessment objective|Bewertungsbereich", guess[0]["name"]) and guess[0]["covers"] and plain(guess[0]) == plain(ruled[0]):
            return False  # the same words, and the head already parted into name and explanation
        return not _CRIT.search(guess[0]["name"])
    if not any(_CRIT.search(g["name"]) for g in guess) and all(r["name"] for r in ruled):
        return True  # a title above the table ran into the names of the criteria
    return any(plain(g) != plain(r) for g, r in zip(guess, ruled))
