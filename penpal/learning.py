"""PenPal learns the teacher's preferences – as readable rules, never hidden.

1. observe: when the teacher confirms a pupil's work, every difference between the
   AI proposal and the teacher's final version is stored as an "observation"
   (status of an expectation changed, points changed, comment rewritten, an error
   removed, a transcription corrected …).
2. learn: the model turns new observations into a few GENERAL rules (no pupil
   names, no pupils' sentences). Existing rules are refined instead of piling up.
   Both are suggestions and need two different observations (ADR 0006).
3. apply: the active rules for a step (reading / errors / marking / feedback) and
   subject are handed to the model with every request.
4. document: every change of a rule is logged (who, when, before/after). The
   teacher can edit, pause, delete or add rules at any time.
"""

import json
import time
import uuid
from pathlib import Path

from . import config, grading, library, notices, ollama, scales, session, vault

AREAS = ("reading", "errors", "marking", "feedback")
MIN_EVIDENCE = 2  # a single correction never becomes a rule (tests showed over-generalisation)
LEARN_EVERY = 5  # learn automatically after this many new observations


def _dir() -> Path:
    d = library.root() / "gelernt"
    d.mkdir(exist_ok=True)
    return d


def _load(name: str, default):
    f = _dir() / name
    try:
        return json.loads(vault.read_text(f))
    except OSError:
        return default
    except ValueError:  # damaged: set aside before the next save takes its place, the teacher is told (#261)
        aside = f.with_name(f"{f.stem}-defekt-{time.time_ns()}.json")
        f.rename(aside)
        notices.add("bell_rules_damaged", {"file": aside.name})
        return default


def _save(name: str, data) -> None:
    f = _dir() / name
    tmp = f.with_suffix(".tmp")
    vault.write_text(tmp, json.dumps(data, indent=1, ensure_ascii=False))
    tmp.replace(f)


def rules() -> list[dict]:
    return _load("regeln.json", [])


def observations() -> list[dict]:
    return _load("beobachtungen.json", [])


def changelog() -> list[dict]:
    return _load("protokoll.json", [])


def _log(action: str, rule: dict, by: str, before: str | None = None) -> None:
    log = changelog()
    log.append({"at": time.strftime("%Y-%m-%d %H:%M"), "action": action, "rule": rule.get("id"),
                "text": rule.get("text"), "before": before, "by": by})
    _save("protokoll.json", log[-2000:])


# --------------------------------------------------------------------------- observe

def _nameless(text: str, names) -> str:
    from .privacy import mask_text, name_parts
    return mask_text(text or "", name_parts(names), "[Name]")


def _mask(text: str, names: list[str]) -> str:
    """Observations may quote a pupil's words (the beginning is enough) – but never their names."""
    return _nameless(text, names)[:300]


def note(cls: dict, o: dict) -> None:
    """One decision the teacher asked PenPal to remember (e.g. how to treat similar answers)."""
    names = [s["name"] for s in cls["students"]]
    o = dict(o, subject=cls["subject"], at=time.strftime("%Y-%m-%d"),
             quotes=[_mask(q, names) for q in o.get("quotes") or []], ai=_mask(o.get("ai", ""), names))
    _save("beobachtungen.json", observations() + [o])


def follow(a: dict, cls: dict, student_id: str) -> int:
    """After every change of a work: only a confirmed one teaches, and only what differs from the proposal now. What a
    confirmation taken back had shown (and no rule rests on yet) no longer counts. Returns # observations of this work."""
    new = observe(a, cls, student_id) if (a["submissions"].get(student_id) or {}).get("confirmed") else []
    _replace(f"{a['id']}:{student_id}", new)
    return len(new)


def follow_all(a: dict, cls: dict) -> None:
    """After a change that can take a confirmation from several works or bring it back (bin, scale of the class)."""
    for sid in a["submissions"]:
        follow(a, cls, sid)


def _said(o: dict) -> tuple:
    """What the teacher corrected – the same after the assignment or task got another title or the pupil another name."""
    task = o.get("task") or str(o.get("part") or "").split(" ")[0]  # noted before 'task' was kept: 'A1 Title'
    return (task, *(o.get(k) for k in ("kind", "mark", "expectation", "ai", "teacher")))


