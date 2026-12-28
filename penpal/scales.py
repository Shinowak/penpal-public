"""Grading scales.

Every scale is plain data, so teachers can copy a template and adapt it to their
school's grading key ("Notenschlüssel").

kind = "percent":  steps are [label, min_percent]; the first step whose minimum
                   is reached wins (steps sorted from best to worst).
kind = "numeric":  a number derived from the percentage (e.g. 0–10 with decimals),
                   plus labelled bands for the verbal meaning.
kind = "levels":   descriptor-based (competence levels); the AI places the work
                   by descriptions, no arithmetic.
"""

import math

_HESSEN_NP = [
    ("15", 95), ("14", 90), ("13", 85), ("12", 80), ("11", 75), ("10", 70),
    ("09", 65), ("08", 60), ("07", 55), ("06", 50), ("05", 45), ("04", 40),
    ("03", 33), ("02", 27), ("01", 20), ("00", 0),
]
_NP_TO_GRADE = {
    "15": "1+", "14": "1", "13": "1-", "12": "2+", "11": "2", "10": "2-", "09": "3+", "08": "3",
    "07": "3-", "06": "4+", "05": "4", "04": "4-", "03": "5+", "02": "5", "01": "5-", "00": "6",
}
_ES_BANDS = [  # official: eursc.eu, marking system since 2018
    ("A", 9.0, "Excellent", "Excellent though not flawless performance entirely corresponding to the competences required by the subject"),
    ("B", 8.0, "Very good", "Very good performance almost entirely corresponding to the competences required by the subject"),
    ("C", 7.0, "Good", "Good performance corresponding overall to the competences required by the subject"),
    ("D", 6.0, "Satisfactory", "Satisfactory performance corresponding to the competences required by the subject"),
    ("E", 5.0, "Sufficient", "Performance corresponding to the minimum of the competences required by the subject"),
    ("F", 3.0, "Failed (weak)", "Weak performance almost entirely failing to meet the competences required by the subject"),
    ("FX", 0.0, "Failed (very weak)", "Very weak performance entirely failing to meet the competences required by the subject"),
]
# official German names: Benotungssystem der Europäischen Schulen – Leitlinien 2017-05-D-29-de-9, p. 5
ES_BAND_DE = {"A": "Ausgezeichnet", "B": "Sehr gut", "C": "Gut", "D": "Befriedigend", "E": "Ausreichend",
              "F": "Nicht bestanden (Schwach)", "FX": "Nicht bestanden (Sehr schwach)"}
_ES_NOTE = ("Official bands from eursc.eu. There is no official percentage conversion – the "
            "European Schools assess against attainment descriptors. PenPal uses mark = percent ÷ 10 "
            "as an adjustable starting point.")

