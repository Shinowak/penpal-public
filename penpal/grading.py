"""Turns points into percentages and grades, the way the teacher's sheets do it.

  part:   22 / 30 BE = 73 % → 10 NP
  block:  76 / 100 BE = 76 % → 11 NP
  final:  one block → its grade; several blocks (e.g. content 40 % + language 60 %)
          → weighted mean in grade units when the scale is numeric (NP, 0–10, …),
            otherwise weighted mean of percentages.
"""


import math

from . import scales


_numeric_label = scales.number


def grade_units(scale: dict) -> tuple[bool, float]:
    """(can we average grades directly?, best grade value)"""
    if scale["kind"] == "numeric":
        return True, float(scale["max"] if not scale.get("invert") else scale["min"])
    if scale["kind"] == "percent":
        vals = [_numeric_label(s[0]) for s in scale["steps"]]
        if all(v is not None for v in vals) and scale.get("suffix") == "NP":
            return True, max(vals)
    return False, 100.0


def language_labels(scale: dict) -> list[str] | None:
    """The grades a language category is given on a scale without number grades (Noten 1–6, A–FX), best first
    (#44); None where language is graded in the scale's numbers (0–10, 0–15 NP, 1,0–6,0)."""
    if grade_units(scale)[0] or scale["kind"] != "percent":
        return None
    return scales.labels(scale)


def language_value(grade, scale: dict) -> str | float | None:
    """A stored language grade as the class's scale reads it now (#44): on a scale of its own grades (1–6, A–FX) one
    of them, or a number from an older version (0–15); on a number scale a number within it (#236). Anything else – a
    grade of another scale after the class changed its scale – None: not given, so the teacher sees it, never counted
    as 0."""
    if isinstance(grade, bool) or grade is None:
        return None
    if isinstance(grade, (int, float)):
        lo, hi = language_range(scale)
        return float(grade) if lo <= grade <= hi else None
    if language_labels(scale) and grade in language_labels(scale):
        return grade
    return None


def language_given(score: dict | None, scale: dict) -> str | float | None:
    """The language grade of a category that counts on the class's scale; None = not given, also while it is still the
    one of another scale the class had before ('scale', #236)."""
    return language_value(score.get("grade"), scale) if score and not score.get("scale") else None


def language_moves(score: dict, origin: dict, new: dict) -> None:
    """The class got the scale new: a language grade that means something else there is marked with the
    scale it was given on (origin) and no longer counts; back on a scale where it means the same it counts again."""
    grade = score.get("grade")
    if grade is None:
        return
    if isinstance(grade, str):
        same = scales.keeps(grade, origin, new)
    else:  # numbers of a number scale, or the 0–15 every other scale had in older versions
        same = grade_units(origin)[0] == grade_units(new)[0] and grade_range(origin) == grade_range(new)
    if same:
        score.pop("scale", None)
    else:
        score["scale"] = origin["id"]


def language_range(scale: dict) -> tuple[float, float]:
    """(lowest, highest) number a language category can be given on the class's scale."""
    return tuple(sorted(grade_range(scale)))


def language_input(scale: dict) -> dict:
    """What the number field for a language grade accepts in the window."""
    lo, hi = language_range(scale)
    step = scale.get("step") or (10 ** -int(scale.get("decimals", 1)) if scale["kind"] == "numeric" else 1)
    return {"min": lo, "max": hi, "step": step}


def typed_language_grade(grade, scale: dict):
    """A language grade typed by the teacher, brought onto the scale like the own grade (#236): 12 on 0–10 → 10. The
    scale's own grades (2, B) come from a list and stay."""
    if isinstance(grade, bool) or not isinstance(grade, (int, float)):
        return grade
    lo, hi = language_range(scale)
    return scales.round_value(min(hi, max(lo, grade)), scale)


def language_text(score: dict | None, scale: dict, lang: str) -> str:
    """A language grade as written on the sheet; '–' while none is given that counts."""
    return num_text(language_given(score, scale), lang) or "–"


def normalise_label(grade: str | None, scale: dict) -> str | None:
    """A grade typed by the teacher in the spelling of the scale: '7' → '07' (0–15 NP), '7,5' → '7.5', '80' → '80%'."""
    if not grade:
        return grade
    v = _numeric_label(grade)
    if scale["kind"] == "numeric" and v is not None:
        lo, hi = sorted((scale["min"], scale["max"]))
        return scales.describe(scales.round_value(min(hi, max(lo, v)), scale), scale)["label"]  # onto the scale's steps
    return grade if scale["kind"] == "levels" else scales.spelling(grade, scale)


