"""Read uploaded documents (marking schemes, expectations, curricula) as text.

Keeps page numbers, so references can always point to "page 12" of the
original. Photos/scans of documents are read with the vision model.
"""

import os
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from . import vault

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOC_TYPES = {".pdf", ".docx", ".pptx", ".txt", ".md", ".jpg", ".jpeg", ".png", ".heic", ".webp"}


# printed text on a page with figures: with this much text the page is mainly text – the computer's own recognition
# is enough; with less (a climate chart, a map with labels) the AI still describes the picture
TEXT_PAGE = 1200


def decode_any(raw: bytes) -> tuple[str, bool]:
    """(text, sure) of a text or CSV file whatever program wrote it. Excel and older Windows programs save 'ANSI'
    (Windows-1252) or UTF-16, not UTF-8 – read as UTF-8, 'Müller' silently became 'M�ller' (#28). Which old code page a
    file has cannot be told from its bytes: then the Western one is taken and sure is False."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), True
    if raw[1:200:2].count(0) > len(raw[1:200:2]) * .6:  # UTF-16 without its mark: every second byte is empty
        return raw.decode("utf-16-le", errors="replace"), True
    try:
        return raw.decode("utf-8-sig"), True
    except UnicodeDecodeError:
        text = raw.decode("utf-8-sig", errors="replace")
        good = sum(c > "\x7f" and c != "\ufffd" for c in text)
        # mostly right as UTF-8: a damaged letter or two, the others must not suffer for it
        return (text if good > text.count("\ufffd") else raw.decode("cp1252", errors="replace")), False


def read_any_text(path) -> str:
    return decode_any(vault.read_bytes(path))[0]


def extract(path: Path, ocr=None, figures=None, printed: bool = True) -> list[dict]:
    """Returns [{"page": 1, "text": "..."}]. `ocr(path)` reads images (optional).
    `figures(image_bytes) -> str` (optional) describes pictures, diagrams and maps inside documents and scanned
    PDF pages – appended as [Abbildung …] so the AI can use them when checking answers.
    printed=True: scanned pages and photos are first read by the computer's own text recognition (printocr – a page
    in about a second); only what does not look like printed text goes to the AI. False for handwritten notes."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        pages = _pdf(path)
        for pg in pages:
            if len(pg["text"].strip()) >= 200:  # the PDF has a text layer
                continue
            png = _pdf_page_png(path, pg["page"] - 1) if (printed or figures) else None
            t = _printed(png, TEXT_PAGE if figures else 40) if printed else ""
            if t:
                pg["text"] = (pg["text"] + "\n" + t).strip()
            elif figures:  # a scanned or picture page: let the AI read and describe it
                pg["text"] = (pg["text"] + "\n" + figures(png)).strip()
        return clean(pages)
    if ext == ".docx":
        text = _docx(path)
        figs = [f"[Abbildung {i}: {figures(img)}]" for i, img in enumerate(_docx_images(path), 1)] if figures else []
        # pages as Word shows them (LibreOffice lays the file out), so "page 3" in a reference is page 3 of the
        # teacher's document; the text stays the Word file's own. Without LibreOffice: one page, as before.
        parts = _word_pages(path, text)
        pages = [{"page": i, "text": t} for i, t in enumerate(parts, 1)]
        if figs:
            pages[-1]["text"] = (pages[-1]["text"] + "\n" + "\n".join(figs)).strip()
        return pages
    if ext == ".pptx":
        # slides: laid out by LibreOffice as a PDF – the slide text taken over, pictures and diagrams on a slide
        # with little text described by the AI; without LibreOffice the slide text from the file itself
        slides = _pptx(path)  # the text from the file itself: clean (a PDF tears letter-spaced titles apart)
        if not figures:
            return slides
        pdf = _office_pdf(path)
        if pdf:
            try:
                if len(_pdf(pdf)) == len(slides):  # the slide as shown – the AI describes pictures and charts on it
                    for i, sl in enumerate(slides):
                        if sl.get("visual") or len(sl["text"]) < 200:
                            sl["text"] = (sl["text"] + "\n" + f"[Abbildung: {figures(_pdf_page_png(pdf, i))}]").strip()
                    return [{"page": sl["page"], "text": sl["text"]} for sl in slides]
            finally:
                pdf.unlink(missing_ok=True)
        for i, img in enumerate(_pptx_images(path), 1):  # no layout: the pictures in the file, after the slides
            slides[-1]["text"] += f"\n[Abbildung {i}: {figures(img)}]"
        return [{"page": sl["page"], "text": sl["text"]} for sl in slides]
    if ext in (".txt", ".md"):
        return [{"page": 1, "text": clean(read_any_text(path))}]
    if ocr:
        if printed:
            from .transcribe import normalise_photo
            t = _printed(normalise_photo(path), TEXT_PAGE if figures else 40)
            if t:
                return [{"page": 1, "text": t}]
        return [{"page": 1, "text": ocr(path)}]
    raise ValueError(f"unsupported document type: {ext}")


