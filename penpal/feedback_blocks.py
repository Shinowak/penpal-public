"""Building blocks for the feedback sheet beyond the fixed ones (overall, strengths/next steps, language).

The teacher puts the feedback together: in "Adjust sheet" every block can be swapped for another or added.
Three kinds:
  ai      – written together with the overall feedback (one AI call), in the teacher's tone and language
  auto    – worked out from the results, no AI (traffic lights per task)
  manual  – space for the teacher (own note, parents' signature)
For blocks added after assessing, write() fills them in for pupils already assessed (one short call each)."""
from __future__ import annotations

import json

from . import privacy

# id → kind, what the AI writes (instruction), and the JSON shape of the answer
CATALOG: dict[str, dict] = {
    "stars_wish": {"kind": "ai", "ask": "stars_wish: object {stars: exactly 2 short things done well, wish: 1 concrete wish for next time}",
                   "schema": {"type": "object", "properties": {"stars": {"type": "array", "items": {"type": "string"}},
                                                                "wish": {"type": "string"}}, "required": ["stars", "wish"]}},
    "goal": {"kind": "ai", "ask": "goal: ONE concrete, achievable goal for the next test (one sentence)",
             "schema": {"type": "string"}},
    "practice": {"kind": "ai", "ask": "practice: 2–3 concrete exercises or learning tips that fit the weaknesses of THIS work",
                 "schema": {"type": "array", "items": {"type": "string"}}},
    "question": {"kind": "ai", "ask": "question: one open question that makes the pupil think further about the topic",
                 "schema": {"type": "string"}},
    "self_check": {"kind": "ai", "ask": "self_check: 3 short yes/no questions the pupil can check before handing in next time",
                   "schema": {"type": "array", "items": {"type": "string"}}},
    "best_sentence": {"kind": "ai", "ask": "best_sentence: object {quote: the pupil's strongest sentence, copied WORD FOR WORD from the text, "
                      "why: one sentence why it is strong}", "schema": {"type": "object", "properties": {"quote": {"type": "string"},
                      "why": {"type": "string"}}, "required": ["quote", "why"]}},
    "improve": {"kind": "ai", "ask": "improve: object {before: one weak sentence copied WORD FOR WORD from the pupil's text, after: the same "
                "sentence improved in content and wording, still in a pupil's voice}", "schema": {"type": "object", "properties": {
                "before": {"type": "string"}, "after": {"type": "string"}}, "required": ["before", "after"]}},
    "model_answer": {"kind": "ai", "ask": "model_answer: object {task: the id of the part with the lowest score, answer: a short model answer "
                     "(3–5 sentences) to that part, based on the marking scheme, as a pupil of this year could write it}",
                     "schema": {"type": "object", "properties": {"task": {"type": "string"}, "answer": {"type": "string"}},
                                "required": ["task", "answer"]}},
    "terms": {"kind": "ai", "ask": "terms: object {used: technical terms the pupil used correctly, missing: technical terms that were "
              "expected but missing or used wrongly} – at most 6 each", "schema": {"type": "object", "properties": {
              "used": {"type": "array", "items": {"type": "string"}}, "missing": {"type": "array", "items": {"type": "string"}}},
              "required": ["used", "missing"]}},
    "rule": {"kind": "ai", "language": True, "ask": "rule: object {rule: the ONE spelling or grammar rule behind the pupil's most frequent "
             "language mistake, in simple words, example: the pupil's own wrong word or phrase and the corrected form}",
             "schema": {"type": "object", "properties": {"rule": {"type": "string"}, "example": {"type": "string"}}, "required": ["rule", "example"]}},
    "criteria_kids": {"kind": "ai", "ask": "criteria_kids: for each assessment criterion of this test one sentence in words a pupil of this "
                      "year understands: what the work showed and what is still missing (format 'Criterion: sentence')",
                      "schema": {"type": "array", "items": {"type": "string"}}},
    "target_lang": {"kind": "ai", "ask": "target_lang: 2–3 sentences of feedback written in {target} (not in the feedback language), simple and "
                    "encouraging", "schema": {"type": "string"}},
    "traffic": {"kind": "auto"},       # 🟢 ≥ 75 %, 🟡 ≥ 50 %, 🔴 below – per task, from the points
    "next_grade": {"kind": "auto"},    # "3 more points would have been a 2" – from the grading key
    "smileys": {"kind": "auto"},       # 😊 🙂 😐 per criterion (or per task), for younger classes
    "checklist": {"kind": "auto"},     # the marking scheme's expectations: ✓ ½ ✗ – from the assessment checklist
    "self_assess": {"kind": "manual"},  # empty boxes: the pupil rates their own work before getting it back
    "correction": {"kind": "manual"},  # room for the correction, naming the tasks to correct
    "link": {"kind": "manual"},        # a link to practice material, set once per test
    "teacher_note": {"kind": "manual"},  # the teacher's own words (typed in PenPal or written by hand on the print)
    "parents": {"kind": "manual"},     # "Noted:" signature line for parents
}
IDS = list(CATALOG)


def ai_blocks(layout: list[dict], template: dict | None = None) -> list[str]:
    """The AI blocks the teacher switched on in the sheet layout ('rule' only where language is assessed)."""
    lang_off = (template or {}).get("language", {}).get("mark_errors") is False
    return [f["id"] for f in layout or [] if f.get("on") and CATALOG.get(f["id"], {}).get("kind") == "ai"
            and not (lang_off and CATALOG[f["id"]].get("language"))]