def grade_gap(teacher: str | None, ai: str | None, scale: dict) -> int | None:
    """How many grade steps the checklist result lies BELOW the teacher's first impression (negative: above,
    0: same). None when one of them is missing or cannot be compared."""
    if not teacher or not ai:
        return None
    t, a = scales.place(str(teacher).strip(), scale), scales.place(str(ai).strip(), scale)
    if t is None or a is None:
        return None
    if scale["kind"] != "numeric":
        return a - t
    return int(round((a - t) / (scale.get("step") or (1 if scale["max"] - scale["min"] <= 15 else 5))))


def grade_range(scale: dict) -> tuple[float, float]:
    """(worst, best) grade value – for 1,0–6,0 that is (6, 1), for 0–15 NP (0, 15)."""
    units, best = grade_units(scale)
    if not units:
        return 0.0, 15.0
    if scale["kind"] == "numeric":
        return (float(scale["max"]) if scale.get("invert") else float(scale["min"])), best
    return 0.0, best


_round_half_up = scales.round_half_up


def compute(template: dict, assessment: dict | None, scale: dict) -> dict:
    """Everything the result table needs. Works with partly filled assessments."""
    out = {"parts": {}, "blocks": {}, "final": None}
    if not assessment:
        return out
    by_units, _ = grade_units(scale)
    block_results = []
    missing = []  # parts not assessed yet: the grade is then only provisional
    for b in template["blocks"]:
        if b["kind"] == "parts":
            pts_sum, max_sum, complete = 0.0, 0.0, True
            for p in b["parts"]:
                r = (assessment.get("parts") or {}).get(p["id"])
                if not r or r.get("points") is None:
                    if float(p.get("max") or 0):  # a task without points is not missing in the grade (#269)
                        complete = False
                        missing.append(p["id"])
                    continue
                pct = r["points"] / p["max"] * 100 if p["max"] else 0
                out["parts"][p["id"]] = {"points": r["points"], "max": p["max"], "unit": p.get("unit", "BE"),
                                         "percent": round(pct), "grade": scales.of_points(pct, scale)}
                pts_sum += r["points"]
                max_sum += p["max"]
            if max_sum:
                pct = pts_sum / max_sum * 100
                g = scales.of_points(pct, scale)
                out["blocks"][b["id"]] = {"points": pts_sum, "max": max_sum, "percent": round(pct), "grade": g,
                                          "complete": complete, "weight": b.get("weight", 100)}
                block_results.append((b, scales.on_key(pct, scale), g))
        elif b["kind"] == "grades":
            # every stored grade checked against the class's scale as it is now: one of another scale (the class
            # changed its scale) counts as not yet given – the work is provisional and names it, never 0 % (#44)
            vals = [language_given((assessment.get("language_scores") or {}).get(p["id"]), scale)
                    for p in b["parts"]]
            missing += [p["id"] for p, v in zip(b["parts"], vals) if v is None]
            vals = [v for v in vals if v is not None]
            if vals and language_labels(scale):  # the class's own grades, each at the middle of its step (#44)
                mids = scales.step_mids(scale)
                # a grade of an older version (0–15) still counts, on the straight line it was given on
                pct = sum(mids[v] if isinstance(v, str) else v / 15 * 100 for v in vals) / len(vals)
                g = scales.convert(pct, scale)
                out["blocks"][b["id"]] = {"percent": round(pct), "grade": g,
                                          "complete": len(vals) == len(b["parts"]), "weight": b.get("weight", 0)}
                block_results.append((b, pct, g))
            elif vals:
                mean = sum(vals) / len(vals)
                worst, best = grade_range(scale)
                units, _ = grade_units(scale)  # a language-only work gets band and 'passed' too (#62)
                mid = scales.mid_percent(mean, scale) if units else None  # the middle of its step in the key (#44)
                if mid is not None:
                    pct = mid
                else:
                    pct = (mean - worst) / (best - worst) * 100 if best != worst else 0
                g = (_units_grade(scales.round_value(mean, scale), scale) | {"exact": round(mean, 2)} if units
                     else {"value": round(mean, 2), "label": _fmt_units(mean, scale)})
                out["blocks"][b["id"]] = {"mean": round(mean, 2), "percent": round(pct), "grade": g,
                                          "complete": len(vals) == len(b["parts"]), "weight": b.get("weight", 0)}
                block_results.append((b, pct, g))
    out["criteria"] = criteria_profile(template, out["parts"], scale)
    tasks = [p for b in template["blocks"] if b["kind"] == "parts" for p in b["parts"]]
    out["total"] = {"points": sum(p["points"] for p in out["parts"].values()),  # unassessed tasks count 0 here
                    "max": sum(float(p.get("max") or 0) for p in tasks),
                    "unit": tasks[0].get("unit", "BE") if tasks else "BE"}

    if not block_results:
        return out
    blocks = template.get("blocks") or []
    if len(blocks) > 1 and not sum(float(b.get("weight") or 0) for b in blocks):
        out["no_weights"] = True  # every part weighted 0 – also while a block is not assessed yet (#64)
        return out
    if len(block_results) == 1:
        out["final"] = dict(block_results[0][2])
        out["final"]["percent"] = out["blocks"][block_results[0][0]["id"]]["percent"]  # of the points, not on the key
        return _provisional(_deduct(out, assessment, scale), missing)

    total_w = sum(float(b.get("weight") or 0) for b, _, _ in block_results)
    if not total_w:  # the blocks assessed so far weigh 0, the others are still open: no grade yet, not the worst one
        return out
    if by_units:
        units = []
        for b, pct, g in block_results:
            v = g.get("exact", g.get("value"))  # unrounded – the rounding comes once, on the final grade
            if v is None:
                v = _numeric_label(g.get("label"))
            units.append((float(b.get("weight") or 0), v))
        mean = sum(w * v for w, v in units) / total_w
        value = scales.round_value(mean, scale)  # the same rule as a single block (#42)
        out["final"] = _units_grade(value, scale) | {"exact": round(mean, 2)}
    else:
        pct = sum(float(b.get("weight") or 0) * p for b, p, _ in block_results) / total_w
        out["final"] = scales.convert(pct, scale) | {"percent": round(pct)}
    return _provisional(_deduct(out, assessment, scale), missing)


