"""Photos as their own area: quick-scan inbox, list of all photos, document view
(original + text sheet, both annotatable) and printable PDFs.

Inbox photos live in  Documents/PenPal/Fotos-Eingang/  (+ eingang.json) until
they are attached to an assignment; then they become normal assignment pages and
keep their text, lines and pen annotations.
"""

import base64
import hashlib
import io
import json
import shutil
import textwrap
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import library, transcribe, vault

A4 = (1240, 1754)  # 150 dpi
FONT = Path(__file__).resolve().parent.parent / "web" / "fonts" / "Inter.ttf"


# --------------------------------------------------------------------------- inbox storage

def _dir() -> Path:
    d = library.root() / "Fotos-Eingang"
    d.mkdir(exist_ok=True)
    return d


_ilock = threading.RLock()  # the inbox list is changed by the window and by background reading at the same time


def delete_files(folder: Path, base: str) -> None:
    """A photo and every copy made of it (turned versions, improved scan) – nothing stays behind."""
    for f in folder.glob(base + "*"):
        if f.stem == base or f.stem.startswith(base + "_"):
            f.unlink(missing_ok=True)


class InboxUnreadable(Exception):
    """The list of the photo inbox cannot be read – reported, never treated as empty (#31): writing an 'empty' list
    back would lose every photo waiting there."""


def _index() -> list[dict]:
    f = _dir() / "eingang.json"
    if not f.exists():
        return []
    try:
        return json.loads(vault.read_text(f))
    except Exception as e:  # noqa: BLE001 – cut off, not JSON, locked with another key …
        raise InboxUnreadable(f"{f}: {e}") from e


def _save(items: list[dict]) -> None:
    f = _dir() / "eingang.json"
    tmp = f.with_suffix(".tmp")
    vault.write_text(tmp, json.dumps(items, indent=1, ensure_ascii=False))
    tmp.replace(f)


class Gone(LookupError):
    """The page or inbox photo is not there any more: deleted meanwhile, or moved into an assignment. A job that comes to
    it skips it and goes on (#235)."""


def inbox() -> list[dict]:
    return _index()


def inbox_shown() -> list[dict]:
    """The inbox for SHOWING it (start page, photo view): damaged → empty, and the teacher is told through
    library.broken_files(); writing still refuses (InboxUnreadable), so nothing is lost (#31)."""
    from . import library
    try:
        return _index()
    except InboxUnreadable as e:
        library.note_broken(str(_dir().name) + "/eingang.json", e)
        return []


def inbox_item(item_id: str) -> dict:
    it = next((i for i in _index() if i["id"] == item_id), None)
    if it is None:
        raise Gone(item_id)
    return it


def inbox_path(item: dict) -> Path:
    return _dir() / item["file"]


def update_inbox(item_id: str, **fields) -> dict | None:
    """None if the photo is gone meanwhile (deleted or moved into an assignment while it was being read)."""
    with _ilock:
        items = _index()
        it = next((i for i in items if i["id"] == item_id), None)
        if it is None:
            return None
        it.update(fields)
        _save(items)
        return it


def save_reading(item_id: str, was: str, **fields) -> bool:
    """What was read on a photo. False: its text is no longer the one from before (text_hash) – the teacher typed or
    corrected it meanwhile, and it stays (#234)."""
    with _ilock:
        it = next((i for i in _index() if i["id"] == item_id), None)
        if it and library.text_hash(it.get("text", "")) != was:
            return False
        update_inbox(item_id, **fields)
        return True


def delete_inbox(ids: list[str]) -> int:
    with _ilock:
        items = _index()
        _save([i for i in items if i["id"] not in ids])
    for i in items:
        if i["id"] in ids:
            delete_files(_dir(), Path(i["file"]).stem.split("_")[0])
    return sum(i["id"] in ids for i in items)


# --------------------------------------------------------------------------- quick quality check (no AI)

def quality(img: Image.Image) -> dict:
    """Is the photo usable? Resolution, light, sharpness – plain image maths, no AI."""
    import numpy as np
    w, h = img.size
    gray = img.convert("L")
    small = gray.copy()
    small.thumbnail((1200, 1200))
    a = np.asarray(small, dtype=np.float32)
    mean = float(a.mean())
    dark_share = float((a < a.mean() - 60).mean())          # how much clearly dark "ink" there is
    # sharpness: how steep the strongest ink edges are (blur makes every edge shallow)
    gy, gx = np.gradient(a)
    mag = np.hypot(gx, gy)
    sharp = float(np.percentile(mag, 99.7))
    issues = []
    if min(w, h) < 1100:
        issues.append("lowres")
    if mean < 95:
        issues.append("dark")
    elif mean > 245 and dark_share < 0.002:
        issues.append("bright")                          # washed out: almost no ink left
    if sharp < 38:
        issues.append("blurry")
    return {"w": w, "h": h, "brightness": round(mean), "sharpness": round(sharp, 1), "ink": round(dark_share, 4),
            "issues": issues, "ok": not issues}


