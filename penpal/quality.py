"""How well PenPal did on one assignment, measured against the teacher's final version – and what it did.

Everything here is counted from what is saved (no AI, no estimates): the reading against the checked lines, the
marking proposals against the teacher's decisions, the observations PenPal took from the corrections, the state of
the Handschrift-Turbo (Kraken) and the work PenPal and the AI did for the teacher.
"""

from . import config, learning

READERS = {"ai": "ai", "turbo": "turbo", "apple": "apple", "windows": "os", "tesseract": "os"}


def _dist(a: str, b: str) -> int:
    """Edit distance (characters inserted, deleted or changed) – plain Levenshtein, lines are short."""
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _pct(part: float, whole: float) -> int | None:
    return round(part / whole * 100) if whole else None


def reading(a: dict) -> dict:
    """Per reader: characters right in the lines the teacher checked (1 − edits / characters), lines changed."""
    by: dict[str, dict] = {}
    checked = {sid for sid, s in a["submissions"].items() if s.get("transcript_status") == "checked"}
    for p in a["pages"]:
        if p.get("typed") or p.get("student_id") not in checked:
            continue
        who = READERS.get(p.get("read_by") or "ai", "ai")
        for l in p.get("lines") or []:
            if l.get("ai") is None:
                continue
            ai, final = " ".join(l["ai"].split()), " ".join((l.get("text") or "").split())
            if not final and not ai:
                continue
            r = by.setdefault(who, {"chars": 0, "edits": 0, "lines": 0, "changed": 0, "pages": set()})
            r["chars"] += max(len(final), 1)
            r["edits"] += _dist(ai, final)
            r["lines"] += 1
            r["changed"] += ai != final
            r["pages"].add(p["id"])
    return {k: {"accuracy": max(0, 100 - round(v["edits"] / v["chars"] * 100, 1)), "lines": v["lines"],
                "changed": _pct(v["changed"], v["lines"]), "pages": len(v["pages"])} for k, v in by.items() if v["lines"]}


def marking(a: dict, grade_of=None) -> dict:
    """Proposals the teacher kept, per kind – only from confirmed work (that is the teacher's final word)."""
    exp = [0, 0]
    pts = [0, 0]
    com = [0, 0]
    err_kept = err_removed = 0
    grade = [0, 0]
    for sid, sub in a["submissions"].items():
        ass = sub.get("assessment") or {}
        if not sub.get("confirmed") or not ass:
            continue
        for r in (ass.get("parts") or {}).values():
            for c in r.get("checks") or []:
                if c.get("ai_status") and c.get("status") != "na":
                    exp[0] += c["status"] == c["ai_status"]
                    exp[1] += 1
            if not r.get("checks") and r.get("ai_points") is not None and r.get("points") is not None:
                pts[0] += r["points"] == r["ai_points"]
                pts[1] += 1
            if r.get("ai_comment"):
                com[0] += (r.get("comment") or "").strip() == r["ai_comment"].strip()
                com[1] += 1
        err_kept += len(sub.get("errors") or [])
        err_removed += len(sub.get("removed_errors") or [])
        if grade_of:
            ai_label = grade_of(ass)
            if ai_label:
                grade[0] += not sub.get("final_override") or sub["final_override"] == ai_label
                grade[1] += 1
    out = {}
    if exp[1]:
        out["expectations"] = {"pct": _pct(*exp), "n": exp[1]}
    if pts[1]:
        out["points"] = {"pct": _pct(*pts), "n": pts[1]}
    if err_kept + err_removed:
        out["errors"] = {"pct": _pct(err_kept, err_kept + err_removed), "n": err_kept + err_removed}
    if com[1]:
        out["comments"] = {"pct": _pct(*com), "n": com[1]}
    if grade[1]:
        out["grade"] = {"pct": _pct(*grade), "n": grade[1]}
    return out


def learned(a: dict, subject: str) -> dict:
    """What PenPal took from the teacher's corrections in this assignment, and the rules it works with now."""
    obs = [o for o in learning.observations() if str(o.get("key", "")).startswith(a["id"] + ":")]
    areas: dict[str, int] = {}
    for o in obs:
        areas[o["area"]] = areas.get(o["area"], 0) + 1
    rules = [r for r in learning.rules() if r.get("active", True) and not r.get("suggested") and r.get("subject") in ("", None, subject)]
    from_here = [r for r in learning.rules() if a["id"] in (r.get("from") or [])]
    return {"observations": len(obs), "used": sum(1 for o in obs if o.get("learned")), "areas": areas,
            "rules_active": len(rules), "rules_here": [{"text": r["text"], "area": r["area"], "active": r.get("active", True)} for r in from_here]}


def turbo(a: dict) -> dict:
    """The Handschrift-Turbo (Kraken): trained or not, how well, how it improved, lines this assignment gave."""
    s = config.load()
    lines_here = sum(1 for p in a["pages"] if (a["submissions"].get(p.get("student_id") or "") or {}).get("transcript_status") == "checked"
                     for l in p.get("lines") or [] if l.get("box") and (l.get("text") or "").strip())
    hist = [h for h in s.get("turbo_history") or [] if h.get("accuracy") is not None]
    return {"accuracy": round(s["turbo_accuracy"] * 100, 1) if s.get("turbo_accuracy") else None,
            "trained_lines": s.get("turbo_trained_lines") or 0, "lines_here": lines_here,
            "party_lines": ((s.get("turbo_history") or [{}])[-1]).get("party_lines") or 0,  # #147: learnt along, last training
            "history": [{"at": h["at"], "accuracy": round(h["accuracy"] * 100, 1), "lines": h.get("lines", 0)} for h in hist[-12:]]}


def work_done(a: dict) -> dict:
    """What PenPal and the AI did for the teacher – counted, not estimated."""
    pages = [p for p in a["pages"] if p.get("student_id")]
    read = [p for p in a["pages"] if not p.get("typed") and (p.get("read_by") or p.get("status") == "read" or p.get("text"))]
    words = sum(len((s.get("transcript") or "").split()) for s in a["submissions"].values())
    auto_sorted = sum(1 for p in pages if p.get("sorted_by") not in (None, "teacher"))
    subs = [s for s in a["submissions"].values() if s.get("assessment")]
    checks = sum(len(r.get("checks") or []) for s in subs for r in ((s["assessment"].get("parts") or {}).values()))
    errors = sum(len(s.get("errors") or []) + len(s.get("removed_errors") or []) for s in subs)
    comments = sum(1 for s in subs for r in ((s["assessment"].get("parts") or {}).values()) if r.get("ai_comment"))
    fair = len(((a.get("consistency") or {}).get("flags")) or [])
    return {"pages_read": len(read), "lines": sum(len(p.get("lines") or []) for p in read), "words": words,
            "auto_sorted": auto_sorted, "pages": len(pages), "assessed": len(subs), "checks": checks,
            "errors": errors, "comments": comments, "fairness": fair}