def _replace(key: str, new: list[dict]) -> None:
    """The observations of one work as they are now. A correction seen before stays the same piece of evidence – also one
    that is learned already: confirming again does not count it twice."""
    before = observations()
    known = [o for o in before if o.get("key") == key]
    now = []
    for o in new:
        same = next((k for k in known if _said(k) == _said(o)), None)
        if same:
            known.remove(same)
        now.append(o | {"key": key, "learned": False} | {k: same[k] for k in ("at", "learned", "looked") if same and k in same})
    after = [o for o in before if o.get("key") != key] + [k for k in known if k.get("learned")] + now
    if after != before:
        _save("beobachtungen.json", after[-3000:])


def observe(a: dict, cls: dict, student_id: str) -> list[dict]:
    """Compare AI proposal and the teacher's final version of one pupil's work (follow stores the result)."""
    sub = a["submissions"].get(student_id) or {}
    ass = sub.get("assessment") or {}
    names = [s["name"] for s in cls["students"]]
    subj = cls["subject"]
    ctx = {"subject": subj, "assignment": a["title"], "at": time.strftime("%Y-%m-%d")}
    new = []
    parts = {p["id"]: p for b in a["template"]["blocks"] if b["kind"] == "parts" for p in b["parts"]}
    chat = {c["task"]: c for m in session.messages(a) for c in m.get("changes") or []
            if c.get("kind") == "points" and c.get("status") == "applied" and c.get("sid") == student_id}
    for pid, r in (ass.get("parts") or {}).items():
        p = parts.get(pid, {})
        said = chat.get(pid) or {}
        said = said if said.get("after") == r.get("points") else {}  # changed again since: no longer the assistant's change
        reason = {"reason": _mask(said["reason"], names)} if said.get("reason") else {}
        ticked = False  # points and ticks of one task are one correction: the points follow from the ticks
        for c in r.get("checks") or []:
            ticked |= bool(c.get("ai_status")) and c["status"] != c["ai_status"]
            if c.get("ai_status") and c["status"] != c["ai_status"] and c.get("noted") != c["status"]:
                new.append(ctx | {"area": "marking", "kind": "status", "task": pid, "part": f"{pid} {p.get('title', '')}",
                                  "expectation": c["expectation"], "ai": c["ai_status"], "teacher": c["status"],
                                  "pupil_words": _mask(c.get("quote", ""), names)} | reason)
        if r.get("ai_points") is not None and r.get("points") is not None and r["points"] != r["ai_points"] \
                and (said and not ticked or not r.get("checks")):
            new.append(ctx | {"area": "marking", "kind": "points", "task": pid, "part": f"{pid} {p.get('title', '')}",
                              "ai": r["ai_points"], "teacher": r["points"], "max": p.get("max")} | reason)
        if r.get("ai_comment") is not None and (r.get("comment") or "").strip() != r["ai_comment"].strip():
            new.append(ctx | {"area": "feedback", "kind": "comment", "task": pid, "part": pid,
                              "ai": _mask(r["ai_comment"], names), "teacher": _mask(r.get("comment", ""), names)})
    fb, ai_fb = ass.get("feedback") or {}, (ass.get("feedback") or {}).get("ai") or {}
    for key in ("overall",):
        if ai_fb.get(key) is not None and (fb.get(key) or "").strip() != ai_fb[key].strip():
            new.append(ctx | {"area": "feedback", "kind": key, "ai": _mask(ai_fb[key], names),
                              "teacher": _mask(fb.get(key, ""), names)})
    for e in sub.get("removed_errors") or []:
        new.append(ctx | {"area": "errors", "kind": "not_an_error", "mark": e.get("mark"),
                          "ai": f"{_mask(e.get('quote', ''), names)} → {e.get('correction', '')}"})
    if ass.get("deduction_ai") is not None and ass.get("deduction") != ass.get("deduction_ai"):
        new.append(ctx | {"area": "marking", "kind": "deduction", "ai": ass["deduction_ai"], "teacher": ass.get("deduction"),
                          "per100": (ass.get("error_stats") or {}).get("per100")})
    scale = scales.for_class(cls, config.load().get("custom_scales"), a)
    ai_label = grading.checklist_grade(a["template"], ass, scale)  # the checklist grade, 'Note der KI' (ADR 0015)
    if sub.get("final_override") and sub["final_override"] != ai_label:
        new.append(ctx | {"area": "marking", "kind": "grade_override", "teacher": sub["final_override"]}
                   | ({"ai": ai_label} if ai_label else {}))
    # transcription corrections (line view)
    for pid in sub.get("pages", []):
        page = next((p for p in a["pages"] if p["id"] == pid), {})
        for l in page.get("lines") or []:
            if l.get("ai") is not None and l.get("text") != l["ai"]:
                new.append(ctx | {"area": "reading", "kind": "line", "ai": _mask(l["ai"], names),
                                  "teacher": _mask(l.get("text", ""), names)})
    return new