SCALES = [
    # ------------------------------------------------------------ Germany, school
    {"id": "de-np15-he", "group": "de_school", "kind": "percent",
     "name": {"en": "0–15 points (upper secondary) · grading key Hesse", "de": "0–15 Notenpunkte (Oberstufe) · Notenschlüssel Hessen"},
     "steps": [[l, p] for l, p in _HESSEN_NP], "suffix": "NP", "pass": "05",
     "aside": _NP_TO_GRADE},
    {"id": "de-np15-lin", "group": "de_school", "kind": "percent",
     "name": {"en": "0–15 points · linear key (example)", "de": "0–15 Notenpunkte · linearer Schlüssel (Beispiel)"},
     "steps": [[f"{n:02d}", round(n / 15 * 100 - 3.3, 1) if n else 0] for n in range(15, -1, -1)], "suffix": "NP", "pass": "05",
     "aside": _NP_TO_GRADE},
    {"id": "de-1-6-tend", "group": "de_school", "kind": "percent",
     "name": {"en": "Grades 1–6 with + / –", "de": "Noten 1–6 mit Tendenz (+ / –)"},
     "steps": [[_NP_TO_GRADE[l], p] for l, p in _HESSEN_NP], "pass": "4-"},
    {"id": "de-1-6", "group": "de_school", "kind": "percent",
     "name": {"en": "Grades 1–6 (lower secondary, example key)", "de": "Noten 1–6 (Sek I, Beispielschlüssel)"},
     "steps": [["1", 87], ["2", 73], ["3", 59], ["4", 45], ["5", 18], ["6", 0]], "pass": "4"},
    {"id": "de-1-6-half", "group": "de_school", "kind": "percent",
     "name": {"en": "Grades 1–6 with in-between grades (2–3)", "de": "Noten 1–6 mit Zwischennoten (2–3)"},
     "steps": [["1", 92], ["1–2", 85], ["2", 78], ["2–3", 71], ["3", 64], ["3–4", 57], ["4", 50],
               ["4–5", 40], ["5", 30], ["5–6", 20], ["6", 0]], "pass": "4"},
    {"id": "de-dec", "group": "de_school", "kind": "numeric",
     "name": {"en": "Decimal grades 1.0–6.0", "de": "Dezimalnoten 1,0–6,0"},
     "min": 1.0, "max": 6.0, "decimals": 1, "invert": True, "pass_value": 4.0,
     "formula": "linear", "note": {"en": "100 % = 1.0, 0 % = 6.0 (adjustable)", "de": "100 % = 1,0, 0 % = 6,0 (anpassbar)"}},
    {"id": "de-levels4", "group": "de_school", "kind": "levels",
     "name": {"en": "Competence levels (4 levels, verbal)", "de": "Kompetenzstufen (4-stufig, verbal)"},
     "levels": [
         {"label": {"en": "exceeded", "de": "übertroffen"}},
         {"label": {"en": "fully met", "de": "voll erfüllt"}},
         {"label": {"en": "partly met", "de": "teilweise erfüllt"}},
         {"label": {"en": "not yet met", "de": "noch nicht erfüllt"}},
     ], "pass": "partly met"},  # 'not yet met' is no pass (#236)
    # ------------------------------------------------------------ Germany, vocational / university
    {"id": "de-ihk100", "group": "de_other", "kind": "percent",
     "name": {"en": "Chamber of commerce (IHK) 100-point key", "de": "IHK-100-Punkte-Schlüssel"},
     "steps": [["1", 92], ["2", 81], ["3", 67], ["4", 50], ["5", 30], ["6", 0]], "pass": "4"},
    {"id": "de-uni", "group": "de_other", "kind": "percent",
     "name": {"en": "University 1.0–5.0", "de": "Hochschule 1,0–5,0"},
     "steps": [["1,0", 95], ["1,3", 90], ["1,7", 85], ["2,0", 80], ["2,3", 75], ["2,7", 70], ["3,0", 65],
               ["3,3", 60], ["3,7", 55], ["4,0", 50], ["5,0", 0]], "pass": "4,0",
     "note": {"en": "Example key – universities differ.", "de": "Beispielschlüssel – Hochschulen unterscheiden sich."}},
    # ------------------------------------------------------------ percent
    {"id": "pct", "group": "pct", "kind": "numeric",
     "name": {"en": "Percent 0–100 %", "de": "Prozent 0–100 %"},
     "min": 0, "max": 100, "decimals": 0, "suffix": "%", "formula": "linear"},
    # ------------------------------------------------------------ European Schools
    {"id": "es-s1-3", "group": "eu", "kind": "percent",
     "name": {"en": "European Schools S1–S3 (letter grades A–FX)", "de": "Europäische Schulen S1–S3 (Buchstaben A–FX)"},
     "steps": [[b[0], b[1] * 10] for b in _ES_BANDS], "pass": "E",
     "bands": _ES_BANDS, "note": {"en": _ES_NOTE, "de": _ES_NOTE}},
    {"id": "es-s4-6", "group": "eu", "kind": "numeric",
     "name": {"en": "European Schools S4–S6 (0–10, half marks)", "de": "Europäische Schulen S4–S6 (0–10, halbe Noten)"},
     "min": 0, "max": 10, "step": 0.5, "decimals": 1, "pass_value": 5.0, "formula": "linear",
     "bands": _ES_BANDS, "note": {"en": _ES_NOTE, "de": _ES_NOTE}},
    {"id": "es-s7-pre", "group": "eu", "kind": "numeric",
     "name": {"en": "European Schools S7 preliminary (0–10, 1 decimal)", "de": "Europäische Schulen S7 vorläufig (0–10, 1 Dezimalstelle)"},
     "min": 0, "max": 10, "decimals": 1, "pass_value": 5.0, "formula": "linear",
     "bands": _ES_BANDS, "note": {"en": _ES_NOTE, "de": _ES_NOTE}},
    {"id": "es-s7-half", "group": "eu", "kind": "numeric",
     "name": {"en": "European Schools S7 reports (0–10, half marks)", "de": "Europäische Schulen S7 Zeugnisse (0–10, halbe Noten)"},
     "min": 0, "max": 10, "step": 0.5, "decimals": 1, "pass_value": 5.0, "formula": "linear",
     "bands": _ES_BANDS, "note": {"en": _ES_NOTE, "de": _ES_NOTE}},
    {"id": "es-s7-final", "group": "eu", "kind": "numeric",
     "name": {"en": "European Schools S7 final (0–10, 2 decimals)", "de": "Europäische Schulen S7 endgültig (0–10, 2 Dezimalstellen)"},
     "min": 0, "max": 10, "decimals": 2, "pass_value": 5.0, "formula": "linear",
     "bands": _ES_BANDS, "note": {"en": _ES_NOTE, "de": _ES_NOTE}},
]