def _provisional(out: dict, missing: list) -> dict:
    """Parts still unassessed are left out of points AND maximum – the grade of the rest would look final
    (e.g. 2 of 3 tasks well done → a good grade). Mark it, so window, sheet and table can say so."""
    if missing and out.get("final"):
        out["final"].update(complete=False, missing=missing)
    return out


def checklist_grade(template: dict, assessment: dict | None, scale: dict) -> str | None:
    """The checklist grade, 'Note der KI' (ADR 0015): what the checklist gives – never the teacher's own grade, never withheld. The
    measurements compare it with the teacher's grade; provisional while a task is unassessed."""
    return (compute(template, assessment, scale).get("final") or {}).get("label")


_NO_WEIGHTS = {"de": "Keine Note: alle Teile sind mit 0 gewichtet.", "en": "No grade: every part is weighted 0."}
_NO_LEVEL = {"de": ("{n} Abgabe ohne Note", "{n} Abgaben ohne Note", "auf einer Skala mit Kompetenzstufen legt die Lehrkraft die Stufe fest"),
             "en": ("{n} submission without a grade", "{n} submissions without a grade", "on a scale of competence levels the teacher sets the level")}
_PROVISIONAL = {"de": "vorläufig", "en": "provisional"}
_PROVISIONAL_LONG = {"de": "vorläufig – nicht alle Aufgaben bewertet", "en": "provisional – not all tasks assessed"}


def no_level_text(n: int, lang: str = "en") -> str:
    """Assessed works on verbal levels without a level (#236): points never become one, the teacher sets it."""
    one, many, why = _NO_LEVEL.get(lang, _NO_LEVEL["en"])
    return f"{(one if n == 1 else many).format(n=n)}: {why}."


def without_grade_text(n: int, lang: str = "en") -> str:
    """Under the Notenspiegel when grades are withheld (grade suggestion off): '2 Abgaben noch ohne Note (nicht bestätigt)'."""
    if lang == "de":
        return f"{n} {'Abgabe' if n == 1 else 'Abgaben'} noch ohne Note (nicht bestätigt)"
    return f"{n} {'submission' if n == 1 else 'submissions'} without a grade yet (not confirmed)"


def figures_text(n: int, lang: str = "en") -> str:
    """Under the key figures while they hold grades not yet confirmed (#125): median, best and weakest grade and the
    percentage count every shown grade – said once for all of them."""
    if lang == "de":
        return f"Median, beste und schwächste Note und Ø Prozent {proposals_text(n, lang)}"
    return f"Median, best and weakest grade and average percent {proposals_text(n, lang)}"


def proposals_text(n: int, lang: str = "en") -> str:
    """Next to an average that holds grades not yet confirmed (#32): 'inkl. 2 Vorschläge'."""
    if lang == "de":
        return f"inkl. {n} {'Bewertungsvorschlag' if n == 1 else 'Bewertungsvorschläge'}"
    return f"incl. {n} {'proposal' if n == 1 else 'proposals'}"


