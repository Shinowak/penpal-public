"""'Check consistency' (#230, ADR 0017): after the assessing, the sessions of all submissions are compared – every judgement
with its reason and who made it. Three kinds of findings:
  (none)    two submissions, one expectation, equivalent words, a different tick
  "points"  two submissions, a task without a checklist, an equivalent performance, different points
  "reason"  one judgement that contradicts its own reason
Nothing is changed here; the teacher decides each case."""
import hashlib
import json

from . import assess, edits, library, privacy

AT_ONCE = 40     # judgements in one request about reasons
REASON_MAX = 400  # characters of one reason


def _judged(sub: dict, r: dict, what: str) -> str:
    by = "changed by the teacher" if what in edits.of_task(r) else "AI"
    return by + (", confirmed by the teacher" if sub.get("confirmed") else "")


def judgements(a: dict, names) -> list[dict]:
    """[{part, expectation, entries}] – one for every expectation of a checklist, one ('') for a task without. An entry:
    {n, sid, status | points, quote, note, by}; its number stands for the submission in the request, names are hidden."""
    order = [sid for sid, sub in a["submissions"].items() if (sub.get("assessment") or {}).get("parts")]
    hide = lambda s: privacy.mask_text(" ".join((s or "").split()), names)  # noqa: E731
    out = []
    for p in library.parts(a["template"]):
        by_exp: dict[str, list[dict]] = {}
        for n, sid in enumerate(order, 1):
            sub = a["submissions"][sid]
            r = sub["assessment"]["parts"].get(p["id"]) or {}
            if r.get("checks"):
                by = _judged(sub, r, "ticks")
                for c in r["checks"]:
                    if c["status"] != "na":  # another variant – nothing to compare
                        by_exp.setdefault(c["expectation"], []).append({"n": n, "sid": sid, "status": c["status"], "by": by,
                                                                        "quote": hide(c.get("quote")), "note": hide(c.get("note"))})
            elif r.get("points") is not None:
                said = [f"{sign} " + "; ".join(items) for sign, items in assess.marked(r)]
                by_exp.setdefault("", []).append({"n": n, "sid": sid, "points": r["points"], "max": p.get("max"), "by": _judged(sub, r, "points"),
                                                  "quote": "", "note": hide(" ".join([*said, r.get("points_reason") or "", r.get("comment") or ""]))[:REASON_MAX]})
        out += [{"part": p["id"], "expectation": e, "entries": entries} for e, entries in by_exp.items()]
    return out


def requests(a: dict, names) -> list[tuple[str, dict]]:
    """What the AI is asked: ('pairs' | 'points' | 'reasons', the judgements)."""
    out, reasons = [], {}
    for j in judgements(a, names):
        kind = "pairs" if j["expectation"] else "points"
        if len({e.get("status", e.get("points")) for e in j["entries"]}) > 1:
            out.append((kind, j))
        reasons.setdefault(j["part"], []).extend(e | {"expectation": j["expectation"]} for e in j["entries"] if e["note"])
    for part, rows in reasons.items():
        out += [("reasons", {"part": part, "expectation": "", "entries": rows[k:k + AT_ONCE]}) for k in range(0, len(rows), AT_ONCE)]
    return out


def findings(model: str, kind: str, j: dict, a: dict, names, lang: str, **kw) -> list[dict]:
    """Ask the AI about one request; the cases for the teacher."""
    key = edits.labels(a)[j["part"]]
    title = privacy.mask_text(j["expectation"], names)
    base = {"part": j["part"], "keys": [key], "expectation": j["expectation"]}

    def side(e):
        keep = {k: e[k] for k in ("sid", "status", "points", "quote", "note") if k in e}
        return keep | {"seen": seen(a, e["sid"], j["part"], e.get("expectation", j["expectation"]))}
    if kind == "reasons":
        shown = [e | {"expectation": privacy.mask_text(e["expectation"], names)} for e in j["entries"]]
        return [base | {"kind": "reason", "expectation": e["expectation"], "reason": f["reason"], "a": side(e)}
                for f in assess.contradictions(model, shown, lang, part=j["part"], **kw) for e in [j["entries"][f["n"] - 1]]]
    by_n = {e["n"]: e for e in j["entries"]}
    if kind == "points":
        task = next(p for p in library.parts(a["template"]) if p["id"] == j["part"])
        return [base | {"kind": "points", "reason": f["reason"], "a": side(by_n[f["a"]]), "b": side(by_n[f["b"]])}
                for f in assess.unequal_points(model, privacy.nameless_part(task, names), j["entries"], lang, part=j["part"], **kw)]
    return [base | {"reason": f["reason"], "options": {k: (f.get(k) or "").strip() for k in ("favor", "against", "middle")},
                    "recommend": f.get("recommend") if f.get("recommend") in ("favor", "against", "middle") else "middle",
                    "a": side(by_n[f["a"]]), "b": side(by_n[f["b"]])}
            for f in assess.consistency(model, title, j["entries"], lang, part=j["part"], **kw)]


def _result(a: dict, sid: str, part: str) -> dict:
    return (((a["submissions"].get(sid) or {}).get("assessment") or {}).get("parts") or {}).get(part) or {}


def seen(a: dict, sid: str, part: str, expectation: str) -> str:
    """What the check looked at for one side – another value later: the submission has changed since."""
    r = _result(a, sid, part)
    what = [[c.get(k) or "" for k in ("status", "quote", "note")] for c in r.get("checks") or [] if c["expectation"] == expectation] if expectation \
        else [r.get("points"), r.get("comment") or "", r.get("positives"), r.get("negatives")]
    text = library.text_hash((a["submissions"].get(sid) or {}).get("transcript", ""))
    return hashlib.sha1(json.dumps([what, text], ensure_ascii=False).encode()).hexdigest()[:10]


def as_now(flag: dict, a: dict) -> None:
    """An open case shows and copies the present judgements: the teacher may have changed one since the check ran (#237).
    'closed' while both are judged the same ('equal') or its task is deleted ('gone'); 'outdated' when a submission has
    changed since the check, so the reasons may no longer fit (#230)."""
    flag.pop("closed", None)
    flag.pop("outdated", None)
    if flag.get("resolved"):
        return
    if flag.get("keys") and flag["keys"][0] not in (a.get("labels") or {}).values():
        flag["closed"] = "gone"
        return
    sides = [flag[k] for k in "ab" if flag.get(k)]
    for side in sides:
        r = _result(a, side.get("sid"), flag.get("part"))
        if flag.get("expectation"):
            now = next((c["status"] for c in r.get("checks") or [] if c["expectation"] == flag["expectation"]), None)
            if now:
                side["status"] = now
        elif "points" in side:
            side["points"] = r.get("points")
    value = [s.get("points" if flag.get("kind") == "points" else "status") for s in sides]
    if len(value) == 2 and value[0] is not None and value[0] == value[1]:
        flag["closed"] = "equal"
    elif any(s.get("seen") and s["seen"] != seen(a, s["sid"], flag["part"], flag.get("expectation") or "") for s in sides):
        flag["outdated"] = True
