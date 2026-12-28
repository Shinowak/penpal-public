"""Builds an invented demo library for screenshots (README, docs): one History class with made-up pupils, handwritten
pages, read lines and a checklist assessment – no real pupil data, no AI needed. Not part of the app.
    .venv/bin/python tools/ui/demo_library.py <empty folder> <handwriting font .ttf>
Then: PP_SETTINGS='{"library": "<folder>", "language": "en"}' .venv/bin/python tools/ui/bridge.py (see shots.sh)."""
import io
import json
import os
import random
import sys
import tempfile
from pathlib import Path

lib, font_path = Path(sys.argv[1]).resolve(), sys.argv[2]
lib.mkdir(parents=True, exist_ok=True)
cfg = Path(tempfile.mkdtemp(prefix="ppdemo-"))
(cfg / "penpal").mkdir()
(cfg / "penpal" / "settings.json").write_text(json.dumps({"library": str(lib), "language": "en", "setup_done": True}))
os.environ["XDG_CONFIG_HOME"] = str(cfg)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from penpal import library  # noqa: E402
from penpal.app import Api  # noqa: E402
from penpal.transcribe import lines_to_text  # noqa: E402

random.seed(7)
api = Api()
PUPILS = ["Lena Moreau", "Tomás Ferreira", "Anna Kowalski", "Jonas Berg", "Sofia Lindqvist", "Matteo Rossi"]
c = api.create_class("History S5", "history", "S5", "es-s4-6", "\n".join(PUPILS), color="#2F6FDE", system="es",
                     level="s4-7", school_type="europaeisch", text_language="en")
a = api.create_assignment(c["id"], "Test: The Industrial Revolution", "2026-11-24")

A1 = ["Names the steam engine as a key invention", "Explains why coal and iron mattered for factories",
      "Gives a reason why Britain industrialised first"]
A2 = ["Uses the source (factory report, 1833) correctly", "Describes working conditions of children",
      "Weighs positive and negative effects", "Reaches a justified judgement"]
a = library.get_assignment(a["id"])
parts = a["template"]["blocks"][0]["parts"]
parts[0].update(title="Causes", max=30, task="Explain why the Industrial Revolution began in Britain.",
                expectations="\n".join(A1))
parts[1].update(title="Source analysis", max=70,
                task="Analyse the factory report (1833) and judge the effects of industrialisation on children.",
                expectations="\n".join(A2))
library.save_assignment(a)

TEXTS = {
    "Lena Moreau": ["Task 1", "The Industrial Revolution began in Britain because",
                    "it had a lot of coal and iron near the rivers.",
                    "The steam engine by James Watt made factories",
                    "independent from water power. Britain also had",
                    "colonies, so there was money and a big market.", "",
                    "Task 2", "The factory report of 1833 shows that children",
                    "worked up to 12 hours a day in the cotton mills.",
                    "They were beaten when they fell asleep. On the",
                    "other hand families needed the wages. In my",
                    "opinion the effects on children were mostly",
                    "negative, because they had no school and got ill."],
    "Tomás Ferreira": ["Task 1", "Britain had coal and iron and the steam engine.",
                       "Factorys could be build everywhere.", "",
                       "Task 2", "In the source children work very long.",
                       "It was hard and dangerous for them. Some",
                       "children died. I think it was bad."],
}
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


def check(text, status, quote="", note=""):
    return {"expectation": text, "status": status, "ai_status": status, "quote": quote, "note": note}