def not_assessed_text(n: int, lang: str = "en", no_photos: int = 0) -> str:
    """Under the Notenspiegel for pupils without any assessment, so none is silently missing (#32); how many of them
    have no photos yet, so the count fits 'x noch nicht bewertet' in the status line, which counts only texts (#138)."""
    if lang == "de":
        extra = f" ({no_photos} davon ohne Fotos)" if no_photos else ""
        return f"{n} Schüler:in{'' if n == 1 else 'nen'} noch nicht bearbeitet{extra} – ohne Bogen, nicht im Notenspiegel"
    extra = f" ({no_photos} of them without photos)" if no_photos else ""
    return f"{n} {'pupil' if n == 1 else 'pupils'} not worked on yet{extra} – no sheet, not in the grade distribution"


def grade_text(grade: dict | None, scale: dict, lang: str = "en", long: bool = False) -> str:
    """How a grade is written everywhere: '11 NP (2)', '7,5', '(vorläufig)'; the long form adds the performance
    indicator ('7,5 – Gut') for the feedback sheet and the head of the assessment. From S4 the European Schools grade
    is the number – the letters A–FX belong to S1–S3 only (General Rules Art. 59.1, #111); there the label is the
    letter itself."""
    if not grade or not grade.get("label"):
        return "–"
    s = num_text(grade["label"], lang) + (" NP" if scale.get("suffix") == "NP" else "")
    if grade.get("aside"):
        s += f" ({grade['aside']})"
    if long and grade.get("band"):
        s += " – " + (grade.get("band_de") or grade["band"] if lang == "de" else grade["band"])
    if grade.get("complete") is False:
        s += f" ({_provisional_word(lang, long)})"
    return s


def _provisional_word(lang: str, long: bool) -> str:
    """'vorläufig' in a list or table; on the sheet and the head of the assessment also why (Q1 of #74)."""
    words = _PROVISIONAL_LONG if long else _PROVISIONAL
    return words.get(lang, words["en"])


def num_text(x: float | str | None, lang: str) -> str | None:
    """A number or grade label as the teacher reads it, the one place for it (#78): '8.5' in English, '8,5' in
    German. Text that is no number ('n. b.', 'B+') stays as it is."""
    if x is None:
        return None
    s = f"{x:g}" if isinstance(x, (int, float)) else str(x)
    if _numeric_label(s) is None:
        return s
    return s.replace(".", ",") if lang == "de" else s.replace(",", ".")


def suggestion_on(a: dict) -> bool:
    """The assignment's 'grade suggestion' setting (ADR 0015): on unless switched off."""
    return a.get("grade_suggestion", True) is not False


def ai_assessed(sub: dict) -> bool:
    """The AI's step of an assessment (#93): there is an assessment of this submission."""
    return bool(sub.get("assessment"))


def teacher_confirmed(sub: dict) -> bool:
    """The teacher's step of an assessment (#93): confirmed – or graded by the teacher, which counts as confirmed
    until PenPal assesses again: then the own grade stays, but needs the teacher's check once more (#151)."""
    return bool(sub.get("confirmed") or (sub.get("final_override") and not sub.get("override_unchecked")))


def withheld(sub: dict, suggest: bool) -> bool:
    """With the grade suggestion off a grade is shown only once confirmed – or when the teacher set it and checked it
    after the last assessment (ADR 0015, #151)."""
    return not suggest and not teacher_confirmed(sub)