def _office_pdf(path: Path) -> Path | None:
    """A Word or PowerPoint file as a PDF laid out by LibreOffice (temporary file) – None without LibreOffice."""
    import shutil
    import tempfile
    from . import export
    if not export.office():
        return None
    from . import library
    tmp = Path(tempfile.mkdtemp(prefix="penpal-doc-", dir=library.plain_temp_dir()))
    src = tmp / ("doc" + path.suffix.lower())
    src.write_bytes(vault.read_bytes(path))
    pdf = export.to_pdfs([src], tmp, timeout=180).get(src)
    if not pdf:
        shutil.rmtree(tmp, ignore_errors=True)
        return None
    fd, keep = tempfile.mkstemp(suffix=".pdf", prefix="penpal-doc-", dir=library.plain_temp_dir())
    os.close(fd)
    keep = Path(keep)
    keep.write_bytes(pdf.read_bytes())
    shutil.rmtree(tmp, ignore_errors=True)
    return keep


def _word_pages(path: Path, text: str) -> list[str]:
    """The Word text split where Word's pages begin – [text] when the layout is not available."""
    pdf = _office_pdf(path)
    if not pdf:
        return [text]
    try:
        page_texts = [pg["text"] for pg in _pdf(pdf)]
    finally:
        pdf.unlink(missing_ok=True)
    if len(page_texts) < 2:
        return [text]
    from .typed import split_at_pages
    parts = split_at_pages(text, page_texts)
    return parts if any(p.strip() for p in parts) else [text]


A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _pptx(path: Path) -> list[dict]:
    """Slide texts straight from the file (no layout): one page per slide, in slide order."""
    out = []
    with zipfile.ZipFile(io.BytesIO(vault.read_bytes(path))) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                       key=lambda n: int(re.findall(r"\d+", n)[-1]))
        for i, name in enumerate(names, 1):
            root = ET.fromstring(z.read(name))
            paras = []
            for para in root.iter(A + "p"):
                t = "".join(r.text or "" for r in para.iter(A + "t")).strip()
                if t:
                    paras.append(t)
            visual = any(el.tag.endswith(("}pic", "}graphicFrame")) for el in root.iter())  # picture, chart, table
            out.append({"page": i, "text": "\n".join(paras), "visual": visual})
    return out or [{"page": 1, "text": "", "visual": False}]


def _pptx_images(path: Path, limit: int = 8) -> list[bytes]:
    from PIL import Image
    out = []
    with zipfile.ZipFile(io.BytesIO(vault.read_bytes(path))) as z:
        for name in sorted(n for n in z.namelist() if n.startswith("ppt/media/")):
            data = z.read(name)
            try:
                with Image.open(io.BytesIO(data)) as im:
                    if min(im.size) < 180 or len(data) < 12_000:
                        continue
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, "JPEG", quality=88)
                    out.append(buf.getvalue())
            except Exception:  # noqa: BLE001 – formats Pillow cannot open
                continue
            if len(out) >= limit:
                break
    return out