def pending() -> int:
    return sum(1 for o in observations() if not o.get("learned"))


def due() -> bool:
    """Enough new observations to learn from by itself – those looked at before (waiting for more) do not count."""
    return sum(1 for o in observations() if not o.get("learned") and not o.get("looked")) >= LEARN_EVERY


# --------------------------------------------------------------------------- learn

LEARN_SCHEMA = {"type": "object", "properties": {"ops": {"type": "array", "items": {"type": "object", "properties": {
    "op": {"type": "string", "enum": ["add", "update", "keep"]},
    "id": {"type": "string"}, "text": {"type": "string"},
    "area": {"type": "string", "enum": list(AREAS)},
    "subject": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "integer"}}},
    "required": ["op", "text", "area", "subject", "evidence"]}}}, "required": ["ops"]}


def learn(model: str, names_to_hide: list[str], cancel=None, on_token=None) -> dict:
    """Turn new observations into general rules. Returns {"added": n, "updated": n}."""
    obs = observations()
    todo = [(i, o) for i, o in enumerate(obs) if not o.get("learned")][-60:]
    if not todo:
        return {"added": 0, "updated": 0}
    current = [r for r in rules() if r.get("by") == "PenPal" or r.get("active", True)]
    listing = "\n".join(f"{n}. [{o['area']} · {o['subject']} · {o['kind']}] " + json.dumps(
        {k: v for k, v in o.items() if k not in ("area", "subject", "kind", "key", "learned", "looked", "tries", "at", "assignment", "task")},
        ensure_ascii=False) for n, (_, o) in enumerate(todo, 1))
    rules_txt = "\n".join(f"- id={r['id']} [{r['area']} · {r.get('subject') or 'all'}] {_nameless(r['text'], names_to_hide)}" for r in current) or "(none yet)"
    prompt = (
        "A teacher corrected an AI marking assistant. Below are OBSERVATIONS (AI proposal vs. the teacher's final "
        "decision) and the CURRENT RULES the assistant already follows.\n"
        "Derive what the teacher consistently wants, as short, GENERAL, actionable rules for the assistant "
        "(e.g. 'Count a paraphrase of the core thesis as fulfilled', 'Keep comments to two sentences and start "
        "with something positive', \"Mark 'das/dass' errors as R, not Gr\").\n"
        "Rules:\n- Only derive a rule if the observations really support it (usually 2 or more consistent ones; "
        "a single very clear correction may do).\n- Prefer refining an existing rule ('update' with its id) over "
        "adding a near-duplicate. Use 'keep' for nothing.\n- NEVER include names of pupils or quotes from pupils' "
        "texts in a rule. Rules must be general.\n- area: reading (transcription), errors (language-error "
        "marking), marking (points/expectations), feedback (comments).\n- subject: the subject id the rule is "
        "for, or 'all' if it is general.\n- evidence: the observation numbers it is based on.\n"
        "- Write the rule text in German.\n\n"
        f"CURRENT RULES:\n{rules_txt}\n\nOBSERVATIONS:\n{listing}"
    )
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], LEARN_SCHEMA,
                           options={"temperature": 0.1}, cancel=cancel, on_token=on_token)
    added = updated = 0
    rs = rules()
    by_id = {r["id"]: r for r in rs}
    auto = bool(config.load().get("auto_rules", False))
    today = time.strftime("%Y-%m-%d")
    used = set()  # observations a rule covers now
    for op in res.get("ops", []):
        ev = [todo[n - 1][1] for n in dict.fromkeys(op.get("evidence", [])) if 1 <= n <= len(todo)]  # one named twice is one
        ids = {id(o) for o in ev}
        r = by_id.get(op.get("id")) if op.get("op") in ("update", "keep") else None
        text = _nameless(op.get("text", "").strip(), names_to_hide)
        if r and (op["op"] == "keep" or r["text"].strip() == text):
            used |= ids  # the rule says so already
            continue
        if not text or op.get("op") == "keep" or "[Name]" in text:
            continue
        if op["op"] == "update" and (not r or r.get("by") == "Lehrkraft" and r.get("locked")):
            continue  # rules written by the teacher are not rewritten automatically
        if len(ev) < MIN_EVIDENCE:
            continue  # not enough support yet – the observations stay and count next time
        used |= ids
        came_from = {str(o.get("key", "")).split(":")[0] for o in ev if o.get("key")}  # which assignments taught it
        if r and not auto and not r.get("suggested"):  # in use: the teacher decides on the new wording first
            # one open suggestion per rule – unless the teacher has already worked on that one
            r = next((x for x in rs if x.get("refines") == r["id"] and not x.get("locked")), None) or r
        if r and (auto or r.get("suggested")):
            before = r["text"]
            r["from"] = sorted(set(r.get("from") or []) | came_from)
            r.update(text=text, updated=today, evidence=r.get("evidence", 0) + len(ev))
            if not r.get("suggested"):  # applies at once: marked until the teacher looked
                r.update(refined=today, before=r.get("before") if r.get("refined") else before)
            _log("refined", r, "PenPal", before)
            updated += 1
            continue
        new = {"id": library.new_id(), "text": text, "area": op.get("area", "marking"),
               "subject": "" if op.get("subject") in ("all", "", None) else op["subject"],
               "active": auto, "suggested": not auto, "new": True, "by": "PenPal", "evidence": len(ev),
               "examples": [{k: o.get(k) for k in ("kind", "ai", "teacher", "expectation") if o.get(k) is not None} for o in ev[:3]],
               "created": today, "updated": today, "from": sorted(came_from)}
        if r:
            new.update(refines=r["id"], area=r["area"], subject=r.get("subject", ""))
        rs.append(new)
        by_id[new["id"]] = new
        _log("learned", new, "PenPal", r["text"] if r else None)
        updated, added = updated + bool(r), added + (not r)
    _save("regeln.json", rs)
    old = time.strftime("%Y-%m-%d", time.localtime(time.time() - 42 * 86400))
    done = {}  # what happens to each observation looked at – applied to the list as it is NOW
    for _, o in todo:
        # used observations are done; the others get another chance until they are older than ~6 weeks
        done[json.dumps(o, sort_keys=True)] = {"looked": True, "learned": id(o) in used or o.get("at", "9999") < old}
    fresh = observations()  # the teacher may have confirmed more pupils while the AI was thinking
    for o in fresh:
        o.update(done.get(json.dumps(o, sort_keys=True), {}))
    _save("beobachtungen.json", fresh)
    return {"added": added, "updated": updated}


