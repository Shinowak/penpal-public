"""Language is assessed by the AI only in typed work (#296). While reading handwriting it corrects many of the pupils' own
spelling mistakes; what is missing from the text can be neither marked nor counted, and a proposal would be too good. So for
handwritten work: no error marks, no deduction, and a scored language area or the language criteria of an official grid are
left open for the teacher, who judges them from the photo. Decided per submission, here and nowhere else."""
from __future__ import annotations

import re

# titles of the European Schools' grids (en, de, fr). 'Grammar' and 'Etymology' of Latin and Greek ask for knowledge – not meant
_ABOUT = re.compile(r"accuracy|style|writing|expression|quality of expression|.*\buse of language|schreiben|ausdruck\w*|sprach\w+"
                    r"|qualité de l.expression|expression écrite|correction\b.*|langue\b.*|richesse\b.*", re.I)


def about_language(criterion: dict) -> bool:
    """Is this criterion of an official grid about the pupil's language (not content or structure)?"""
    return bool(_ABOUT.fullmatch((criterion.get("title") or "").strip()))


def handwritten(a: dict, sub: dict) -> bool:
    typed = {p["id"]: bool(p.get("typed")) for p in a.get("pages") or []}
    return any(not typed.get(pid) for pid in sub.get("pages") or [])


def by_teacher(a: dict, sub: dict) -> set[str]:
    """The ids of the criteria and language categories the AI leaves open in this submission."""
    if not handwritten(a, sub):
        return set()
    return {p["id"] for b in a["template"].get("blocks") or [] for p in b.get("parts") or []
            if b["kind"] == "grades" or b.get("grid") and about_language(p)}


def for_ai(a: dict, sub: dict, template: dict | None = None) -> dict:
    """The template as the AI may assess this submission: for handwriting without everything about language."""
    tpl = template or a["template"]
    if not handwritten(a, sub):
        return tpl
    mine = by_teacher(a, sub)
    blocks = [b | {"parts": [p for p in b["parts"] if p["id"] not in mine]} if b["kind"] == "parts" else b
              for b in tpl.get("blocks") or [] if b["kind"] != "grades"]
    return tpl | {"language": (tpl.get("language") or {}) | {"mark_errors": False}, "blocks": blocks}


def open_criterion() -> dict:
    return {"points": None, "ai_points": None, "comment": "", "positives": [], "negatives": [], "mode": "grid", "by_teacher": True}


def open_scores(block: dict, prev: dict) -> dict:
    """The categories of a scored language area: what the teacher gave stays, an earlier proposal of the AI does not."""
    out = {}
    for p in block["parts"]:
        old = (prev.get("language_scores") or {}).get(p["id"]) or {}
        new = {"ai_grade": None, "grade": None, "comment": "", "by_teacher": True}
        if not old.get("scale"):  # given on a scale the class no longer has (#236)
            if old.get("grade") != old.get("ai_grade"):
                new["grade"] = old.get("grade")
            if (old.get("comment") or "").strip() != (old.get("ai_comment") or "").strip() and (old.get("by_teacher") or "ai_comment" in old):
                new["comment"] = old.get("comment")
        out[p["id"]] = new
    return out
