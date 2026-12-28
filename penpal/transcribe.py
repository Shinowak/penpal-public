"""Reading handwriting from photos – with a guard against endless repetition."""

import base64
import io
import json
import logging
import re
from collections import Counter
from pathlib import Path

from PIL import ImageOps

from . import ollama, vault

try:  # iPhone photos (.heic)
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:  # pragma: no cover
    pass

log = logging.getLogger("penpal")
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp"}
SCAN_TYPES = IMAGE_TYPES | {".pdf"}

PROMPT = """You are a careful transcription assistant helping a teacher.
Transcribe the handwritten text in this photo of a pupil's work.

Rules:
- Reproduce the text EXACTLY as written, line by line, in its original language. Never translate.
{mistakes}
- Mark unreadable words or letters as [?], or give your best guess with a question mark, e.g. [house?].
- Render crossed-out text as ~~crossed out~~.
- Keep the pupil's name and any heading (e.g. "Name: …", "Aufgabe 1") if written on the page.
- Ignore printed ruling lines, margins and punch holes.
- Output ONLY the transcription, no introduction and no comments."""

KEEP = ("- Do NOT correct spelling, grammar or punctuation. The pupil's mistakes must stay exactly as they are. "
        "Examples: if the pupil wrote 'muste', write 'muste' (not 'musste'); 'das' instead of 'dass' stays 'das'; "
        "a missing comma stays missing; lower-case nouns stay lower-case. Your job is a faithful copy, not a correction.")
FIX = "- You may silently correct obvious spelling mistakes."
MAX_TOKENS = 2500


def counting(path: Path):
    """Sort key for the files of a folder: "Scan 2" before "Scan 10" – as the file manager shows them (#233)."""
    return [int(x) if i % 2 else x for i, x in enumerate(re.split(r"(\d+)", path.stem.casefold()))], path.name


def in_folder(folder: Path) -> list[Path]:
    """What lies in a folder, in counting order – without what the system or Word put there unasked (.DS_Store, ~$lock files)."""
    return [f for f in sorted(folder.iterdir(), key=counting)
            if not f.name.startswith((".", "~$")) and f.name.lower() not in ("thumbs.db", "desktop.ini")]


def find_images(paths: list[str]) -> list[Path]:
    """Accepts files and folders; returns photos sorted by name, without duplicates."""
    found: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            found += [f for f in in_folder(p) if f.suffix.lower() in IMAGE_TYPES]
        elif p.suffix.lower() in IMAGE_TYPES and p.exists():
            found.append(p)
    seen, out = set(), []
    for f in found:
        if f.resolve() not in seen:
            seen.add(f.resolve())
            out.append(f)
    return out


def find_scans(paths: list[str]) -> list[Path]:
    """Photos AND scan PDFs (files or inside folders), sorted by name."""
    out: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            out += [f for f in in_folder(p) if f.suffix.lower() in SCAN_TYPES]
        elif p.exists() and p.suffix.lower() in SCAN_TYPES:
            out.append(p)
    return out


def left_out(paths: list[str], types: set[str]) -> list[Path]:
    """Chosen files, and what lies in a chosen folder, that is not taken over: another file type or a further folder – the
    teacher is told their names (#235)."""
    found = [f for p in map(Path, paths) for f in (in_folder(p) if p.is_dir() else [p])]
    return [f for f in found if f.is_dir() or f.suffix.lower() not in types]


def pdf_temp_dir() -> Path:
    """Pages cut from scanned PDFs and TIFFs wait here until they are imported – inside PenPal's folder and encrypted like
    everything else (never as plain pictures in the system's temp folder); emptied after each import."""
    from . import library
    return library.root() / ".pdf-pages"


def drop_pdf_pages(paths) -> None:
    tmp = pdf_temp_dir().resolve()
    for p in paths:
        p = Path(p)
        if p.parent.parent.resolve() == tmp:
            p.unlink(missing_ok=True)
            try:
                p.parent.rmdir()  # once the last page of that PDF is gone
            except OSError:
                pass


def pdf_pages(pdf: Path, dpi: int = 200) -> list[Path]:
    """A scanned PDF (e.g. a whole class from the school copier) → one image per page, in order."""
    import shutil
    import tempfile
    import pypdfium2 as pdfium
    pdf_temp_dir().mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(vault.read_bytes(pdf))  # refuses a damaged file or one with a password
    tmp = Path(tempfile.mkdtemp(prefix="pdf-", dir=pdf_temp_dir()))
    out = []
    try:
        for i in range(len(doc)):
            page = doc[i]
            img = page.render(scale=dpi / 72).to_pil().convert("RGB")
            f = tmp / f"{pdf.stem} – S. {i + 1:03d}.jpg"
            vault.save_image(img, f, "JPEG", quality=90)
            out.append(f)
            page.close()
    except Exception:  # half a PDF is never taken over: the file is named, its first pages go
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    finally:
        doc.close()
    return out