def add_photos(paths: list[str]) -> list[dict]:
    """Quick scan: copy photos into the inbox, normalise them, check quality, spot duplicates."""
    known = {i.get("hash") for i in _index()}
    added = [{"original": f.name, "error": True} for f in transcribe.left_out(paths, transcribe.SCAN_TYPES)]
    files = []
    for scan in transcribe.find_scans(paths):
        pages = transcribe.scan_pages(scan)
        if pages is None:
            added.append({"original": scan.name, "error": True})
        files += pages or []
    for src in files:
        try:
            raw = vault.read_bytes(src)
            digest = hashlib.sha1(raw).hexdigest()[:16]
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
            q = quality(img)
            jpeg = transcribe.normalise_photo(src)
        except Exception:
            added.append({"original": src.name, "error": True})
            continue
        iid = library.new_id()
        vault.write_bytes(_dir() / f"{iid}.jpg", jpeg)
        it = {"id": iid, "file": f"{iid}.jpg", "original": src.name, "added": time.strftime("%Y-%m-%d %H:%M"),
              "hash": digest, "duplicate": digest in known, "quality": q, "text": "", "lines": None,
              "ink": [], "text_ink": [], "guess": None, "status": "new"}
        known.add(digest)
        added.append(it)
    with _ilock:  # added to the list as it is NOW (texts read meanwhile stay)
        _save(_index() + [it for it in added if not it.get("error")])
    transcribe.drop_pdf_pages(files)
    return added


# --------------------------------------------------------------------------- one list of all photos

def all_photos() -> list[dict]:
    """Inbox + every page of every assignment, with class, year, subject, assignment, pupil, status."""
    out = []
    for it in inbox_shown():
        out.append({"ref": {"kind": "inbox", "id": it["id"]}, "where": "inbox", "original": it["original"],
                    "added": it["added"], "quality": it.get("quality"), "duplicate": it.get("duplicate"),
                    "read": bool(it.get("text")), "checked": False,
                    "annotated": bool(it.get("ink") or it.get("text_ink")), "guess": it.get("guess"),
                    "class_id": None, "student_id": None})
    for c in library.list_classes():
        whole = library.readable_assignments(c["id"])
        for a in (whole[x["id"]] for x in c["assignments"] if x["id"] in whole):  # in the order of the overview
            for p in a.get("pages", []):
                sub = a["submissions"].get(p.get("student_id") or "", {}) if p.get("student_id") else {}
                out.append({"ref": {"kind": "page", "aid": a["id"], "pid": p["id"]}, "where": "assignment",
                            "original": p.get("original", ""), "added": time.strftime("%Y-%m-%d", time.localtime(a.get("created", 0))),
                            "quality": p.get("quality"), "duplicate": False, "deleted": p.get("deleted", False),
                            "read": bool(p.get("text")), "checked": sub.get("transcript_status") == "checked",
                            "annotated": bool(p.get("ink") or p.get("text_ink")),
                            "class_id": c["id"], "class": c["name"], "color": c.get("color"), "year": c.get("year", ""),
                            "subject": c["subject"], "assignment": a["title"], "assignment_date": a.get("date", ""),
                            "student_id": p.get("student_id")})
    return out


# --------------------------------------------------------------------------- refs: inbox item or assignment page

def resolve(ref: dict) -> tuple[dict, Path, callable]:
    """→ (record with text/lines/ink, image path, save(fields) function)."""
    if ref["kind"] == "inbox":
        it = inbox_item(ref["id"])
        path = _dir() / it["enhanced"] if it.get("enhanced") and it.get("use_enhanced", True) else inbox_path(it)
        return it, path, lambda **f: update_inbox(ref["id"], **f)
    a = library.get_assignment(ref["aid"])
    page = next((p for p in a["pages"] if p["id"] == ref["pid"]), None)
    if page is None:
        raise Gone(ref["pid"])
    pdir = library.assignment_dir(ref["aid"]) / "pages"
    path = pdir / page["enhanced"] if page.get("enhanced") and page.get("use_enhanced", True) else library.page_path(a, ref["pid"])

    def save(**f):
        with library.editing(ref["aid"]) as a2:
            for p in a2["pages"]:
                if p["id"] == ref["pid"]:  # deleted meanwhile: nothing to save
                    p.update(f)
    return page, path, save


