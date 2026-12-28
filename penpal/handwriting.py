"""Which pages were written by the same pupil? – handwriting "fingerprints".

Used when only one page carries the pupil's name. Three signals, combined:
  1. handwriting features measured on the photo (no AI): ink colour, darkness,
     stroke width, slant, letter size, line spacing, width per character
  2. order and content: photos come in one block per pupil, the first page with the name – so a page without a
     name belongs most likely to the named page BEFORE it (almost surely if the next named page is the same
     pupil's); a text that continues ("Aufgabe 2" after "Aufgabe 1")
  3. if it's still close: the vision model compares the page with the 2–3 most
     similar candidates side by side and picks one (or none)
"""

import base64
import colorsys
import io
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from . import ollama, vault

FEATURES = ("hue", "sat", "dark", "stroke", "slant", "slant_spread", "xheight", "spacing", "charw")
WEIGHTS = {"hue": 2.0, "sat": 1.2, "dark": 0.8, "stroke": 1.4, "slant": 1.6, "slant_spread": 0.6,
           "xheight": 1.4, "spacing": 0.8, "charw": 1.2}


def features(path: Path, lines: list[dict] | None) -> dict | None:
    """Measure the handwriting on one page. Works best with line boxes (from the line reading)."""
    try:
        img = ImageOps.exif_transpose(vault.open_image(path)).convert("RGB")
    except OSError:
        return None
    img.thumbnail((1600, 1600))
    W, H = img.size
    rgb = np.asarray(img, dtype=np.float32) / 255
    gray = rgb.mean(axis=2)
    # paper level per region → ink = clearly darker than its surroundings
    bg = np.asarray(Image.fromarray((gray * 255).astype("uint8")).filter(ImageFilter.MaxFilter(9))
                    .filter(ImageFilter.GaussianBlur(12)), dtype=np.float32) / 255
    ink = (bg - gray) > 0.18
    boxes = [l["box"] for l in (lines or []) if l.get("box")]
    if boxes:  # only look inside the handwriting lines (ignore printed headers, margins)
        mask = np.zeros_like(ink)
        for x1, y1, x2, y2 in boxes:
            mask[int(y1 * H):int(y2 * H) + 1, int(x1 * W):int(x2 * W) + 1] = True
        ink &= mask
    n = int(ink.sum())
    if n < 400:
        return None
    px = rgb[ink]
    r, g, b = px.mean(axis=0)
    hue, light, sat = colorsys.rgb_to_hls(float(r), float(g), float(b))
    dark = float(1 - gray[ink].mean())
    # stroke width: how many erosion steps until the ink is (mostly) gone
    pil_ink = Image.fromarray((ink * 255).astype("uint8"))
    stroke, cur, base = 0, pil_ink, n
    for k in range(1, 7):
        cur = cur.filter(ImageFilter.MinFilter(3))
        left = int((np.asarray(cur) > 0).sum())
        stroke = k
        if left < base * 0.15:
            break
    # slant: orientation of strong edges inside the ink (vertical strokes lean left/right)
    gy, gx = np.gradient(gray)
    mag = np.hypot(gx, gy)
    sel = ink & (mag > np.percentile(mag[ink], 70))
    ang = np.degrees(np.arctan2(gy[sel], gx[sel]))  # edge normal
    ang = (ang + 180) % 180
    near_h = ang[(ang < 45) | (ang > 135)]          # normals of (near-)vertical strokes
    near_h = np.where(near_h > 90, near_h - 180, near_h)
    slant = float(np.median(near_h)) if near_h.size else 0.0
    slant_spread = float(np.std(near_h)) if near_h.size else 0.0
    # size & spacing from the line boxes, width per character from the transcription
    if boxes:
        hs = sorted(b[3] - b[1] for b in boxes)
        xheight = hs[len(hs) // 2]
        tops = sorted(b[1] for b in boxes)
        gaps = [b - a for a, b in zip(tops, tops[1:]) if 0 < b - a < 0.2]
        spacing = sorted(gaps)[len(gaps) // 2] if gaps else xheight * 1.6
        cw = [((l["box"][2] - l["box"][0]) / max(len(l.get("text", "").strip()), 1)) for l in lines if l.get("box") and len(l.get("text", "").strip()) > 8]
        charw = sorted(cw)[len(cw) // 2] if cw else 0.012
    else:
        xheight, spacing, charw = 0.02, 0.035, 0.012
    return {"hue": hue, "sat": sat, "dark": dark, "stroke": float(stroke), "slant": slant,
            "slant_spread": slant_spread, "xheight": xheight, "spacing": spacing, "charw": charw}


def distance(a: dict, b: dict, spread: dict) -> float:
    """Weighted, scale-free difference between two fingerprints (0 = identical)."""
    total = 0.0
    for k in FEATURES:
        if k == "hue":  # hue is circular and only meaningful for coloured ink
            d = min(abs(a[k] - b[k]), 1 - abs(a[k] - b[k])) * min(a["sat"], b["sat"]) * 4
        else:
            d = abs(a[k] - b[k])
        total += WEIGHTS[k] * d / (spread.get(k) or 1e-6)
    return total / sum(WEIGHTS.values())


def spreads(fps: list[dict]) -> dict:
    out = {}
    for k in FEATURES:
        vals = [f[k] for f in fps]
        sd = float(np.std(vals)) if len(vals) > 1 else 0
        out[k] = sd or (abs(np.mean(vals)) * 0.1 if vals else 1) or 1
    return out


def continues(prev_text: str, next_text: str) -> float:
    """Content hint (0..1): the next page continues the previous one."""
    nums = lambda t: [int(n) for n in re.findall(r"(?i)\b(?:aufgabe|assignment|task|a)\s*(\d+)", t or "")]
    pa, nb = nums(prev_text), nums(next_text)
    score = 0.0
    if pa and nb and nb[0] == max(pa) + 1:
        score += 0.6
    p = (prev_text or "").rstrip()
    if p and p[-1] not in ".!?:\"“”)" and (next_text or "").lstrip()[:1].islower():
        score += 0.4  # sentence goes on
    return min(score, 1.0)


# --------------------------------------------------------------------------- the vision model as referee

PICK_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}, "confidence": {"type": "number"},
                                               "reason": {"type": "string"}}, "required": ["answer", "confidence"]}