ASSESS = {
    "Lena Moreau": ({"A1": (27, [check(A1[0], "full", "The steam engine by James Watt made factories"),
                                 check(A1[1], "full", "it had a lot of coal and iron near the rivers."),
                                 check(A1[2], "partial", "colonies, so there was money and a big market.",
                                       "Reason named, the link to trade only hinted at.")]),
                     "A2": (56, [check(A2[0], "full", "The factory report of 1833 shows that children"),
                                 check(A2[1], "full", "worked up to 12 hours a day in the cotton mills."),
                                 check(A2[2], "partial", "On the other hand families needed the wages.",
                                       "Only one positive effect, not developed."),
                                 check(A2[3], "full", "In my opinion the effects on children were mostly")])},
                    {"overall": "You explain the causes clearly and use the source with precise details. Your "
                                "judgement is well founded; weigh the positive side a little more next time.",
                     "strengths": ["Precise use of the source", "Clear judgement with a reason"],
                     "development": ["Develop both sides before judging"]}),
    "Tomás Ferreira": ({"A1": (15, [check(A1[0], "full", "Britain had coal and iron and the steam engine."),
                                    check(A1[1], "partial", "Factorys could be build everywhere.",
                                          "Named, but not explained."),
                                    check(A1[2], "missing", "", "No reason why Britain was first.")]),
                        "A2": (28, [check(A2[0], "partial", "In the source children work very long.",
                                          "No details from the source."),
                                    check(A2[1], "full", "It was hard and dangerous for them."),
                                    check(A2[2], "missing", "", "Only negative effects."),
                                    check(A2[3], "partial", "I think it was bad.", "Judgement without a reason.")])},
                       {"overall": "You know the key invention and see that child labour was dangerous. Use "
                                   "details from the source and give reasons for your judgement.",
                        "strengths": ["Knows the key invention"],
                        "development": ["Quote the source", "Give reasons", "Spelling: factories, built"]}),
}

PART_NOTE = {
    "Lena Moreau": {"A1": "Steam engine, coal and iron explained; the colonies only hinted at as a reason.",
                    "A2": "Precise details from the report and a clear judgement; the positive side stays short."},
    "Tomás Ferreira": {"A1": "Key invention named; why Britain came first is missing.",
                       "A2": "The source is hardly used and the judgement has no reason."},
}
a = library.get_assignment(a["id"])
cls = library.get_class(c["id"])
ids = {s["name"]: s["id"] for s in cls["students"]}
for name, lines in TEXTS.items():
    jpg, boxes = page(lines)
    p = library.add_page(a, Path(f"{name.split()[0].lower()}-1.jpg"), jpg)
    p.update(student_id=ids[name], status="read", lines=boxes, text=lines_to_text(boxes), detected_name=name)
    sub = library.submission(a, ids[name])
    sub["pages"] = [p["id"]]
    sub["transcript"], sub["transcript_status"] = p["text"], "checked"
    res, fb = ASSESS[name]
    sub["assessment"] = {"parts": {k: {"ai_points": pts, "points": pts, "mode": "checklist", "checks": ch,
                                       "comment": PART_NOTE[name][k], "ai_comment": PART_NOTE[name][k],
                                       "positives": [], "negatives": []}
                                   for k, (pts, ch) in res.items()},
                         "feedback": fb | {"ai": {"overall": fb["overall"]}}, "text_hash": library.text_hash(sub["transcript"])}
a["template"]["teacher_focus"] = ("Source work counts most: details from the report and a reasoned judgement. "
                                  "Spelling hardly. Encourage the weaker ones.")
for name, note in (("Lena Moreau", "Strong source work, judgement convincing."),
                   ("Tomás Ferreira", "Knows the basics, hardly uses the source.")):
    library.submission(a, ids[name])["teacher_first"] = {"grade": None, "note": note, "at": 1795900000}
sub = library.submission(a, ids["Lena Moreau"])
sub["confirmed"] = True
for name in ("Anna Kowalski", "Jonas Berg"):  # read, not yet checked
    jpg, boxes = page(["Task 1", "The steam engine and coal were important", "for the first factories in Britain."])
    p = library.add_page(a, Path(f"{name.split()[0].lower()}-1.jpg"), jpg)
    p.update(student_id=ids[name], status="read", lines=boxes, text=lines_to_text(boxes))
    s = library.submission(a, ids[name])
    s["pages"], s["transcript"], s["transcript_status"] = [p["id"]], p["text"], "auto"
library.save_assignment(a)
print(json.dumps({"class": c["id"], "assignment": a["id"], "pupils": ids}))