def tiff_pages(tiff: Path) -> list[Path]:
    """A TIFF scan holds all its sheets in one file, like a PDF (#235) → one image per page; a photo stays the file it is."""
    import shutil
    import tempfile
    with vault.open_image(tiff) as img:
        pages = []
        for i in range(getattr(img, "n_frames", 1)):
            img.seek(i)
            if not getattr(img, "tag_v2", {}).get(254, 0) & 1:  # NewSubfileType 1: only a small preview of a page
                pages.append(i)
        if pages in ([], [0]):
            return [tiff]
        pdf_temp_dir().mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="tif-", dir=pdf_temp_dir()))
        out = []
        try:
            for n, i in enumerate(pages, 1):
                img.seek(i)
                f = tmp / f"{tiff.stem} – S. {n:03d}.jpg"
                vault.save_image(ImageOps.exif_transpose(img).convert("RGB"), f, "JPEG", quality=90)
                out.append(f)
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    return out


def scan_pages(scan: Path) -> list[Path] | None:
    """A photo or scan → its page images, in order. None: it cannot be opened (damaged, password) – the caller names it."""
    try:
        ext = scan.suffix.lower()
        return pdf_pages(scan) if ext == ".pdf" else tiff_pages(scan) if ext in (".tif", ".tiff") else [scan]
    except Exception as e:  # noqa: BLE001 – whatever is wrong with this file, the others go on (#235)
        log.warning("cannot open %s: %s", scan, e)
        return None


def normalise_photo(path: Path, max_side: int = 2400) -> bytes:
    """Upright, not huge, JPEG – what PenPal stores and works with."""
    img = ImageOps.exif_transpose(vault.open_image(path))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def for_model(jpeg_path: Path, max_side: int = 2048, with_size: bool = False):
    img = vault.open_image(jpeg_path)
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=90)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return (b64, img.size) if with_size else b64


def find_loop(text: str) -> int | None:
    """If the model started repeating itself, return where the repetition starts."""
    words = text.split()
    if len(words) < 40:
        return None
    tail = words[-160:]
    grams = Counter(tuple(tail[i:i + 5]) for i in range(len(tail) - 4))
    gram, count = grams.most_common(1)[0]
    if count < 4:
        return None
    needle = " ".join(gram)
    first = text.find(needle)
    second = text.find(needle, first + len(needle))
    return second if second > 0 else None


def _attempt(model, image_b64, keep, careful, on_text, cancel, rules=""):
    options = {"temperature": 0.0, "num_predict": MAX_TOKENS}
    if careful:
        options.update({"repeat_penalty": 1.15, "repeat_last_n": 256, "temperature": 0.3})
    prompt = PROMPT.format(mistakes=KEEP if keep else FIX) + (rules or "")
    text, final, looped, n = "", {}, False, 0
    stream = ollama.chat_stream(model, prompt, image_b64, options)
    try:
        for piece in stream:
            if isinstance(piece, dict):
                final = piece
                break
            text += piece
            n += 1
            if on_text:
                on_text(piece)
            if n % 15 == 0 and (cut := find_loop(text)) is not None:
                text, looped = text[:cut].rstrip(), True
                break
            if cancel and cancel():
                break
    finally:
        stream.close()  # closing the connection stops the model immediately
    if final.get("done_reason") == "length":
        looped = True
    return text.strip(), looped, final


# --------------------------------------------------------------------------- line mode (text + position)

LINES_PROMPT = """You are a careful transcription assistant helping a teacher.
Read the handwritten text in this photo of a pupil's work LINE BY LINE, top to bottom.
For every handwritten line return:
- bbox_2d: its bounding box [x1, y1, x2, y2]
- text: the line exactly as written, in its original language. Never translate.
{mistakes}
Mark unreadable words as [?] or [best guess?]. Render crossed-out words as ~~word~~.
Include headings, the pupil's name and dates if handwritten. Ignore printed ruling lines and margins."""

LINES_SCHEMA = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "object", "properties": {
    "bbox_2d": {"type": "array", "items": {"type": "number"}}, "text": {"type": "string"}},
    "required": ["bbox_2d", "text"]}}}, "required": ["lines"]}

_TEXT_RE = re.compile(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)"')