def original_path(ref: dict) -> Path:
    if ref["kind"] == "inbox":
        return inbox_path(inbox_item(ref["id"]))
    return library.page_path(library.get_assignment(ref["aid"]), ref["pid"])


def _moved(rec: dict, ref: dict) -> bool:
    """Whether the improved picture was straightened or cropped – then a place on it is another one on the original."""
    orig = original_path(ref)
    better = orig.with_name(rec["enhanced"])
    if rec.get("enhance_angle") or not (orig.exists() and better.exists()):
        return True
    with vault.open_image(orig) as a, vault.open_image(better) as b:
        return ImageOps.exif_transpose(a).size != ImageOps.exif_transpose(b).size


def use_enhanced(ref: dict, on: bool) -> None:
    """Show the improved picture or the original. The line positions belong to the picture they were read on: on the
    other one they are put aside (box_other) – so a name's cover never lies beside the name (#260, ADR 0014)."""
    rec, _, save = resolve(ref)
    if not rec.get("enhanced") or on == rec.get("use_enhanced", True):
        return
    lines = rec.get("lines")
    if lines and _moved(rec, ref):
        lines = [l | {"box": l.get("box_other"), "box_other": l.get("box")} for l in lines]
    save(use_enhanced=on, **({"lines": lines} if lines else {}))


def rotate(ref: dict, deg: int) -> dict:
    """Turn a photo by 90° steps (90 = clockwise). PenPal's working copy is turned – the teacher's own file
    outside PenPal stays as it is. Pen marks and the line frames of the transcript turn along, so they stay
    on the right spot. Returns what changed."""
    deg = deg % 360
    if deg not in (90, 180, 270):
        return {"rotation": 0}
    rec, _, save = resolve(ref)
    op = {90: Image.ROTATE_270, 180: Image.ROTATE_180, 270: Image.ROTATE_90}[deg]  # PIL turns counter-clockwise
    orig = original_path(ref)
    renamed = {}
    for key, f in (("file", orig), ("enhanced", orig.with_name(rec["enhanced"]) if rec.get("enhanced") else None)):
        if f and f.exists():  # turned into a new file – the old one stays, so an earlier saved state still fits
            base = f.stem.split("_r")[0] + ("_enh" if key == "enhanced" else "")  # the two copies never share a name
            new = f.with_name(f"{base}_r{(rec.get('rotation', 0) + deg) % 360}_{int(time.time())}.jpg")
            with vault.open_image(f) as im:
                vault.save_image(ImageOps.exif_transpose(im).transpose(op).convert("RGB"), new, "JPEG", quality=92)
            renamed[key] = new.name

    def pt(x, y):
        return {90: (1 - y, x), 180: (1 - x, 1 - y), 270: (y, 1 - x)}[deg]

    ink = [dict(s, pts=[list(pt(p[0], p[1])) + list(p[2:]) for p in s.get("pts", [])]) for s in rec.get("ink") or []]
    lines = None
    if rec.get("lines"):
        lines = []
        for l in rec["lines"]:
            for key in ("box", "box_other"):
                if b := l.get(key):
                    (ax, ay), (bx, by) = pt(b[0], b[1]), pt(b[2], b[3])
                    l = dict(l, **{key: [round(min(ax, bx), 4), round(min(ay, by), 4), round(max(ax, bx), 4), round(max(ay, by), 4)]})
            lines.append(l)
    total = (rec.get("rotation", 0) + deg) % 360
    save(ink=ink, rotation=total, **renamed, **({"lines": lines} if lines is not None else {}))
    return {"rotation": total, "had_text": bool(rec.get("text"))}


# --------------------------------------------------------------------------- scan enhancement (no generative AI)