def _strip(path: Path, lines: list[dict] | None, height: int = 560) -> Image.Image:
    """A band of handwriting from the page (a few lines without the name line)."""
    img = ImageOps.exif_transpose(vault.open_image(path)).convert("RGB")
    boxes = [l["box"] for l in (lines or []) if l.get("box")]
    if len(boxes) >= 3:
        mid = boxes[len(boxes) // 3: len(boxes) // 3 + 5]
        y1 = max(0, min(b[1] for b in mid) - 0.01) * img.height
        y2 = min(1, max(b[3] for b in mid) + 0.01) * img.height
        x1 = max(0, min(b[0] for b in mid) - 0.01) * img.width
        x2 = min(1, max(b[2] for b in mid) + 0.01) * img.width
        img = img.crop((int(x1), int(y1), int(x2), int(y2)))
    else:
        img = img.crop((0, int(img.height * .2), img.width, int(img.height * .55)))
    img.thumbnail((1400, height))
    return img


def referee(model: str, target: tuple, candidates: list[tuple], cancel=None) -> dict:
    """target/candidates: (path, lines). Returns {"index": i | None, "confidence": 0..1, "reason"}."""
    strips = [_strip(*target)] + [_strip(*c) for c in candidates]
    labels = ["X"] + [chr(65 + i) for i in range(len(candidates))]
    w = max(s.width for s in strips) + 70
    sheet = Image.new("RGB", (w, sum(s.height + 24 for s in strips)), "white")
    from PIL import ImageDraw
    d = ImageDraw.Draw(sheet)
    y = 0
    for lab, s in zip(labels, strips):
        d.rectangle([0, y, 54, y + s.height], fill=(30, 30, 30))
        d.text((18, y + s.height // 2 - 8), lab, fill="white")
        sheet.paste(s, (64, y))
        y += s.height + 24
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=88)
    prompt = (f"The image shows handwriting samples labelled X and {', '.join(labels[1:])}. "
              "Compare ONLY the handwriting (letter shapes, slant, size, pen, pressure, spacing) – not the content. "
              f"Which sample was written by the SAME person as X? Answer with one of {', '.join(labels[1:])} or 'none', "
              "a confidence between 0 and 1, and a very short reason.")
    res = ollama.chat_json(model, [{"role": "user", "content": prompt, "images": [base64.b64encode(buf.getvalue()).decode()]}],
                           PICK_SCHEMA, options={"temperature": 0}, cancel=cancel)
    ans = str(res.get("answer", "")).strip().upper()[:1]
    idx = ord(ans) - 65 if ans and ans.isalpha() and ord(ans) - 65 < len(candidates) else None
    return {"index": idx, "confidence": float(res.get("confidence") or 0), "reason": res.get("reason", "")}


# --------------------------------------------------------------------------- putting it together

def assign(pages: list[dict], students: list[dict], path_of, model: str | None = None,
           report=None, cancel=None) -> list[dict]:
    """pages: dicts with id, order, text, lines, student_id, sorted_by, taken_off. Named pages and pages the teacher
    sorted (or took off a pupil) stay as they are; every other page gets the pupil with the same handwriting – or stays open."""
    from .assess import fitting_students
    _typed_documents(pages, students)  # typed work: one document = one pupil, decided once for all its pages
    tied: dict[str, list[str]] = {}  # page → the pupils its name fits equally well: only they can get it (#233)
    for p in sorted(pages, key=lambda p: p["order"]):  # 1) names on the page
        if p.get("sorted_by") in ("teacher", "group", "file") or p.get("typed") or p.get("taken_off"):
            continue
        if p.get("placed") and p.get("student_id"):  # read again: it stays with its pupil (#214)
            continue
        hits, conf = fitting_students(p.get("text", ""), students)
        if len(hits) != 1 and p.get("head_text"):  # the name strip read before the page (clearer for names at the top)
            strip, strip_conf = fitting_students(p["head_text"], [s for s in students if not hits or s["id"] in hits])
            if strip:
                hits, conf = strip, strip_conf
        sid = hits[0] if len(hits) == 1 else None
        if len(hits) > 1:
            tied[p["id"]] = hits
            p["group"] = None  # a group could take it along to a third pupil
        if sid:
            p.update(student_id=sid, sorted_by="name", confidence=conf, match=None)
        elif p.get("sorted_by") in ("name", "assumed", "handwriting", "handwriting+ai"):
            p.update(student_id=None, sorted_by=None, match=None)
    # 2) fingerprints (cached on the page)
    for p in pages:
        if not p.get("hw") and not p.get("typed"):  # typed pages have no handwriting – they are never compared
            path = path_of(p)  # None: the page was deleted while the others were measured
            p["hw"] = features(path, p.get("lines")) if path else None
    known = [p for p in pages if p.get("student_id") and p.get("hw")]
    open_ = [p for p in pages if _free(p) and not p.get("typed")]  # an unnamed typed page: the teacher
    if not open_:
        return pages
    if not known:
        _groups([p for p in open_ if p["id"] not in tied], spreads([p["hw"] for p in pages if p.get("hw")]))
        return pages
    spread = spreads([p["hw"] for p in pages if p.get("hw")])
    ordered = sorted(pages, key=lambda p: p["order"])
    before, after = _block_neighbours(ordered, tied)
    for k, u in enumerate(open_):
        if cancel and cancel():
            break
        if report:
            report(step="grouping", i=k, n=len(open_))
        scores = {}
        for sid in {p["student_id"] for p in known if u["id"] not in tied or p["student_id"] in tied[u["id"]]}:
            mine = [p for p in known if p["student_id"] == sid]
            dist = min(distance(u["hw"], p["hw"], spread) for p in mine) if u.get("hw") else 3.0
            cont = max(continues(p.get("text", ""), u.get("text", "")) for p in mine)
            score = math.exp(-dist) + order_bonus(sid, before.get(u["id"]), after.get(u["id"])) + 0.18 * cont
            best_page = min(mine, key=lambda p: distance(u["hw"], p["hw"], spread) if u.get("hw") else 0)
            scores[sid] = (score, dist, best_page)
        if not scores:  # none of the pupils the name fits has a page to compare with
            u.update(student_id=None, sorted_by=None, match=None)
            continue
        ranked = sorted(scores.items(), key=lambda kv: -kv[1][0])
        top_sid, (top, top_dist, top_page) = ranked[0]
        second = ranked[1][1][0] if len(ranked) > 1 else 0.0
        clear = top >= 0.75 and top - second > 0.18  # only sure cases automatically – never guess
        if not clear:
            ollama.notice("nt_hand_close", score=round(top, 2), margin=round(top - second, 2))
        if clear:
            u.update(student_id=top_sid, sorted_by="handwriting", confidence=round(min(0.99, top), 2),
                     match={"page": top_page["id"], "by": "handwriting", "margin": round(top - second, 2)})
            continue
        # 3) close call → the vision model compares side by side – but only between PLAUSIBLE writers.
        #    (Tests: it confidently matched clearly different handwriting; measurable differences win.)
        plausible = [c for c in ranked[:3] if c[1][0] >= 0.55]
        if model and plausible:
            cand = plausible
            try:
                verdict = referee(model, (path_of(u), u.get("lines")),
                                  [(path_of(c[1][2]), c[1][2].get("lines")) for c in cand], cancel=cancel)
            except Exception:
                verdict = {"index": None}
            if verdict.get("index") is not None and verdict.get("confidence", 0) >= 0.55:
                sid, (sc, _, pg) = cand[verdict["index"]]
                u.update(student_id=sid, sorted_by="handwriting+ai", confidence=round(verdict["confidence"], 2),
                         match={"page": pg["id"], "by": "handwriting+ai", "reason": verdict.get("reason", "")})
                continue
        u.update(student_id=None, sorted_by=None, confidence=round(top, 2),
                 match={"suggest": top_sid if top >= 0.45 else None, "page": top_page["id"], "by": "unsure"})
    _groups([p for p in pages if _free(p) and p["id"] not in tied], spread)
    return pages


def _free(p: dict) -> bool:
    """Sorting may still give this page to a pupil: it has none, and the teacher did not take it off one."""
    return not p.get("student_id") and not p.get("taken_off")


def doc_key(p: dict) -> str | None:
    """Typed pages of one file belong together: the file's id (older pages: the file name)."""
    return (p.get("doc") or "name:" + p.get("original", "")) if p.get("typed") else None


def _typed_documents(pages: list[dict], students: list[dict]) -> None:
    """A Word/PDF/text file is one pupil's work: the pupil the teacher gave it (or its file name names) keeps all its
    pages; otherwise the name at the top of its first page decides for every page – never a word further down, and
    never page by page (page 2 of Lena's essay does not start with her name)."""
    from .assess import fitting_students
    docs: dict[str, list[dict]] = {}
    for p in sorted(pages, key=lambda p: p["order"]):
        if k := doc_key(p):
            docs.setdefault(k, []).append(p)
    for group in docs.values():
        fixed = next((p for p in group if p.get("student_id") and p.get("sorted_by") in ("teacher", "group", "file")), None)
        if fixed:
            for p in group:
                if p.get("student_id") != fixed["student_id"]:
                    p.update(student_id=fixed["student_id"], sorted_by=fixed["sorted_by"],
                             confidence=fixed.get("confidence"), match=None)
            continue
        if any(p.get("taken_off") for p in group):  # the teacher took the file off a pupil: only they assign it again
            continue
        first = group[0]
        hits, conf = fitting_students(first.get("text", ""), students)
        by = "name"
        if len(hits) != 1:  # no name in the text: the file name ("Lena_Schmidt.docx")
            from .typed import name_hint
            among = [s for s in students if not hits or s["id"] in hits]  # the name in the text fits several: one of them
            hits, conf = fitting_students(name_hint(Path(first.get("original", ""))), among)
            by = "file"
        sid = hits[0] if len(hits) == 1 else None
        for p in group:
            if sid:
                p.update(student_id=sid, sorted_by=by, confidence=conf, match=None)
            elif p.get("sorted_by") in ("name", "assumed", "handwriting", "handwriting+ai"):
                p.update(student_id=None, sorted_by=None, match=None)


ORDER_PREV = 0.25   # the page follows this pupil's pages in the upload (one block per pupil, name on the first page)
ORDER_SANDWICH = 0.4  # … and the next page with a pupil is the same pupil's: inside their block


def _block_neighbours(ordered: list[dict], tied=()) -> tuple[dict, dict]:
    """For every page without a pupil: the pupil of the nearest assigned page before it and after it (upload order).
    A page with a name that fits several pupils begins a block of its own."""
    before, after, last = {}, {}, None
    for p in ordered:
        if p.get("student_id"):
            last = p["student_id"]
        elif p["id"] in tied:
            last = None
        else:
            before[p["id"]] = last
    last = None
    for p in reversed(ordered):
        if p.get("student_id"):
            last = p["student_id"]
        elif p["id"] in tied:
            last = None
        else:
            after[p["id"]] = last
    return before, after


def order_bonus(sid: str, prev_sid: str | None, next_sid: str | None) -> float:
    if sid != prev_sid:
        return 0.0  # a block starts with the name: the pupil AFTER an unnamed page is not a hint
    return ORDER_SANDWICH if next_sid == sid else ORDER_PREV


def _groups(open_pages: list[dict], spread: dict, limit: float = 0.45) -> None:
    """Pages without a pupil but with the same handwriting form a group ("Unbekannt A")."""
    for p in open_pages:
        p.pop("group", None)
    letter = 0
    for p in open_pages:
        if p.get("group") or not p.get("hw"):
            continue
        members = [q for q in open_pages if q is not p and q.get("hw") and not q.get("group")
                   and distance(p["hw"], q["hw"], spread) < limit]
        if members:
            g = chr(65 + letter % 26)
            letter += 1
            for q in [p] + members:
                q["group"] = g


def propagate(pages: list[dict], page_id: str, student_id: str | None) -> int:
    """Teacher assigned one page of a group → the rest of the group follows. A typed page: its whole file follows."""
    src = next((p for p in pages if p["id"] == page_id), None)
    if src and (k := doc_key(src)):
        same = [p for p in pages if p is not src and doc_key(p) == k]
        for p in same:
            p.update(student_id=student_id, sorted_by=src.get("sorted_by"), taken_off=src.get("taken_off", False), match=None)
            p.pop("pos", None), p.pop("pos_by", None)
        return len(same)
    g = src.get("group") if src else None
    if not g:
        return 0
    n = 0
    for p in pages:
        if p is not src and p.get("group") == g and _free(p):
            p.update(student_id=student_id, sorted_by="group", match={"page": page_id, "by": "group"})
            n += 1
    for p in pages:
        if p.get("group") == g:
            p.pop("group", None)
    return n