def _printed(jpeg: bytes, min_chars: int) -> str:
    """The page read by the computer's own recognition – '' if there is none or it is not clearly printed text."""
    from . import printocr
    t = printocr.read(jpeg)
    return t if printocr.is_print(t, min_chars) else ""


def _pdf(path: Path) -> list[dict]:
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(vault.read_bytes(path))
    pages = []
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            tp = page.get_textpage()
            pages.append({"page": i + 1, "text": tp.get_text_range()})
            tp.close()
            page.close()
    finally:
        pdf.close()
    return pages


import threading

_PDFIUM = threading.Lock()  # pdfium is not thread-safe: two pages drawn at once (window + background) can fail


def _pdf_page_png(path: Path, index: int, scale: float = 2) -> bytes:
    import io
    import pypdfium2 as pdfium
    data = vault.read_bytes(path)
    with _PDFIUM:
        pdf = pdfium.PdfDocument(data)
        try:
            img = pdf[index].render(scale=scale).to_pil()
        finally:
            pdf.close()
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _docx_images(path: Path, limit: int = 8) -> list[bytes]:
    """Pictures embedded in a Word file (diagrams, maps, photos) – small icons and decorations are skipped."""
    import io
    from PIL import Image
    out = []
    with zipfile.ZipFile(io.BytesIO(vault.read_bytes(path))) as z:
        for name in sorted(n for n in z.namelist() if n.startswith("word/media/")):
            data = z.read(name)
            try:
                with Image.open(io.BytesIO(data)) as im:
                    if min(im.size) < 180 or len(data) < 12_000:
                        continue
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, "JPEG", quality=88)
                    out.append(buf.getvalue())
            except Exception:
                continue  # formats Pillow cannot open (e.g. EMF)
            if len(out) >= limit:
                break
    return out


def _word_blocks(el):
    """What stands directly in a Word element – form fields (content controls) opened, unless they still show their prompt."""
    for c in el:
        if c.tag == W + "sdt":
            prompt = c.find(f"{W}sdtPr/{W}showingPlcHdr")
            shown = prompt is not None and prompt.get(W + "val", "1") not in ("0", "false", "off")
            if not shown and (content := c.find(W + "sdtContent")) is not None:
                yield from _word_blocks(content)
        else:
            yield c