# --------------------------------------------------------------------------- apply

def rules_text(area: str, subject: str) -> str:
    """Active rules for one step, ready to put into a prompt ('' if none). Suggestions are not applied. A rule applies to
    other classes too: the pupils' names of every class are hidden (#242)."""
    from .privacy import mask_text, name_parts
    rs = [r for r in rules() if r.get("active", True) and not r.get("suggested") and r["area"] == area and (not r.get("subject") or r["subject"] == subject)]
    if not rs:
        return ""
    return ("\nThe teacher's preferences (learned from earlier corrections – follow them):\n" +
            mask_text("\n".join(f"- {r['text']}" for r in rs), name_parts(s["name"] for c in library.list_classes() for s in c["students"])) + "\n")


# --------------------------------------------------------------------------- teacher edits rules

def marked_refined(rs: list[dict]) -> list[dict]:
    """Rules PenPal refined and the teacher has not looked at yet – also those refined before this mark existed
    (found in the change log, unless the teacher changed the rule afterwards)."""
    last: dict[str, dict] = {}
    for entry in changelog():
        last[entry.get("rule")] = entry
    for r in rs:
        e = last.get(r["id"])
        if "refined" not in r and e and e["action"] == "refined":
            r["refined"], r["before"] = e["at"][:10], e.get("before")
    return rs


