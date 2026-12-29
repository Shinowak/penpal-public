"""Builds an invented demo library for screenshots (README, docs): one History class with made-up pupils, handwritten
pages, read lines, a checklist assessment and a conversation – no real pupil data, no AI needed: the assessments and answers
are written by hand as examples. Not part of the app.
    .venv/bin/python tools/ui/demo_library.py <empty folder> <handwriting font .ttf> [en|de]
Prints the ids as JSON, with a finding for "Check consistency" (shown only where a picture needs it).
Then: PP_SETTINGS='{"library": "<folder>", "language": "en"}' .venv/bin/python tools/ui/bridge.py (see shots.sh)."""
import io
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

lib, font_path = Path(sys.argv[1]).resolve(), sys.argv[2]
LANG = sys.argv[3] if len(sys.argv) > 3 else "en"
lib.mkdir(parents=True, exist_ok=True)
cfg = Path(tempfile.mkdtemp(prefix="ppdemo-"))
(cfg / "penpal").mkdir()
(cfg / "penpal" / "settings.json").write_text(json.dumps({"library": str(lib), "language": LANG, "setup_done": True}))
os.environ["XDG_CONFIG_HOME"] = str(cfg)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from demo_texts import TEXTS  # noqa: E402

from penpal import library  # noqa: E402
from penpal.app import Api  # noqa: E402
from penpal.transcribe import lines_to_text  # noqa: E402

random.seed(7)
D = TEXTS[LANG]
api = Api()
assert library.root().resolve() == lib, "the demo must never write into the teacher's own library"
LENA, TOMAS, SOFIA, ANNA, JONAS = "Lena Moreau", "Tomás Ferreira", "Sofia Lindqvist", "Anna Kowalski", "Jonas Berg"
c = api.create_class(D["class"], "history", "S5", "es-s4-6", "\n".join([LENA, TOMAS, SOFIA, ANNA, JONAS, "Matteo Rossi"]),
                     color="#2F6FDE", system="es", level="s4-7", school_type="europaeisch", text_language=LANG)
a = library.get_assignment(api.create_assignment(c["id"], D["title"], "2026-11-24")["id"])
parts = a["template"]["blocks"][0]["parts"]
for part, most, key in zip(parts, (30, 70), ("A1", "A2"), strict=False):
    part.update(title=D[key]["title"], max=most, task=D[key]["task"], expectations="\n".join(D[key]["expect"]))
a["template"]["teacher_focus"] = D["guidance"]
library.save_assignment(a)
F = ImageFont.truetype(font_path, 58)


def page(lines):
    """A lined A4 sheet with the lines written in 'handwriting'; returns the JPEG and the line boxes (0..1)."""
    W, H = 1240, 1754
    img = Image.new("RGB", (W, H), (250, 248, 241))
    d = ImageDraw.Draw(img)
    for y in range(210, H - 80, 82):
        d.line([(90, y), (W - 90, y)], fill=(196, 210, 228), width=2)
    d.line([(150, 0), (150, H)], fill=(232, 170, 170), width=2)
    out, y = [], 210 - 70
    for t in lines:
        y += 82
        if not t:
            continue
        x = 175 + random.randint(-6, 10)
        d.text((x, y + random.randint(-4, 3)), t, font=F, fill=(28, 46, 120))
        w = d.textlength(t, font=F)
        out.append({"text": t, "box": [round(x / W, 4), round((y + 6) / H, 4), round((x + w) / W, 4),
                                       round((y + 70) / H, 4)]})
    buf = io.BytesIO()
    img.rotate(random.uniform(-0.6, 0.6), fillcolor=(250, 248, 241), resample=Image.BICUBIC).save(buf, "JPEG",
                                                                                                    quality=88)
    return buf.getvalue(), out


def add(name, lines, status):
    """The photo of one pupil with the text that was read from it."""
    jpg, boxes = page(lines)
    p = library.add_page(a, Path(f"{name.split()[0].lower()}-1.jpg"), jpg)
    p.update(student_id=ids[name], status="read", lines=boxes, text=lines_to_text(boxes), detected_name=name)
    sub = library.submission(a, ids[name])
    sub["pages"], sub["transcript"], sub["transcript_status"] = [p["id"]], p["text"], status
    return sub


a = library.get_assignment(a["id"])
ids = {s["name"]: s["id"] for s in library.get_class(c["id"])["students"]}
for name, w in D["assessed"].items():
    sub = add(name, w["lines"], "checked")
    judged = {}
    for key, (points, rows) in w["checks"].items():
        assert all(q in " ".join(sub["transcript"].split()) for _, q, _ in rows if q), f"quote not in the text of {name}"
        checks = [{"expectation": x, "status": s, "ai_status": s, "quote": q, "note": n}
                  for x, (s, q, n) in zip(D[key]["expect"], rows, strict=True)]
        judged[key] = {"ai_points": points, "points": points, "mode": "checklist", "checks": checks, "comment": w["comment"][key],
                       "ai_comment": w["comment"][key], "positives": [], "negatives": []}
    sub["assessment"] = {"parts": judged, "feedback": w["feedback"] | {"ai": {"overall": w["feedback"]["overall"]}},
                         "text_hash": library.text_hash(sub["transcript"])}
    sub["teacher_first"] = {"grade": None, "note": w["first"], "at": 1795900000}
for name in (ANNA, JONAS):  # read, not yet checked
    add(name, D["short"], "auto")
library.submission(a, ids[LENA])["confirmed"] = True
question, answer, reason = D["chat"]
library.submission(a, ids[TOMAS])["session"] = {"id": "demo0001", "events": [], "seen": {}, "chat": [
    {"role": "user", "content": question, "at": time.time()},
    {"role": "assistant", "content": answer, "at": time.time(), "tools": [{"name": "pupil_work", "args": {"pupil": TOMAS}}],
     "changes": [{"id": "demo0002", "sid": ids[TOMAS], "status": "open", "reason": reason, "confirmed": False, "kind": "points",
                  "task": "A2", "keys": ["A2"], "before": 28, "after": 32}]}]}
library.save_assignment(a)
a = library.get_assignment(a["id"])
results = api.get_assignment(a["id"])["results"]
for name, w in D["assessed"].items():  # the comparison with the first impression belongs to the grade as it is now
    library.submission(a, ids[name])["assessment"]["deviation"] = {
        "for": [None, w["first"]], "ai_label": results[ids[name]]["checklist"]["label"], "gap": None, "summary": w["compare"], "points": []}
library.save_assignment(a)


def side(name):
    r = next(x for x in library.get_assignment(a["id"])["submissions"][ids[name]]["assessment"]["parts"]["A2"]["checks"]
             if x["expectation"] == D["A2"]["expect"][1])
    return {"sid": ids[name], "status": r["status"], "quote": r["quote"], "note": r["note"]}


flag = {"part": "A2", "expectation": D["A2"]["expect"][1], "reason": D["consistency"]["reason"], "recommend": "favor",
        "options": D["consistency"]["options"], "a": side(TOMAS), "b": side(SOFIA)}
print(json.dumps({"class": c["id"], "assignment": a["id"], "pupils": ids, "consistency": {"flags": [flag], "checked": 7}}))