def _deskew_angle(gray: Image.Image) -> float:
    """Find the tilt of the writing lines: the angle where the rows are most clearly separated."""
    import numpy as np
    small = gray.copy()
    small.thumbnail((700, 700))
    inv = ImageOps.invert(small).point(lambda v: 255 if v > 60 else 0)
    best, best_score = 0.0, -1.0
    for tenth in range(-60, 61, 5):  # -6° … +6° in 0.5° steps
        ang = tenth / 10
        rot = inv.rotate(ang, resample=Image.BILINEAR, fillcolor=0)
        rows = np.asarray(rot)[::2].sum(axis=1, dtype=np.int64).tolist()  # how dark every second row is
        mean = sum(rows) / len(rows)
        score = sum((r - mean) ** 2 for r in rows)
        if score > best_score:
            best, best_score = ang, score
    return best


def find_paper(img: Image.Image) -> list[tuple[float, float]] | None:
    """Corners of the sheet of paper (TL, TR, BR, BL) in pixel coordinates – or None if the photo is
    already just the page. Paper = the large, bright, low-colour area; background = table, hand, floor."""
    import numpy as np
    small = img.copy()
    small.thumbnail((700, 700))
    sx, sy = img.width / small.width, img.height / small.height
    a = np.asarray(small.convert("RGB"), dtype=np.float32)
    light = a.mean(axis=2)
    sat = a.max(axis=2) - a.min(axis=2)
    # threshold between paper and background (Otsu on the lightness)
    hist, edges = np.histogram(light, bins=64, range=(0, 255))
    w = np.cumsum(hist); m = np.cumsum(hist * edges[:-1]); tot, mt = w[-1], m[-1]
    between = [(w[i] * (tot - w[i]) * ((m[i] / max(w[i], 1)) - (mt - m[i]) / max(tot - w[i], 1)) ** 2) for i in range(63)]
    thr = edges[int(np.argmax(between))]
    paper = (light > thr) & (sat < 60)
    # close small holes (writing) and keep the biggest region
    pm = Image.fromarray((paper * 255).astype("uint8")).filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7))
    paper = np.asarray(pm) > 0
    share = paper.mean()
    if share > 0.94 or share < 0.25:
        return None  # nothing to cut away – or no clear sheet found
    ys, xs = np.nonzero(paper)
    # keep the main body: ignore stray bright spots far from the centre of mass
    cx, cy = xs.mean(), ys.mean()
    d = np.hypot(xs - cx, ys - cy)
    keep = d < np.percentile(d, 99.5)
    xs, ys = xs[keep], ys[keep]
    tl = (xs + ys).argmin(); br = (xs + ys).argmax(); tr = (xs - ys).argmax(); bl = (xs - ys).argmin()
    quad = [(xs[i] * sx, ys[i] * sy) for i in (tl, tr, br, bl)]
    area = 0.5 * abs(sum(quad[i][0] * quad[(i + 1) % 4][1] - quad[(i + 1) % 4][0] * quad[i][1] for i in range(4)))
    if area < 0.2 * img.width * img.height:
        return None
    return quad


def crop_to_paper(img: Image.Image) -> tuple[Image.Image, bool]:
    """Cut away the background and pull the sheet into a straight rectangle (perspective correction)."""
    import numpy as np
    quad = find_paper(img)
    if not quad:
        return img, False
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = quad
    W = int(max(np.hypot(x1 - x0, y1 - y0), np.hypot(x2 - x3, y2 - y3)))
    H = int(max(np.hypot(x3 - x0, y3 - y0), np.hypot(x2 - x1, y2 - y1)))
    if W < 300 or H < 300:
        return img, False
    # perspective coefficients: target rectangle → source quadrilateral
    dst = [(0, 0), (W, 0), (W, H), (0, H)]
    A, B = [], []
    for (u, v), (x, y) in zip(dst, quad):
        A.append([u, v, 1, 0, 0, 0, -u * x, -v * x]); B.append(x)
        A.append([0, 0, 0, u, v, 1, -u * y, -v * y]); B.append(y)
    coeffs = np.linalg.solve(np.array(A, dtype=np.float64), np.array(B, dtype=np.float64))
    out = img.transform((W, H), Image.PERSPECTIVE, tuple(coeffs), Image.BICUBIC, fillcolor=(255, 255, 255))
    m = max(2, int(min(W, H) * 0.006))  # trim the last bit of edge shadow
    return out.crop((m, m, W - m, H - m)), True