WORD_SIGNS = {W + "tab": "\t", W + "ptab": "\t", W + "br": "\n", W + "cr": "\n", W + "noBreakHyphen": "-"}
# a paragraph's settings (its tab stops are no tabs) and the second copy of a text box kept for old Word versions
WORD_NO_TEXT = {W + "pPr", W + "rPr", "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}


def _word_choice(field) -> str:
    """What is chosen in an old dropdown field (w:ddList): only its number is stored next to the entries."""
    entries = [e.get(W + "val", "") for e in field.findall(W + "listEntry")]
    chosen = next((e.get(W + "val", "0") for k in ("result", "default") if (e := field.find(W + k)) is not None), "0")
    return entries[int(chosen)] if chosen.isdigit() and int(chosen) < len(entries) else ""


def _word_text(el) -> str:
    """The text in a paragraph, with its line breaks and tabs: words on two lines are never glued together (#235)."""
    out = ""
    for c in _word_blocks(el):
        if c.tag == W + "t":
            out += c.text or ""
        elif c.tag == W + "txbxContent":  # a text box: lines of their own, before and after the text around it
            out += "\n" + "\n".join(_word_lines(c)) + "\n"
        elif c.tag == W + "ddList":
            out += _word_choice(c)
        elif c.tag not in WORD_NO_TEXT:
            out += WORD_SIGNS.get(c.tag) or _word_text(c)
    return out


def _word_lines(el) -> list[str]:
    """The paragraphs and table rows of a document or a text box."""
    lines: list[str] = []
    for c in _word_blocks(el):
        if c.tag == W + "p":
            lines.append(_word_text(c))
        elif c.tag == W + "tbl":
            for tr in c.iter(W + "tr"):
                # keep paragraphs inside a cell on their own lines (expectation lists live there)
                cells = ["\n".join(t for t in (_word_text(p).strip() for p in _word_blocks(tc) if p.tag == W + "p") if t)
                         for tc in _word_blocks(tr) if tc.tag == W + "tc"]
                lines.append(" | ".join(t for t in cells if t))
    return lines


def _docx(path: Path) -> str:
    """Paragraphs and table rows in reading order (tables as ' | ' separated lines)."""
    with zipfile.ZipFile(io.BytesIO(vault.read_bytes(path))) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    return "\n".join(_word_lines(root.find(W + "body")))


def clean(x):
    """Text without control characters – Word and Excel files cannot hold them, one stops the whole output (#238).
    A word divided at the line end stays divided (pdfium sets one character for hyphen and line end), page breaks and
    other line ends become plain ones. Also for everything in a list or dict."""
    if isinstance(x, dict):
        return {clean(k): clean(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return type(x)(map(clean, x))
    if not isinstance(x, str):
        return x
    x = re.sub("[\x02\ufffe](?:\r?\n)?", "-\n", x)
    x = re.sub("\r\n|[\r\x0b\x0c\x1c-\x1e\x85\u2028\u2029]", "\n", x)
    return re.sub("[\x00-\x08\x0e-\x1f\x7f\ud800-\udfff\uffff]", "", x)


_UNSEEN = "\u00ad\ufffe\uffff\u200b\u200c\u200d\u2060\ufeff"
_QUOTES = "„“”\"'‚‘’«»"


def normalise(s: str) -> str:
    """For checking quotes: ignore hyphenation, line breaks, quotes style, case."""
    # invisible hyphenation / zero-width characters some PDFs contain ("Brüder\ufffelichkeit")
    s = re.sub(f"[{_UNSEEN}]", "", s)
    s = s.replace("-\n", "").replace("\ufb01", "fi").replace("\ufb02", "fl")
    s = re.sub(f"[{_QUOTES}]", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def find_quote(pages: list[dict], quote: str, min_len: int = 12) -> int | None:
    """Page number where `quote` appears (fuzzy on whitespace/hyphens), else None.

    This is the guard against invented curriculum references: anything the AI
    claims to quote must literally exist in the uploaded document.
    """
    q = normalise(quote)
    if len(q) < min_len:
        return None
    for p in pages:
        if q in normalise(p["text"]):
            return p["page"]
    return None


def quote_in_text(text: str, quote: str, min_len: int = 6) -> bool:
    """Same guard for evidence quotes taken from a pupil's text."""
    q = normalise(quote).strip(" .…")
    return len(q) >= min_len and q in normalise(text)


def quote_patterns(quote: str, name: str = "") -> list[re.Pattern]:
    """To find the place of a quote that quote_in_text accepts – as whole words, also across a line end or in a word
    divided there: as quoted, then without its quotation marks and the full stop at its end. name: the regex a hidden name (▇▇▇) stands for."""
    def pattern(q, between):
        same = {"fi": f"(?:f{between}i|ﬁ)", "fl": f"(?:f{between}l|ﬂ)"}
        parts = [r"\s+" if x.isspace() else f"(?:{name})" if name and x[0] == "▇" else f"[{_QUOTES}]" if x in _QUOTES else same.get(x.lower()) or re.escape(x)
                 for x in re.findall(r"\s+|fi|fl|▇+|.", q, re.I)]
        return re.compile(r"(?<!\w)" + between.join(parts) + r"(?!\w)", re.I)
    exact = re.sub(f"-\n|[{_UNSEEN}]", "", quote).strip()
    loose = normalise(quote).strip(" .…")
    return [pattern(q, f"(?:-\n|[{more}])*") for q, more in ((exact, _UNSEEN), (loose, _UNSEEN + _QUOTES)) if q]


# Headings that open the part of a curriculum for one year group: "S3 Humanwissenschaften", "S1 geografisches Thema",
# "S4: History", "Jahrgangsstufe 7/8", "E-Phase", "Q1" … (at the start of a line)
_YEAR_HEAD = re.compile(
    r"(?m)^\s*(?:(S\s?[1-7])\s*:?\s*(?=Humanwiss|Human Sciences|[Gg]eogra|[Hh]istor|Projekt|Project|Thema|Theme|Topic)"
    r"|(?:Jahrgangsstufen?|Jahrgang|Klassenstufe|Year|Grade)\s+(\d{1,2}(?:\s*[/–-]\s*\d{1,2})?)"
    r"|(E-?Phase|E[12](?![.\d])|Q[1-4](?![.\d])|Q-?Phase)\b"  # not competence codes like 'E1.2'
    r"|((?:1[0-3]|[1-9])(?:\s*[–-]\s*(?:1[0-3]|[1-9]))?)(?=\s+\d{1,2}\.\d{1,2}\s+[A-ZÄÖÜ]))")  # Hamburg tables: '7–9 1.2 Stoff- und …'


# a numbered chapter heading ("5. Bewertung", "6 Annexes") starts a part that is not tied to one year group
_CHAPTER = re.compile(r"(?m)^\s*\d{1,2}\.(?:\d{1,2}\.?)?\s+[A-ZÄÖÜ][^\n]{2,60}$")


def year_marks(pages: list[dict]) -> list[tuple[int, int, str]]:
    """(page, position, year label) of every year-group heading – and '' where a new numbered chapter
    begins – in reading order."""
    out = []
    for p in pages:
        text = p.get("text") or ""
        found = [(m.start(), "") for m in _CHAPTER.finditer(text)]
        for m in _YEAR_HEAD.finditer(text):
            line_end = text.find("\n", m.start())
            line = text[m.start():line_end if line_end >= 0 else None].strip()
            if m.group(2) and len(line) > 40:  # 'Jahrgangsstufen 5 und 6 (NWT) bereits …' – a sentence, not a heading
                continue
            lab = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or "").replace(" ", "")
            if m.group(2) or m.group(4):
                lab = lab.replace("-", "–")  # '7-9' and '7–9' are the same year groups
            if m.group(2) or m.group(4):
                lab = "Jg. " + lab
            found.append((m.start(), lab))
        out += [(p["page"], pos, lab) for pos, lab in sorted(found)]
    return out


def year_of(pages: list[dict], marks: list[tuple[int, int, str]], quote: str, page: int) -> str:
    """The year group an entry belongs to: the last year heading before its quote ('' = all years / general)."""
    txt = next((p.get("text") or "" for p in pages if p["page"] == page), "")
    words = (quote or "").split()[:6]
    m = re.search(r"\s+".join(map(re.escape, words)), txt, re.I) if words else None
    pos = m.start() if m else 0
    before = [m for m in marks if m[0] < page or (m[0] == page and m[1] <= pos + 5)]
    if not before:
        return ""
    last = before[-1]
    return last[2] if page - last[0] <= 6 else ""  # far away: the heading belonged to an earlier part


def word_re(s: str, flags: int = 0):
    """Matches s as a whole word (not inside another word; works with umlauts)."""
    return re.compile(rf"(?<!\w){re.escape(s)}(?!\w)", flags)


def chunks(pages: list[dict], max_chars: int = 9000) -> list[dict]:
    """Groups pages into pieces small enough for the model, remembering page ranges."""
    out, cur, start, prev = [], "", None, None
    for p in pages:
        t = p["text"].strip()
        if not t:
            continue
        block = f"\n[[page {p['page']}]]\n{t}"
        if cur and len(cur) + len(block) > max_chars:
            out.append({"from": start, "to": prev, "text": cur})
            cur, start = "", None
        if start is None:
            start = p["page"]
        cur += block
        prev = p["page"]
    if cur:
        out.append({"from": start, "to": prev, "text": cur})
    return out