def shown_grade(sub: dict, res: dict, scale: dict, suggest: bool = True, lang: str = "en") -> dict | None:
    """The shown grade (ADR 0015): the teacher's own grade, else the checklist grade – with the grade suggestion
    off only once confirmed; before that 'withheld', written as the points of all tasks ('6 / 20 BE (vorläufig)').
    None while there is no grade at all. state: 'teacher' | 'final' | 'provisional' | 'withheld' | 'no_grade' (every
    part weighted 0 – short and long name the reason, #64)."""
    if sub.get("final_override"):
        label = scales.spelling(sub["final_override"], scale, lang)
        own = num_text(label, lang) + (" NP" if scale.get("suffix") == "NP" else "")
        v = _numeric_label(label)  # the teacher's own grade with its indicator, as PenPal's (#111)
        g = scales.describe(v, scale) if v is not None and scale["kind"] == "numeric" else {}
        long = own + (" – " + (g.get("band_de") or g["band"] if lang == "de" else g["band"]) if g.get("band") else "")
        return {"state": "teacher", "short": own, "long": long, "label": label}
    if res.get("no_weights"):  # every part weighted 0 (#64): the reason stands where the grade would
        why = _NO_WEIGHTS.get(lang, _NO_WEIGHTS["en"])
        return {"state": "no_grade", "label": None, "short": why, "long": why}
    final = res.get("final")
    if not final or not final.get("label"):
        return None
    if withheld(sub, suggest):
        t = res.get("total") or {}
        pts = f"{num_text(t.get('points', 0), lang)} / {num_text(t.get('max', 0), lang)} {t.get('unit', 'BE')}"
        if final.get("complete") is False:
            return {"state": "withheld", "label": None, "short": f"{pts} ({_provisional_word(lang, False)})",
                    "long": f"{pts} ({_provisional_word(lang, True)})"}
        return {"state": "withheld", "label": None, "short": pts, "long": pts}
    provisional = final.get("complete") is False
    return {"state": "provisional" if provisional else "final", "label": final["label"],
            "short": grade_text(final, scale, lang), "long": grade_text(final, scale, lang, long=True),
            # narrow pupil lists: a mark instead of the word, so names keep their room (#106)
            "compact": grade_text(dict(final, complete=None), scale, lang) + " *" if provisional else grade_text(final, scale, lang)}


def for_window(sub: dict, res: dict, scale: dict, suggest: bool, lang: str) -> dict:
    """The result as window, sheet, table and chat show it: every grade already written (short 'text', long 'long')
    and every decision already taken, so they only show (ADR 0015). While the grade is withheld nothing that would
    give it away is sent – no grade, no task or block grade, no criterion band, no marked step; only the checklist
    grade for the first-impression card."""
    shown = shown_grade(sub, res, scale, suggest, lang)
    final = res.get("final") or {}
    hide = bool(shown) and shown["state"] == "withheld"
    out = dict(res, shown=shown, withheld=hide,
               steps={"ai": ai_assessed(sub), "teacher": teacher_confirmed(sub)},  # the pupil list (#94)
               missing=[] if sub.get("final_override") else final.get("missing") or [],  # the confirm question
               checklist={"label": final["label"], "text": grade_text(final, scale, lang)} if final.get("label") else None)
    secret = ("grade", "band", "text", "long")

    def written(x: dict, fallback: str = "") -> dict:
        if hide:
            return {f: v for f, v in x.items() if f not in secret}
        g = x.get("grade")
        return x | ({"text": grade_text(g, scale, lang), "long": grade_text(g, scale, lang, long=True)} if g
                    else {"text": fallback, "long": fallback})
    out["parts"] = {k: written(p) for k, p in (res.get("parts") or {}).items()}
    out["criteria"] = {k: written(c, c.get("band", "")) for k, c in (res.get("criteria") or {}).items()}
    out["blocks"] = {k: written(b) for k, b in (res.get("blocks") or {}).items()}
    if hide:
        out.update(final=None, next_grade=None, mark=None, sheet_result=shown["long"], deduction=None)
        return out
    own = bool(sub.get("final_override"))
    from .feedback_blocks import next_grade  # '3 more points would have been a 2' – on the sheet and in its preview
    tot = res.get("total") or {}
    # only for the checklist grade of one block: the teacher's own grade does not follow from points, and with several
    # blocks, a language deduction or an open task more points do not simply give the next grade (#32, #236)
    plain = len(res.get("blocks") or {}) <= 1 and not final.get("deduction") and final.get("complete") is not False
    nxt = next_grade(tot.get("points"), tot.get("max", 0), scale) if final and not own and plain else None
    out["next_grade"] = nxt and nxt | {"text": num_text(nxt["grade"], lang), "points_text": num_text(nxt["points"], lang)}
    out["mark"] = shown["label"] if own else final.get("label")
    out["sheet_result"] = _sheet_result(res, shown, own, lang)
    out["deduction"] = {"before": final["before"], "points": final["deduction"]} \
        if final.get("deduction") and not own else None
    return out


def _sheet_result(res: dict, shown: dict | None, own: bool, lang: str) -> str | None:
    """The result line of the sheet and its preview: '16 / 20 BE = 80 % → 11 NP (2)'; the points only with one
    block of tasks; the teacher's own grade stands alone – it does not follow from the percentage."""
    if not shown:
        return None
    final = res.get("final") or {}
    if own or final.get("percent") is None:
        return shown["long"]
    content = (res.get("blocks") or {}).get("content")
    pts = f"{num_text(content['points'], lang)} / {num_text(content['max'], lang)} BE = " if content and len(res["blocks"]) == 1 else ""
    return f"{pts}{final['percent']} % → {shown['long']}"