GROUPS = {
    "de_school": {"en": "Germany – school", "de": "Deutschland – Schule"},
    "de_other": {"en": "Germany – vocational & university", "de": "Deutschland – Beruf & Hochschule"},
    "pct": {"en": "Percent", "de": "Prozent"},
    "eu": {"en": "European Schools", "de": "Europäische Schulen"},
    "own": {"en": "My own scales", "de": "Eigene Skalen"},
}

BY_ID = {s["id"]: s for s in SCALES}


def get(scale_id: str, custom: list[dict] | None = None) -> dict:
    for s in custom or []:
        if s["id"] == scale_id:
            return s
    return BY_ID.get(scale_id) or BY_ID["de-np15-he"]


def all_scales(custom: list[dict] | None = None) -> list[dict]:
    """Every scale with what a class may choose for its rounding and the default (the class window offers only these)."""
    return [s | {"roundings": roundings(s), "rounding_default": DEFAULT_ROUNDING.get(s.get("id"), "")}
            for s in SCALES + list(custom or [])]


ROUNDINGS = ("half", "half_down", "decimal")  # the class's choice; only offered where it means something


# S4–S6 without a choice of the class: down to half marks, as the official conversion tables (4.9 is still F, #63)
DEFAULT_ROUNDING = {"es-s4-6": "half_down"}


def roundings(scale: dict) -> list[str]:
    """What a class on this scale may choose (#63): European Schools 0–10 – down or up to half marks; one decimal
    only in S7; S7 final keeps its two decimals, no choice. Other scales: none."""
    if scale.get("kind") != "numeric" or scale.get("group") != "eu" or scale.get("decimals", 1) >= 2:
        return []
    return ["half_down", "half"] + (["decimal"] if str(scale.get("id", "")).startswith("es-s7") else [])


def offers_rounding(scale: dict) -> bool:
    return bool(roundings(scale))


def with_rounding(scale: dict, rounding: str | None) -> dict:
    """The scale as a class uses it: the class's choice if the scale offers it, else the default of the scale
    (S4–S6: down), else its own steps rounded to the nearest step (#42, #63)."""
    if rounding not in roundings(scale):
        rounding = DEFAULT_ROUNDING.get(scale.get("id"))
    if not rounding:
        return scale
    out = dict(scale, rounding=rounding)
    if rounding == "decimal":
        out.pop("step", None)
        out["decimals"] = 1
    else:
        out["step"], out["decimals"] = 0.5, 1
    return out