def enhance(src: Path, straighten: bool = True, crop: bool = True) -> tuple[Image.Image, float]:
    """Image improvement for photographed pages – deterministic, never adds or removes strokes:
    straighten (deskew), even out shadows and paper colour, strengthen the writing, sharpen gently.
    The ink keeps its colour (blue, black, red corrections)."""
    img = ImageOps.exif_transpose(vault.open_image(src)).convert("RGB")
    angle = 0.0
    if crop:
        img, cropped = crop_to_paper(img)
    if straighten:
        angle = _deskew_angle(img.convert("L"))
        if abs(angle) >= 0.5:
            img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(255, 255, 255))
        else:
            angle = 0.0
    gray = img.convert("L")
    # the "paper": writing removed (max filter) and smoothed – shadows and uneven light live here
    small = gray.resize((max(1, gray.width // 4), max(1, gray.height // 4)), Image.BILINEAR)
    bg = small.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(8)).resize(gray.size, Image.BILINEAR)
    try:
        import numpy as np
        g = np.asarray(gray, dtype=np.float32)
        b = np.maximum(np.asarray(bg, dtype=np.float32), 1)
        flat = np.clip(g / b * 255, 0, 255)
        ink = 1 - flat / 255                          # 0 = paper, 1 = darkest ink
        ink = np.clip((ink - 0.06) / 0.55, 0, 1)      # paper becomes white, writing gets stronger
        rgb = np.asarray(ImageOps.autocontrast(img, cutoff=1), dtype=np.float32)
        out = 255 - (255 - rgb) * ink[..., None] * 1.15
        result = Image.fromarray(np.clip(out, 0, 255).astype("uint8"), "RGB")
    except ImportError:  # slower fallback without numpy
        from PIL import ImageChops
        flat = ImageChops.invert(ImageChops.subtract(bg, gray, scale=0.55))
        mask = ImageOps.invert(flat).point(lambda v: min(255, max(0, int((v - 15) * 1.8))))
        result = Image.composite(ImageOps.autocontrast(img, cutoff=1), Image.new("RGB", img.size, "white"), mask)
    return result.filter(ImageFilter.UnsharpMask(radius=1.4, percent=70, threshold=2)), angle



# --------------------------------------------------------------------------- text sheet (second document level)

def _font(size: int):
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:
        return ImageFont.load_default()


def text_sheet(text: str, header: str = "", note: str = "") -> Image.Image:
    """The typed text as a clean A4 sheet with wide margins – room for pen comments."""
    img = Image.new("RGB", A4, "white")
    d = ImageDraw.Draw(img)
    left, right, top = 120, A4[0] - 300, 150   # wide right margin for comments
    body = _font(30)
    head = _font(24)
    if header:
        d.text((left, 70), header, font=head, fill=(110, 110, 110))
        d.line([(left, 112), (A4[0] - 120, 112)], fill=(220, 220, 220), width=2)
    y = top
    line_h = 52
    n = 1
    for raw in (text or "").splitlines() or [""]:
        for w in textwrap.wrap(raw, width=52) or [""]:
            if y > A4[1] - 120:
                break
            d.text((left - 60, y + 4), str(n), font=_font(18), fill=(170, 170, 170))
            d.text((left, y), w, font=body, fill=(20, 20, 20))
            d.line([(left, y + line_h - 8), (right, y + line_h - 8)], fill=(236, 236, 236), width=1)
            y += line_h
            n += 1
    d.line([(right + 30, top - 20), (right + 30, A4[1] - 100)], fill=(225, 225, 225), width=2)  # margin rule
    if note:
        y = min(max(y + 30, A4[1] - 330), A4[1] - 330)
        d.rectangle([left - 10, y, A4[0] - 120, A4[1] - 90], outline=(200, 200, 200), width=2)
        ny = y + 16
        for line in textwrap.wrap(note, width=70)[:7]:
            d.text((left + 6, ny), line, font=_font(24), fill=(60, 60, 60))
            ny += 34
    return img


def to_data_url(img: Image.Image, quality: int = 85) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def draw_ink(img: Image.Image, ink: list[dict] | None) -> Image.Image:
    """Pen strokes (0..1 coordinates) onto an image – same look as in the window."""
    if not ink:
        return img
    img = img.convert("RGBA")
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    W, H = img.size
    for s in ink:
        marker = s.get("tool") == "marker"
        color = (255, 214, 10, 97) if marker else (214, 59, 59, 255)
        base = 16 if marker else 2.2
        pts = s.get("pts") or []
        for (x0, y0, *_), (x1, y1, *rest) in zip(pts, pts[1:]):
            p = rest[0] if rest else .5
            w = base * (W / 900) * (1 if marker else (0.5 + p))
            d.line([(x0 * W, y0 * H), (x1 * W, y1 * H)], fill=color, width=max(1, round(w)))
    return Image.alpha_composite(img, over).convert("RGB")


def _fit_a4(img: Image.Image) -> Image.Image:
    page = Image.new("RGB", A4, "white")
    im = img.copy()
    im.thumbnail((A4[0] - 120, A4[1] - 120))
    page.paste(im, ((A4[0] - im.width) // 2, (A4[1] - im.height) // 2))
    return page


def print_pdf(refs: list[dict], headers: dict, dest: Path, layers: str = "both") -> Path:
    """For each photo: annotated original and/or annotated text sheet → one PDF to print."""
    pages = []
    for ref in refs:
        rec, path, _ = resolve(ref)
        key = ref.get("id") or ref.get("pid")
        if layers in ("both", "original") and path.exists():
            pages.append(_fit_a4(draw_ink(vault.open_image(path).convert("RGB"), rec.get("ink"))))
        if layers in ("both", "text") and (rec.get("text") or rec.get("note")):
            sheet = text_sheet(rec.get("text", ""), headers.get(key, ""), rec.get("note", ""))
            pages.append(draw_ink(sheet, rec.get("text_ink")))
    if not pages:
        raise ValueError("nothing to print")
    dest.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(dest, "PDF", resolution=150, save_all=True, append_images=pages[1:])
    return dest


# --------------------------------------------------------------------------- inbox → assignment

def attach(ids: list[str], assignment_id: str) -> int:
    """Move inbox photos into an assignment – text, lines and annotations come along."""
    _ilock.acquire()
    try:
        return _attach(ids, assignment_id)
    finally:
        _ilock.release()


def _attach(ids: list[str], assignment_id: str) -> int:
    """All or nothing (#31): every photo is copied first; if one copy fails, the copies are removed and the inbox
    stays as it was. Only when the work has saved its new pages do the inbox entries and files go."""
    items = _index()
    pages_dir = library.assignment_dir(assignment_id) / "pages"
    take = [it for it in items if it["id"] in ids]
    copied = []  # (item, new page id)
    improved = {}  # new page id → what the page needs to show the improved photo its lines were read on (#234)
    try:
        for it in take:
            pid = library.new_id()
            copied.append((it, pid))
            shutil.copy2(str(inbox_path(it)), pages_dir / f"{pid}.jpg")
            if it.get("enhanced") and (_dir() / it["enhanced"]).exists():
                shutil.copy2(str(_dir() / it["enhanced"]), pages_dir / f"{pid}_enh.jpg")
                improved[pid] = {"enhanced": f"{pid}_enh.jpg", "use_enhanced": it.get("use_enhanced", True),
                                 "enhance_angle": it.get("enhance_angle")}
        with library.editing(assignment_id) as a:
            for it, pid in copied:
                a["pages"].append({"id": pid, "file": f"{pid}.jpg", "original": it["original"], "student_id": None,
                                   "order": library.next_order(a), "detected_name": None, "text": it.get("text", ""),
                                   "lines": it.get("lines"), "ink": it.get("ink", []), "text_ink": it.get("text_ink", []),
                                   "note": it.get("note", ""), "read_by": it.get("read_by"),
                                   "quality": it.get("quality"), "status": "read" if it.get("text") else "new",
                                   "rotation": it.get("rotation", 0), **improved.get(pid, {})})
    except Exception:
        for _, pid in copied:
            delete_files(pages_dir, pid)
        raise
    _save([it for it in items if it["id"] not in ids])
    for it in take:
        delete_files(_dir(), Path(it["file"]).stem.split("_")[0])  # the photo and its turned/improved copies
    return len(copied)


def for_ai(assignment_id: str, page_id: str, parts: list[str], max_side: int = 1600, first: bool = False,
           covered: list | None = None) -> str:
    """A page photo for the AI with the lines holding a pupil's name covered (JPEG, base64) – the AI gets no names
    (assessing, inferring tasks, the chat's look at a photo; #34). Without line positions the head is covered (#61):
    `first` = a submission's first page; the page id goes into `covered` so the teacher can be told."""
    from . import privacy, vault
    rec, path, _ = resolve({"kind": "page", "aid": assignment_id, "pid": page_id})
    img = vault.open_image(path).convert("RGB")
    img.thumbnail((max_side, max_side))
    if privacy.cover_names(img, rec.get("lines"), parts, rec.get("text", ""), first) and covered is not None:
        covered.append(page_id)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()
