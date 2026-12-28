"""Typed pupils' work (Word, text, a PDF with a text layer): the text is taken over exactly as written – no AI
reading, so the pupil's own spelling stays as it is. Each page gets a plain picture of its text, so thumbnails and
every view work as for a photographed page."""
import io
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import documents, transcribe, vault

TYPED_TYPES = {".docx", ".txt", ".md"}
WORK_TYPES = transcribe.SCAN_TYPES | TYPED_TYPES  # everything that can be a pupil's work
PAGE = (1240, 1754)  # A4 at 150 dpi
MARGIN, SIZE = 110, 30


def scanned_pdf(path: Path) -> bool:
    """A PDF without a text layer is a scan (photographed or copied pages); one with text was typed – unless at least half
    of its pages are pictures, with nothing on them or with text the copier recognised, which lies unseen under the
    picture (#233). A single page with a photo does not make an essay a scan."""
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(vault.read_bytes(path))
        text = "".join(pdf[i].get_textpage().get_text_range() for i in range(min(2, len(pdf))))
        return len(text.strip()) < 200 or sum(_is_picture(p) for p in pdf) * 2 >= len(pdf)
    except Exception:  # noqa: BLE001 – unreadable: treat as a scan, the AI reading copes with pictures
        return True


def _is_picture(page) -> bool:
    """A picture (or its strips) fills most of the page, and on it there is no text to be seen – or no more than a
    copier's stamp, next to more text that is invisible or lies under the picture."""
    import pypdfium2.raw as raw
    width, height = page.get_size()
    covered, texts, pictures = 0.0, [], []
    for n, obj in enumerate(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_TEXT], textpage=page.get_textpage())):
        if obj.type == raw.FPDF_PAGEOBJ_TEXT:
            texts.append((n, obj))
            continue
        left, bottom, right, top = box = _place(obj)
        covered += max(0, min(right, width) - max(left, 0)) * max(0, min(top, height) - max(bottom, 0)) / (width * height)
        pictures.append((n, box))
    if covered <= 0.7:
        return False
    seen = hidden = 0
    for n, obj in texts:
        left, bottom, right, top = _place(obj)
        x, y = (left + right) / 2, (bottom + top) / 2
        under = any(k > n and b[0] <= x <= b[2] and b[1] <= y <= b[3] for k, b in pictures)  # drawn later = on top
        chars = len("".join(obj.extract().split()))
        if under or raw.FPDFTextObj_GetTextRenderMode(obj) == raw.FPDF_TEXTRENDERMODE_INVISIBLE:
            hidden += chars
        else:
            seen += chars
    return seen == 0 or (seen < 60 and hidden > seen)


def _place(obj) -> tuple:
    """Where an object is on the page – also inside a form, which has its own coordinates."""
    box, form = obj.get_bounds(), obj.container
    while form:
        box, form = form.get_matrix().on_rect(*box), form.container
    return box


def is_typed(path: Path) -> bool:
    ext = path.suffix.lower()
    return ext in TYPED_TYPES or (ext == ".pdf" and not scanned_pdf(path))


def find(paths) -> list[Path]:
    """Typed documents among the chosen files and inside chosen folders (not in subfolders), sorted by name."""
    out: list[Path] = []
    for p in map(Path, paths):
        files = transcribe.in_folder(p) if p.is_dir() else [p]
        out += [f for f in files if f.is_file() and f.suffix.lower() in TYPED_TYPES | {".pdf"} and is_typed(f)]
    return out


def pages(path: Path) -> list[str]:
    """The text of each page (a Word or text file is one page)."""
    return [t for t in (p["text"].strip() for p in documents.extract(path, printed=False)) if t]  # the text as typed


def layout(files: list[Path]) -> dict[Path, list[tuple[str, bytes]]]:
    """Each document as its pages: [(text, picture)], the pages looking as in the original.
    Word: laid out by LibreOffice as Word shows it (same page breaks, fonts, tables) – the text stays exactly the
    Word file's text, split where the pages change. A typed PDF: its own pages. Without LibreOffice (and for text
    files) the text is set on as many plain pages as it needs – nothing is cut off.
    A file that cannot be read is left out (the caller says so)."""
    import tempfile
    from . import export
    out: dict[Path, list[tuple[str, bytes]]] = {}
    words = [f for f in files if f.suffix.lower() == ".docx"]
    with tempfile.TemporaryDirectory(prefix="penpal-typed-") as tmp:
        tmp = Path(tmp)
        copies = {}
        for i, f in enumerate(words):  # numbered copies: two "Aufsatz.docx" from different folders do not collide
            try:
                (tmp / f"{i}.docx").write_bytes(vault.read_bytes(f))
                copies[f] = tmp / f"{i}.docx"
            except OSError:  # no right to read it: left out below, the others go on (#235)
                pass
        pdfs = export.to_pdfs(list(copies.values()), tmp)
        for f in files:
            try:
                texts = pages(f)
                if not texts:
                    continue
                pdf = f if f.suffix.lower() == ".pdf" else pdfs.get(copies.get(f))
                out[f] = _as_laid_out(texts, pdf) if pdf else [(t, picture(t)) for t in _paginate("\n".join(texts))]
            except Exception as e:  # noqa: BLE001 – a damaged file: the others go on
                import logging
                logging.getLogger("penpal").warning("cannot read %s: %s", f, e)
    return out