def for_class(cls: dict, custom: list[dict] | None = None, a: dict | None = None) -> dict:
    """The scale of a class; for one assignment (a) with the pass mark the teacher set for it (#43)."""
    scale = with_rounding(get(cls["scale_id"], custom), cls.get("rounding"))
    at = pass_mark(((a or {}).get("template") or {}).get("pass_at"))
    return dict(scale, pass_at=at) if at and offers_pass_mark(scale) else scale


def offers_pass_mark(scale: dict) -> bool:
    """European Schools: the teacher sets for each assignment from which share of the points it is passed (2017-05-D-29, #43).
    German scales keep their key."""
    return scale.get("group") == "eu"


def pass_mark(value) -> float | None:
    """A pass mark in percent that means something; None = the usual 50."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if 1 <= v <= 99 and v != 50 else None


def of_points(percent: float, scale: dict) -> dict:
    """A share of the POINTS → grade: like convert, with the pass mark of the assignment."""
    return convert(on_key(percent, scale), scale)


def on_key(percent: float, scale: dict) -> float:
    """Where a share of the points lies on the scale's key: the pass mark at 50 %, the points below and above spread
    evenly (#43). Without a pass mark of its own the share itself."""
    at = scale.get("pass_at")
    if not at:
        return percent
    return percent / at * 50 if percent < at else 50 + (percent - at) / (100 - at) * 50


def round_half_up(x: float, decimals: int = 0) -> float:
    m = 10 ** decimals
    return math.floor(x * m + 0.5 + 1e-9) / m


def round_value(value: float, scale: dict) -> float:
    """One rounding rule for every grade on a number scale – a single block, several blocks, a deduction, a grade
    typed by hand: to the scale's steps (half marks) or its decimals; nearest step, .25/.75 up, unless the class
    chose 'half_down'."""
    if scale.get("step"):
        st = float(scale["step"])
        n = math.floor(value / st + 1e-9) if scale.get("rounding") == "half_down" else round_half_up(value / st)
        value = n * st
    return round_half_up(value, scale.get("decimals", 1) if scale["kind"] == "numeric" else 0)


def number(label) -> float | None:
    """The number a grade is written with: '7,5' → 7.5, '80%' → 80.0; None for 'B', '2+', '2–3' and words."""
    try:
        v = float(str(label).replace(",", ".").removesuffix("%").strip())
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def labels(scale: dict, lang: str = "en") -> list[str] | None:
    """The grades of a scale that lists them (key steps, verbal levels), best first; None on a number scale."""
    if scale["kind"] == "percent":
        return [s[0] for s in sorted(scale["steps"], key=lambda s: -float(s[1]))]
    if scale["kind"] == "levels":
        return [lv["label"].get(lang) or lv["label"]["en"] for lv in scale["levels"]]
    return None


def place(grade: str | None, scale: dict) -> float | None:
    """The place of a grade on its scale – the one order of grades (#236): 0 = the best, growing towards the weakest
    (steps of the key, levels, or the distance from the best number). None: not a grade of this scale."""
    if not grade:
        return None
    v = number(grade)
    if scale["kind"] == "numeric":
        lo, hi = float(scale["min"]), float(scale["max"])
        if v is None or not lo <= v <= hi:
            return None
        return v - lo if scale.get("invert") else hi - v
    if scale["kind"] == "levels":  # the teacher may have chosen it with the window in the other language
        return next((i for i, lv in enumerate(scale["levels"]) if grade in lv["label"].values()), None)
    steps = labels(scale)
    if grade in steps:
        return steps.index(grade)
    return next((i for i, l in enumerate(steps) if v is not None and number(l) == v), None)  # '7' is 07 NP


def spelling(grade: str | None, scale: dict, lang: str = "en") -> str | None:
    """A grade as the scale writes it, so one grade has one name ('80' → '80%', '7' → '07', a level in the language of
    the window); a grade the scale does not know stays as it is."""
    at = place(grade, scale)
    if at is None:
        return grade
    if scale["kind"] != "numeric":
        return labels(scale, lang)[at]
    written = _fmt(number(grade), scale)
    return written if number(written) == number(grade) else grade  # finer than the scale: never changed on the way


def keeps(grade: str, old: dict, new: dict) -> bool:
    """Does a grade mean the same on the new scale of a class? 07 NP with another key does, 7 of 15 on 0–10 does not."""
    if old["kind"] == new["kind"] == "numeric":
        return all(old.get(k) == new.get(k) for k in ("min", "max", "invert")) and place(grade, new) is not None
    return old["kind"] == new["kind"] and spelling(grade, old) in labels(new)


def passes(grade: str | None, scale: dict) -> bool | None:
    """Is this grade a pass? None where the scale has no pass mark or does not know the grade."""
    if scale["kind"] == "numeric":
        return describe(number(grade), scale).get("passed") if place(grade, scale) is not None else None
    at, mark = place(grade, scale), place(scale.get("pass"), scale)
    return at <= mark if at is not None and mark is not None else None


def step_mids(scale: dict) -> dict[str, float]:
    """Each grade of a percentage key with the middle of its step: 'C' at 60–70 % → 65, '1' at 87–100 % → 93.5."""
    mids, upper = {}, 100.0
    for label, minimum in sorted(scale.get("steps") or [], key=lambda s: -float(s[1])):
        mids[label] = (float(minimum) + upper) / 2
        upper = float(minimum)
    return mids


def mid_percent(value: float, scale: dict) -> float | None:
    """The percentage a grade stands for in the class's key: the middle of its step (05 NP in the Hesse key:
    45–50 % → 47.5 %), between two grades in proportion (#44). None for scales without numeric steps."""
    if scale.get("kind") != "percent":
        return None
    try:
        mids = {float(label): m for label, m in step_mids(scale).items()}
    except ValueError:
        return None
    lo, hi = math.floor(value), math.ceil(value)
    if lo not in mids or hi not in mids:
        return None
    return mids[lo] + (mids[hi] - mids[lo]) * (value - lo)


def convert(percent: float, scale: dict) -> dict:
    """Percentage (0–100) → grade on the scale. Returns label, value, band, passed."""
    pct = max(0.0, min(100.0, float(percent)))
    kind = scale["kind"]
    if kind == "percent":
        # small tolerance so 74.999… from rounding doesn't drop a whole step
        for label, minimum in scale["steps"]:
            if pct + 1e-9 >= float(minimum):
                break
        out = {"label": label, "value": None, "passed": passes(label, scale)}
        if scale.get("aside"):
            out["aside"] = scale["aside"].get(label)
        if scale.get("bands"):
            band = next(b for b in scale["bands"] if b[0] == label)
            out["band"], out["band_de"] = band[2], ES_BAND_DE.get(band[0], band[2])
        return out
    if kind == "numeric":
        lo, hi = float(scale["min"]), float(scale["max"])
        value = (hi - (hi - lo) * pct / 100) if scale.get("invert") else (lo + (hi - lo) * pct / 100)
        return describe(round_value(value, scale), scale)
    return {"label": None, "value": None}  # levels: chosen by description, not computed


def describe(value: float, scale: dict) -> dict:
    """A value on a number scale with everything that follows from it: label, band and letter (European Schools),
    passed. One place – so a grade changed afterwards (deduction, several blocks) never keeps an old band."""
    out = {"value": value, "label": _fmt(value, scale)}
    if scale.get("bands"):
        band = next(b for b in scale["bands"] if value + 1e-9 >= b[1])
        out["band"], out["letter"], out["band_de"] = band[2], band[0], ES_BAND_DE.get(band[0], band[2])
    if "pass_value" in scale:
        out["passed"] = value <= scale["pass_value"] if scale.get("invert") else value >= scale["pass_value"]
    return out


def _fmt(value: float, scale: dict) -> str:
    d = scale.get("decimals", 1)
    s = f"{value:.{d}f}"
    return s + (f" {scale['suffix']}" if scale.get("suffix") and scale["suffix"] != "%" else ("%" if scale.get("suffix") == "%" else ""))