def shown_result(a: dict, sub: dict, scale: dict, lang: str) -> dict:
    """The result of one work as everything shows it (ADR 0015): computed from its assessment, with the
    assignment's grade-suggestion setting."""
    return for_window(sub, compute(a["template"], sub.get("assessment"), scale), scale, suggestion_on(a), lang)


def band_label(band: str, scale: dict, lang: str = "en") -> str:
    """How a band of the European Schools is named to the teacher: in S1–S3 by its letter ('B'); from S4 by its mark
    range and performance indicator ('8,0–8,9 Sehr gut') – never a letter (General Rules Art. 59.1, #111)."""
    bands = scales._ES_BANDS
    i = next((k for k, b in enumerate(bands) if b[0] == band), None)
    if i is None:
        return band
    name = scales.ES_BAND_DE.get(band, bands[i][2]) if lang == "de" else bands[i][2]
    if scale.get("kind") != "numeric":
        return f"{band} – {name}"
    lo, hi = bands[i][1], (10.0 if i == 0 else bands[i - 1][1] - 0.1)
    rng = f"{num_text(f'{lo:.1f}', lang)}–{num_text('10' if i == 0 else f'{hi:.1f}', lang)}"
    return f"{rng} {name}"


def es_band(percent: float) -> str:
    """European Schools band letter (A–FX) for a percentage, using the adjustable 'mark = percent ÷ 10'."""
    return next(b[0] for b in scales._ES_BANDS if percent / 10 + 1e-9 >= b[1])


def criteria_profile(template: dict, part_results: dict, scale: dict) -> dict:
    """Per assessment criterion (e.g. European Schools AO1–AO4): points of all tasks tagged with it.
    A task tagged with two criteria counts fully for both."""
    if not template.get("criteria"):
        return {}
    prof: dict[str, dict] = {}
    for b in template["blocks"]:
        if b["kind"] != "parts":
            continue
        for p in b["parts"]:
            r = part_results.get(p["id"])
            for cid in p.get("criteria") or []:
                c = prof.setdefault(cid, {"points": 0.0, "max": 0.0, "parts": [], "complete": True})
                c["parts"].append(p["id"])
                if not r:
                    c["complete"] = False
                    continue
                c["points"] += r["points"]
                c["max"] += p["max"]
    for c in prof.values():
        if c["max"]:
            pct = c["points"] / c["max"] * 100
            g = scales.of_points(pct, scale)  # the band follows the grade shown, never the raw percentage (#62)
            c.update(percent=round(pct), grade=g, band=g.get("letter") or es_band(scales.on_key(pct, scale)))
    return {k: v for k, v in prof.items() if v["max"]}


def _deduct(out: dict, assessment: dict, scale: dict) -> dict:
    """Language deduction (e.g. 'up to 2 points for frequent errors') – only on number scales."""
    d = float(assessment.get("deduction") or 0)
    f = out.get("final")
    if not d or not f:
        return out
    units, best = grade_units(scale)
    if not units:
        return out
    v = f.get("value")
    if v is None:
        v = _numeric_label(f.get("label"))
    if v is None:
        return out
    lo = float(scale.get("min", 0)) if scale["kind"] == "numeric" else 0.0
    nv = max(lo, v - d) if not scale.get("invert") else min(float(scale["max"]), v + d)
    # onto the steps of the scale, towards the weaker grade – a deduction is never lost by rounding up (#62):
    # 6.5 − 0.3 → 6.0 on half marks, 10 − 0.5 NP → 9
    st = float(scale.get("step") or 10 ** -int(scale.get("decimals", 1) if scale["kind"] == "numeric" else 0))
    nv = (math.ceil(nv / st - 1e-9) if scale.get("invert") else math.floor(nv / st + 1e-9)) * st
    nv = scales.round_half_up(nv, int(scale.get("decimals", 1)) if scale["kind"] == "numeric" else 0)
    before = f.get("label")
    out["final"] = dict(f, **_units_grade(nv, scale), before=before, deduction=d)  # band and 'passed' anew
    return out


def _units_grade(v: float, scale: dict) -> dict:
    """A grade given as a value in grade units (after a deduction, or averaged from several blocks), with its label,
    band, letter and passed worked out from that value."""
    if scale["kind"] == "numeric":
        return scales.describe(v, scale)
    label = _fmt_units(v, scale)  # 0–15 points
    out = {"value": v, "label": label, "passed": scales.passes(label, scale)}
    if scale.get("aside"):
        out["aside"] = scale["aside"].get(label)
    return out