def _as_laid_out(texts: list[str], pdf: Path) -> list[tuple[str, bytes]]:
    """The PDF's pages as pictures with the document's own text on them. A typed PDF has one text per page already;
    a Word file's one text is split at the places where the PDF's pages begin."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(vault.read_bytes(pdf))
    try:
        shots, page_texts = [], []
        for i in range(len(doc)):
            pg = doc[i]
            img = pg.render(scale=150 / 72).to_pil().convert("RGB")  # A4 at 150 dpi, as the plain pages
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=85)
            shots.append(buf.getvalue())
            tp = pg.get_textpage()
            page_texts.append(tp.get_text_range())
            tp.close()
            pg.close()
    finally:
        doc.close()
    if not shots:
        raise ValueError("no pages")
    if len(texts) == len(shots):  # a typed PDF: page by page already
        return list(zip(texts, shots))
    parts = split_at_pages(texts[0] if len(texts) == 1 else "\n".join(texts), page_texts)
    return list(zip(parts, shots))


def _squash(s: str) -> tuple[str, list[int]]:
    """The text without spaces, line breaks, hyphens and table bars – and where each kept character was.
    Word's text and the PDF's text differ exactly there (line ends, divided words, cell separators)."""
    keep, where = [], []
    for i, ch in enumerate(s):
        if ch.isspace() or ch in "-|\u00ad\ufffe\u200b":
            continue
        keep.append(ch)
        where.append(i)
    return "".join(keep), where


def split_at_pages(text: str, page_texts: list[str], anchor: int = 24) -> list[str]:
    """The text in as many parts as there are pages, cut where each page begins. A page whose start is not found
    (only a picture, or a header that is not in the text) keeps no text of its own – its text stays on the page
    before, so nothing is lost or doubled. Joined again, the parts are the text unchanged."""
    flat, where = _squash(text)
    cuts, pos = [0], 0
    for pt in page_texts[1:]:
        found = None
        for line in [ln for ln in pt.splitlines() if _squash(ln)[0]][:4]:  # a header or page number may come first
            key = _squash(line)[0][:anchor]
            if len(key) < 6:
                continue
            at = flat.find(key, pos)
            if at >= 0:
                found = at
                break
        if found is None:
            cuts.append(None)  # nothing new starts here
        else:
            pos = found
            cuts.append(where[found])
    cuts.append(len(text))
    for i in range(len(cuts) - 2, 0, -1):  # a page without a start of its own begins where the next one does
        if cuts[i] is None:
            cuts[i] = cuts[i + 1]
    return [text[a:b].strip("\n") for a, b in zip(cuts, cuts[1:])]


def _paginate(text: str) -> list[str]:
    """Without a layout: the text in parts that each fit one plain page – cut between paragraphs where possible,
    inside a very long paragraph between lines."""
    width, rows = _grid()
    parts, cur, used = [], [], 0
    for para in text.splitlines() or [""]:
        lines = textwrap.wrap(para, width) or [""]
        if used and used + len(lines) > rows:
            parts.append("\n".join(cur))
            cur, used = [], 0
        while len(lines) > rows:  # one paragraph longer than a page
            parts.append(" ".join(lines[:rows]))
            lines = lines[rows:]
            para = " ".join(lines)
        cur.append(para)
        used += len(lines)
    if cur:
        parts.append("\n".join(cur))
    return [p for p in parts if p.strip()] or [text]


def _grid() -> tuple[int, int]:
    """Characters per line and lines per plain page."""
    step = int(SIZE * 1.5)
    return int((PAGE[0] - 2 * MARGIN) / (SIZE * 0.52)), (PAGE[1] - 2 * MARGIN) // step + 1


def name_hint(path: Path) -> str:
    """'Lena_Schmidt-Aufsatz.docx' → 'Lena Schmidt Aufsatz' – for matching the class list when the text has no name."""
    return path.stem.replace("_", " ").replace("-", " ")


def picture(text: str) -> bytes:
    """A plain page with the text on it (as much as fits) – the page's picture in thumbnails and views."""
    from .photos import FONT
    try:
        font = ImageFont.truetype(str(FONT), SIZE)
    except OSError:
        font = ImageFont.load_default(SIZE)
    img = Image.new("RGB", PAGE, "white")
    d = ImageDraw.Draw(img)
    y, step = MARGIN, int(SIZE * 1.5)
    width = int((PAGE[0] - 2 * MARGIN) / (SIZE * 0.52))  # characters per line, roughly
    for para in text.splitlines() or [""]:
        for line in textwrap.wrap(para, width) or [""]:
            if y > PAGE[1] - MARGIN:
                break
            d.text((MARGIN, y), line, fill=(30, 30, 30), font=font)
            y += step
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()