LANG_NAMES = {"de": "German", "en": "English", "fr": "French"}


def target_language(feedback_lang: str) -> str:
    """The second language for 'target_lang': English, or French if the feedback itself is in English."""
    return "French" if feedback_lang == "en" else "English"


def prompt_lines(ids: list[str], feedback_lang: str = "de") -> str:
    return "".join(f"- {CATALOG[i]['ask'].replace('{target}', target_language(feedback_lang))}.\n" for i in ids if i in CATALOG)


def schema_props(ids: list[str]) -> dict:
    return {i: CATALOG[i]["schema"] for i in ids if i in CATALOG and "schema" in CATALOG[i]}


def parse(res: dict, ids: list[str]) -> dict:
    """The AI's answer for these blocks, cleaned: lists without empty entries, at most 5."""
    out = {}
    for i in ids:
        v = res.get(i)
        if isinstance(v, list):
            out[i] = [str(x).strip() for x in v if str(x).strip()][:5]
        elif isinstance(v, dict):
            out[i] = {k: ([str(x).strip() for x in w if str(x).strip()][:6] if isinstance(w, list) else str(w).strip())
                      for k, w in v.items()}
        elif isinstance(v, str) and v.strip():
            out[i] = v.strip()
    return out


def with_own_words(blocks: dict, text: str, parts: list[str]) -> tuple[dict, bool]:
    """The AI read the pupil's text without names: what it quotes gets the pupil's own words back. A quote with a name
    that is not in the text is left out rather than handed out with ▇▇▇, and so is a better version where it is not certain who is meant – (blocks, was one left out)."""
    out, lost = dict(blocks), False
    best, imp = out.get("best_sentence") or {}, out.get("improve") or {}
    if privacy.MASK in json.dumps(best, ensure_ascii=False):
        quote = privacy.original_words(text, best.get("quote"), parts) if privacy.MASK in best.get("quote", "") else best.get("quote")
        why = best.get("why") or ""
        out["best_sentence"] = {"quote": quote, "why": "" if privacy.MASK in why else why} if quote else {}
        lost = not quote
    if privacy.MASK in json.dumps(imp, ensure_ascii=False):
        before = privacy.original_words(text, imp.get("before"), parts) if privacy.MASK in imp.get("before", "") else imp.get("before")
        # who is meant in the better version must be certain: another pupil's name there would be worse than no block
        after = privacy.same_places(before, imp.get("after") or "", parts, imp["before"]) if before else None
        out["improve"], lost = ({"before": before, "after": after}, lost) if after else ({}, True)
    return out, lost


def traffic(parts: list[dict], results: dict) -> list[tuple[str, str, int]]:
    """[(task id, light, percent)] – 🟢 at least 75 %, 🟡 at least 50 %, 🔴 below."""
    rows = []
    for p in parts:
        r = (results or {}).get(p["id"])
        if not r or r.get("percent") is None:
            continue
        pct = round(r["percent"])
        rows.append((p["id"], "🟢" if pct >= 75 else "🟡" if pct >= 50 else "🔴", pct))
    return rows


def next_grade(points: float | None, max_points: float, scale: dict) -> dict | None:
    """'3 more points would have been a 2': the next better step of a grading key with percent thresholds, from the
    exact points (the percentage shown is rounded, #236). None for the best grade or scales without steps."""
    if points is None or scale.get("kind") != "percent" or not max_points:
        return None
    better = [(lab, lo) for lab, lo in scale.get("steps", []) if lo > points / max_points * 100 + 1e-9]
    if not better:
        return None
    lab, lo = min(better, key=lambda x: x[1])
    import math
    need = math.ceil((lo / 100 * max_points - points) * 2 - 1e-9) / 2  # in half points
    return {"grade": lab, "points": max(0.5, need)}


def smiley(percent: float) -> str:
    return "😊" if percent >= 75 else "🙂" if percent >= 50 else "😐"


def write(model: str, transcript: str, parts_result: dict, template: dict, ids: list[str], feedback_lang: str,
          address: str, rules: str = "", **kw) -> dict:
    """Blocks added after assessing: written for one pupil from the text and the results already there."""
    from . import assess, ollama
    ids = [i for i in ids if CATALOG.get(i, {}).get("kind") == "ai"]
    if not ids:
        return {}
    summary = json.dumps({k: {"points": v.get("points"), "positives": v.get("positives"), "negatives": v.get("negatives")}
                          for k, v in (parts_result or {}).items()}, ensure_ascii=False)
    prompt = ("Write these parts of the feedback for this pupil's test.\n"
              + (assess.guidance(template).strip() + "\n" if assess.guidance(template) else "")
              + f"Results per part: {summary}\n\n" + prompt_lines(ids, feedback_lang) + "\n--- PUPIL'S TEXT ---\n" + transcript)
    schema = {"type": "object", "properties": schema_props(ids), "required": ids}
    res = ollama.chat_json(model, [{"role": "system", "content": assess._sys(feedback_lang, address, rules)},
                                   {"role": "user", "content": prompt}], schema, **kw)
    return parse(res, ids)