def suggest(text: str, area: str, subject: str, source: str = "chat", names: list[str] | tuple = ()) -> dict:
    """A rule that came out of a conversation with the assistant: a suggestion under 'Learned' – the teacher accepts
    or rejects it there (never active by itself). names: the pupils', hidden in the text – it goes to the AI later."""
    rs = rules()
    r = {"id": uuid.uuid4().hex[:8], "text": _nameless(text.strip(), names), "area": area if area in AREAS else "marking", "subject": subject,
         "active": False, "suggested": True, "new": True, "by": "PenPal", "evidence": 1, "source": source,
         "created": time.strftime("%Y-%m-%d"), "updated": time.strftime("%Y-%m-%d")}
    _save("regeln.json", rs + [r])
    _log("learned", r, "PenPal")
    return r


def save_rule(rule: dict) -> list[dict]:
    rs = rules()
    old = next((r for r in rs if r["id"] == rule.get("id")), None)
    target = next((r for r in rs if old and rule.get("active") and r["id"] == old.get("refines")), None)
    if target:  # a refinement accepted: the rule gets the new wording and applies (also when paused), the suggestion is done
        before, text = target["text"], (rule.get("text") or old["text"]).strip()
        target.update(text=text, active=True, updated=time.strftime("%Y-%m-%d"), new=False, refined=False, before=None,
                      evidence=target.get("evidence", 0) + old.get("evidence", 0), examples=old.get("examples") or [],
                      **{"from": sorted({*(target.get("from") or []), *(old.get("from") or [])})})
        if old.get("locked") or text != old["text"].strip():  # the teacher's own words
            target.update(by="Lehrkraft", locked=True)
        rs.remove(old)
        _log("accepted", target, "Lehrkraft", before)
    elif old:
        before = old["text"]
        old.update({k: rule[k] for k in ("text", "area", "subject", "active") if k in rule})
        if rule.get("active"):
            old["suggested"] = False
        old["updated"], old["new"] = time.strftime("%Y-%m-%d"), False
        if rule.get("ack_refined") or before != old["text"]:  # the teacher looked at the refinement (or rewrote it)
            old["refined"], old["before"] = False, None
        if before != old["text"]:
            old["by"], old["locked"] = "Lehrkraft", True
        _log("edited" if before != old["text"] else ("accepted" if rule.get("accept") else ("activated" if old.get("active") else "paused")), old, "Lehrkraft", before)
    else:
        r = {"id": library.new_id(), "text": rule["text"].strip(), "area": rule.get("area", "marking"),
             "subject": rule.get("subject", ""), "active": True, "by": "Lehrkraft", "locked": True, "evidence": 0,
             "created": time.strftime("%Y-%m-%d"), "updated": time.strftime("%Y-%m-%d")}
        rs.append(r)
        _log("added", r, "Lehrkraft")
    _save("regeln.json", rs)
    return rs


def delete_rule(rule_id: str) -> list[dict]:
    rs = rules()
    r = next((x for x in rs if x["id"] == rule_id), None)
    if r:
        rs.remove(r)
        _log("deleted", r, "Lehrkraft")
        _save("regeln.json", rs)
    return rs


def seen(rule_id: str) -> None:
    rs = rules()
    for r in rs:
        if r["id"] == rule_id:
            r["new"] = False
    _save("regeln.json", rs)


def forget_observations() -> None:
    """Delete all collected observations (rules stay)."""
    _save("beobachtungen.json", [])
    _log("observations_deleted", {"id": None, "text": ""}, "Lehrkraft")