def _norm_boxes(lines: list[dict], size: tuple[int, int]) -> list[dict] | None:
    """Boxes → 0..1 fractions of the page. Returns None if they look unusable."""
    boxes = [l.get("bbox_2d") for l in lines]
    if not boxes or any(not isinstance(b, list) or len(b) != 4 for b in boxes):
        return None
    mx = max(max(b) for b in boxes)
    sx, sy = (1000.0, 1000.0) if mx <= 1000 else (float(size[0]), float(size[1]))
    out = []
    for l, (x1, y1, x2, y2) in zip(lines, boxes):
        x1, x2 = sorted((x1 / sx, x2 / sx))
        y1, y2 = sorted((y1 / sy, y2 / sy))
        if not (0 <= x1 < x2 <= 1.02 and 0 <= y1 < y2 <= 1.02) or (y2 - y1) > 0.25:
            return None
        out.append({"text": l.get("text", ""), "box": [round(min(x1, 1), 4), round(min(y1, 1), 4),
                                                       round(min(x2, 1), 4), round(min(y2, 1), 4)]})
    return out


def lines_to_text(lines: list[dict]) -> str:
    """Join lines; a clearly bigger vertical gap becomes an empty line (paragraph)."""
    if not lines:
        return ""
    heights = sorted(l["box"][3] - l["box"][1] for l in lines if l.get("box")) or [0.02]
    unit = heights[len(heights) // 2]
    out, prev = [], None
    for l in lines:
        b = l.get("box")
        if prev and b and b[1] - prev[3] > unit * 1.1:
            out.append("")
        out.append(l["text"])
        prev = b or prev
    return "\n".join(out)


def read_page_lines(model: str, image_b64: str, size: tuple[int, int], keep: bool = True,
                    on_text=None, cancel=None, rules: str = "", think: str | None = None) -> dict | None:
    """One pass that returns the text AND where every line is on the photo.
    think: a thinking level ("medium") – the model thinks before it writes the lines, if it can (#164).
    Returns {"lines": [...], "text": ..., "tps": ...} or None (caller falls back to plain reading)."""
    from . import catalog
    thinks = catalog.think_value(model, think)
    body_opts = {"temperature": 0.0, "num_predict": MAX_TOKENS * 2 + (ollama.THINK_ROOM[think] if thinks else 0)}
    prompt = LINES_PROMPT.format(mistakes=KEEP if keep else FIX) + (rules or "")
    raw, n, looped, final = "", 0, False, {}
    gen = ollama._stream("/api/chat", {
        "model": model, "stream": True, "think": thinks, "keep_alive": ollama.KEEP_ALIVE, "format": LINES_SCHEMA,
        "options": body_opts, "messages": [{"role": "user", "content": prompt, "images": [image_b64]}]}, timeout=900)
    shown = 0
    try:
        for ev in gen:
            if ev.get("done"):
                final = ev
                break
            raw += ev.get("message", {}).get("content", "")
            n += 1
            if n % 10 == 0:
                texts = _TEXT_RE.findall(raw)
                if on_text and len(texts) > shown:  # show finished lines live
                    for t in texts[shown:]:
                        on_text(json.loads(f'"{t}"') + "\n")
                    shown = len(texts)
                joined = " ".join(texts)
                if find_loop(joined) is not None or (len(texts) >= 4 and len(set(texts[-4:])) == 1):
                    looped = True
                    break
            if cancel and cancel():
                break
    finally:
        gen.close()
    if looped or final.get("done_reason") == "length":
        ollama.notice("nt_loop" if looped else "nt_too_long")
        return None
    try:
        lines = json.loads(raw)["lines"]
    except (ValueError, KeyError, TypeError):  # cut off, or not in the form that was asked for
        return None
    lines = [l for l in lines if str(l.get("text", "")).strip()]
    if not lines:
        return None
    norm = _norm_boxes(lines, size)
    if norm is None:  # model can't do positions: keep its text, no boxes
        norm = [{"text": l["text"], "box": None} for l in lines]
    else:
        norm.sort(key=lambda l: (round(l["box"][1] * 50), l["box"][0]))  # reading order
    for l in norm:
        l["ai"] = l["text"]  # remember what the AI read (to show what the teacher changed)
    tps = final.get("eval_count", 0) / (final.get("eval_duration", 1) / 1e9) if final else 0
    return {"lines": norm, "text": lines_to_text(norm), "tps": round(tps, 1)}


def read_page(model: str, image_b64: str, keep: bool = True, on_text=None, on_retry=None, cancel=None, rules: str = "") -> dict:
    """Returns {"text", "flag": None|"loop", "tps"}; retries once more carefully after a loop."""
    text, looped, final = _attempt(model, image_b64, keep, False, on_text, cancel, rules)
    if looped and not (cancel and cancel()):
        if on_retry:
            on_retry()
        text2, looped2, final2 = _attempt(model, image_b64, keep, True, on_text, cancel, rules)
        if not looped2 or len(text2) > len(text):
            text, looped, final = text2, looped2, final2
    tps = final.get("eval_count", 0) / (final.get("eval_duration", 1) / 1e9) if final else 0
    return {"text": text, "flag": "loop" if looped else None, "tps": round(tps, 1)}