def _fmt_units(v: float, scale: dict) -> str:
    if scale.get("suffix") == "NP":
        return f"{int(round(v)):02d}" if abs(v - round(v)) < 1e-9 else f"{v:.1f}"
    d = scale.get("decimals", 1)
    return f"{v:.{d}f}"


def class_overview(template: dict, submissions: dict, students: list[dict], scale: dict, suggest: bool = True,
                   lang: str = "en") -> dict:
    """Notenspiegel + where the class struggled. Confirmed grades and proposals are counted apart; an average holding
    proposals says so ('average_note', #32) – with the
    grade suggestion off a withheld grade is not counted at all, only as 'without_grade' (ADR 0015)."""
    rows, dist, values, pcts, without, no_grade, left_out, no_photos, no_level = [], {}, [], [], 0, None, 0, 0, 0
    crit_pct: dict[str, list] = {}
    labels = scales.labels(scale, lang)
    at = lambda label: scales.place(label, scale)  # the one order of the grades (#236)
    for st in students:
        sub = submissions.get(st["id"]) or {}
        res = compute(template, sub.get("assessment"), scale)
        for cid, c in (res.get("criteria") or {}).items():
            crit_pct.setdefault(cid, []).append(c["points"] / c["max"] * 100)
        shown = shown_grade(sub, res, scale, suggest, lang)
        if not sub.get("assessment"):  # no feedback sheet either (pipeline.export_all)
            left_out += 1
            no_photos += not (sub.get("pages") or sub.get("transcript") or sub.get("free_text"))
        if not shown:
            no_level += scale["kind"] == "levels" and ai_assessed(sub)
            continue
        if shown["state"] == "no_grade":
            no_grade = shown["short"]
            continue
        if shown["state"] == "withheld":
            without += 1
            continue
        label = shown["label"]
        confirmed = teacher_confirmed(sub)  # the teacher's own grade is no proposal
        rows.append({"id": st["id"], "label": label, "confirmed": confirmed})
        if (res.get("final") or {}).get("percent") is not None:
            pcts.append(res["final"]["percent"])
        dist.setdefault(label, {"confirmed": 0, "proposed": 0})["confirmed" if confirmed else "proposed"] += 1
    if no_level:
        no_grade = no_level_text(no_level, lang)
    # as an ordered list (JSON objects with number-like keys get re-sorted in the browser)
    order = labels or sorted((l for l in dist if at(l) is not None), key=at)
    order = order + [l for l in dist if l not in order]  # a grade the scale does not list keeps its column (#32)
    dist = [[l, dist.get(l, {"confirmed": 0, "proposed": 0})] for l in order]
    # expectations most often missed (from the checklists)
    misses: dict[str, dict] = {}
    part_pct: dict[str, list] = {}
    for st in students:
        ass = (submissions.get(st["id"]) or {}).get("assessment") or {}
        for b in template["blocks"]:
            if b["kind"] != "parts":
                continue
            for p in b["parts"]:
                r = (ass.get("parts") or {}).get(p["id"])
                if not r:
                    continue
                if r.get("points") is not None and p.get("max"):
                    part_pct.setdefault(p["id"], []).append(r["points"] / p["max"] * 100)
                for c in r.get("checks", []) or []:
                    if c["status"] == "na":  # belongs to another variant – says nothing about this pupil
                        continue
                    m = misses.setdefault(f"{p['id']}|{c['expectation']}", {"part": p["id"], "expectation": c["expectation"], "missing": 0, "partial": 0, "n": 0})
                    m["n"] += 1
                    if c["status"] == "missing":
                        m["missing"] += 1
                    elif c["status"] == "partial":
                        m["partial"] += 1
    weak = sorted((m for m in misses.values() if m["n"]), key=lambda m: -(m["missing"] + m["partial"] / 2) / m["n"])
    # more figures for the overview: median, best/weakest grade, how the parts went, language
    # best first; a grade outside the scale has a column but no place – not in average, best or weakest (#32)
    ranked = sorted((r["label"] for r in rows if at(r["label"]) is not None), key=at)
    below = sum(scales.passes(l, scale) is False for l in ranked)
    # the average is a number where every grade of the scale is one; else the grade at the average place (2+, 2–3, B)
    if not labels or all(_numeric_label(l) is not None for l in labels):
        values = [_numeric_label(l) for l in ranked]
    between = lambda ls: labels[int(_round_half_up(sum(at(l) for l in ls) / len(ls)))]  # the grade at the average place
    parts_info = {p["id"]: p for b in template["blocks"] if b["kind"] == "parts" for p in b["parts"]}
    per100, marks, lang_n = [], {}, 0
    for st in students:
        es = ((submissions.get(st["id"]) or {}).get("assessment") or {}).get("error_stats")
        if es and es.get("words"):
            lang_n += 1
            per100.append(es.get("per100") or 0)
            for m, k in (es.get("by_mark") or {}).items():
                marks[m] = marks.get(m, 0) + k
    srt = sorted(values)
    median = (srt[len(srt) // 2] if len(srt) % 2 else (srt[len(srt) // 2 - 1] + srt[len(srt) // 2]) / 2) if srt else None
    extra = {
        "median": round(median, 2) if median is not None else None,
        "median_label": between([ranked[(len(ranked) - 1) // 2], ranked[len(ranked) // 2]]) if ranked and median is None else None,
        "best": ranked[0] if ranked else None, "weakest": ranked[-1] if ranked else None,
        "passed": len(ranked) - below,
        "percent_avg": round(sum(pcts) / len(pcts)) if pcts else None,
        "part_stats": [{"id": pid, "title": parts_info[pid].get("title", ""), "max": parts_info[pid].get("max"),
                        "avg_points": round(sum(v) / len(v) * parts_info[pid]["max"] / 100, 1), "percent": round(sum(v) / len(v)), "n": len(v)}
                       for pid, v in part_pct.items() if pid in parts_info and parts_info[pid].get("max")],
        "language": {"n": lang_n, "per100": round(sum(per100) / len(per100), 1) if per100 else None,
                     "marks": sorted(marks.items(), key=lambda kv: -kv[1])[:6]} if lang_n else None,
    }
    np = {"NP": " NP", "%": "%"}.get(scale.get("suffix"), "")
    out = extra | {
        "n": len(rows), "confirmed": sum(r["confirmed"] for r in rows), "distribution": dist, "without_grade": without,
        "no_grade_text": no_grade,  # every part weighted 0 (#64), no level set (#236): the reason instead of 'no grades yet'
        "points_n": max((len(v) for v in part_pct.values()), default=0),  # the task points count every work, also withheld
        "average": round(sum(values) / len(values), 2) if values else None,
        # letter grades (A–FX, 1–6 with +/–): the average of the grades given (also those the teacher set by hand),
        # so it always fits the distribution – not the grade of the average percentage
        "average_label": between(ranked) if ranked and not values else None,
        "below_pass": below,
        "parts": {k: round(sum(v) / len(v)) for k, v in part_pct.items()},
        "criteria": {k: {"percent": round(avg), "band": (g := scales.of_points(avg, scale)).get("letter") or es_band(scales.on_key(avg, scale)), "grade": g}
                     for k, avg in ((k, sum(v) / len(v)) for k, v in crit_pct.items())},
        "weak": [dict(m, rate=round((m["missing"] + m["partial"] / 2) / m["n"] * 100)) for m in weak[:8]],
    }
    # the steps of an assessment (#93): assessed by the AI, confirmed by the teacher – a teacher's own grade is confirmed
    subs = [submissions.get(st["id"]) or {} for st in students]
    out["steps"] = {"ai": sum(ai_assessed(s) for s in subs),
                    "teacher": sum(teacher_confirmed(s) for s in subs)}
    # written here like every grade (ADR 0015): the window only shows them
    for c in out["criteria"].values():
        c["text"] = grade_text(c["grade"], scale, lang) if (c["grade"] or {}).get("label") else c["band"]
    for label, d in out["distribution"]:
        d["text"] = num_text(label, lang)
    out["best_text"], out["weakest_text"] = num_text(out["best"], lang), num_text(out["weakest"], lang)
    out["not_assessed"] = left_out
    out["not_assessed_text"] = not_assessed_text(left_out, lang, no_photos) if left_out else None
    proposed = out["n"] - out["confirmed"]
    out["average_note"] = proposals_text(proposed, lang) if proposed and (values or out["average_label"]) else None
    out["figures_note"] = figures_text(proposed, lang) if proposed and rows else None  # the other figures too (#125)
    # in the format of the scale's grades: '6,0' next to '8,0', not '6' (#138); a finer average keeps its 2 decimals
    def fmt(v):
        d = int(scale.get("decimals", 1)) if scale["kind"] == "numeric" else 0
        if round(v, d) != round(v, 2):  # finer than the scale: as exact as it is, at most 2 decimals
            return num_text(round(v, 2), lang)
        return num_text(f"{v:.{d}f}", lang)
    out["average_text"] = f"{fmt(out['average'])}{np}" if out["average"] is not None else num_text(out["average_label"], lang)
    out["median_text"] = f"{fmt(out['median'])}{np}" if out["median"] is not None else num_text(out["median_label"], lang)
    return out
