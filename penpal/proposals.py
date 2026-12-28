"""The assistant's proposals for the steps of an assignment (#232): read again, give a page to another pupil, correct a passage
of the text, assess the class, check consistency. A proposal is a card; applying does what the window's own button does (ADR 0010).
Confirming, deleting, output and settings are not among them – there the assistant says where the teacher does it."""
import copy

from . import library, pageorder, privacy

_str, _int = {"type": "string"}, {"type": "integer"}


def _tool(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description + " The teacher applies it with one click.",
            "parameters": {"type": "object", "properties": props, "required": required}}}


TOOLS = [
    _tool("read_page_again", "Propose to read one page of a pupil's work again from the photo.",
          {"pupil": _str, "page": _int | {"description": "page number within the work (1 = first)"}, "reason": _str}, ["pupil", "page", "reason"]),
    _tool("read_class_again", "Propose to read all handwritten pages of the class again. Checked and typed texts stay.", {"reason": _str}, ["reason"]),
    _tool("give_page", "Propose to give a page to another pupil.",
          {"from_pupil": _str | {"description": "whose work it is in now; empty = one of the pages without a pupil"},
           "page": _int | {"description": "page number within that work, or among the pages without a pupil"},
           "to_pupil": _str, "reason": _str}, ["page", "to_pupil", "reason"]),
    _tool("correct_text", "Propose to correct a reading error in a pupil's text. Only where the photo shows other words than the text – "
          "never correct the pupil's own mistakes.",
          {"pupil": _str, "old": _str | {"description": "the exact passage as it stands in the text, within one line, long enough to occur only once"},
           "new": _str, "reason": _str}, ["pupil", "old", "new", "reason"]),
    _tool("assess_class", "Propose to assess the class: the works without an assessment, or (again=true) all that are not confirmed; "
          "what the teacher changed stays.", {"again": {"type": "boolean"}, "reason": _str}, ["reason"]),
    _tool("check_consistency", "Propose to compare the judgements of all works with their reasons.", {"reason": _str}, ["reason"]),
]
NAMES = tuple(x["function"]["name"] for x in TOOLS)
KINDS = ("read", "read_class", "give", "text", "assess_class", "consistency")
WHOLE = ("read_class", "assess_class", "consistency")  # about the class, not one pupil


def pages_of(a: dict, sid: str | None) -> list[dict]:
    return sorted((p for p in a["pages"] if (p.get("student_id") or None) == (sid or None)), key=pageorder.key)


def _page(a: dict, sid: str | None, n) -> dict | str:
    pages = pages_of(a, sid)
    if not 1 <= int(n or 0) <= len(pages):
        return f"No such page – there are {len(pages)}." if pages else "There are no pages there."
    return pages[int(n) - 1]


def to_assess(a: dict, again: bool) -> list[str]:
    return [sid for sid, s in a["submissions"].items() if s.get("transcript") and not s.get("confirmed") and (again or not s.get("assessment"))]


def propose(name: str, args: dict, a: dict, cls: dict, find) -> tuple[dict, str] | str:
    """(card, what the model is told) – or why there is no card. find(name) → (sid, label) or the reason why not."""
    def pupil(key):
        hit = find(args.get(key) or "")
        if isinstance(hit, str):
            raise LookupError(hit)
        return hit[0]
    try:
        if name == "read_page_again":
            sid = pupil("pupil")
            p = _page(a, sid, args.get("page"))
            if isinstance(p, str):
                return p
            if p.get("typed") or (a["submissions"].get(sid) or {}).get("free_text"):
                return "This text was typed in, not read from a photo – reading again would not change it."
            return {"kind": "read", "sid": sid, "page_id": p["id"], "page": int(args["page"])}, "read this page again"
        if name == "give_page":
            src = pupil("from_pupil") if (args.get("from_pupil") or "").strip() else None
            to = pupil("to_pupil")
            p = _page(a, src, args.get("page"))
            if isinstance(p, str):
                return p
            if src == to:
                return "The page already belongs to this pupil."
            return {"kind": "give", "sid": to, "from": src, "page_id": p["id"], "page": int(args["page"])}, "give this page to the pupil"
        if name == "correct_text":
            sid = pupil("pupil")
            where = _passage(a, sid, privacy.from_pseudonyms(args.get("old") or "", cls), privacy.from_pseudonyms(args.get("new") or "", cls))
            return where if isinstance(where, str) else ({"kind": "text", "sid": sid} | where, "correct this passage")
    except LookupError as e:
        return str(e)
    if name == "read_class_again":
        return {"kind": "read_class", "sid": ""}, "read the class again"
    if name == "assess_class":
        again = args.get("again") is True
        if not (a["template"].get("teacher_focus") or "").strip():
            return "Cannot assess yet: the teacher's guidance for this test is missing."
        if not (ids := to_assess(a, again)):
            return "Nothing to assess: " + ("no work with a text that is not confirmed." if again else
                                            "every work with a text has an assessment (again=true assesses them anew).")
        return {"kind": "assess_class", "sid": "", "again": again, "n": len(ids)}, f"assess {len(ids)} work(s)"
    if sum(1 for s in a["submissions"].values() if s.get("assessment")) < 2:
        return "At least two assessed works are needed to compare them."
    return {"kind": "consistency", "sid": ""}, "check consistency"


def _passage(a: dict, sid: str, old: str, new: str) -> dict | str:
    """Where the passage stands, if it stands there exactly once."""
    if not old.strip() or old == new:
        return "Name the exact passage and what it should be."
    if "\n" in old or "\n" in new:
        return "Only a passage within one line can be corrected this way."
    sub = a["submissions"].get(sid) or {}
    if sub.get("free_text"):
        places = [{"page_id": None, "line": None, "text": sub.get("transcript") or ""}]
    else:
        places = [{"page_id": p["id"], "line": i, "text": x.get("text") or ""} for p in pages_of(a, sid) if not p.get("typed")
                  for i, x in enumerate(p.get("lines") or [])]
    hits = [x for x in places if old in x["text"]]
    n = sum(x["text"].count(old) for x in hits)
    if n != 1:
        return (f"This passage occurs {n} times – give a longer one." if n else
                "This passage is not in the text word for word (or the text has no lines to correct) – nothing proposed.")
    x = hits[0]
    return {"page_id": x["page_id"], "line": x["line"], "at": x["text"].index(old), "before": old, "after": new}


def about(a: dict, card: dict) -> list[str]:
    """The pupils whose work the card touches."""
    return list(a["submissions"]) if card["kind"] in WHOLE else [x for x in (card.get("from"), card["sid"]) if x]


def refused(a: dict, cls: dict, card: dict, shown: dict, busy) -> str | None:
    """Why the card cannot be applied now (text key), None when it can."""
    if any(busy(sid) for sid in about(a, card)):
        return "ch_busy_class" if card["kind"] in WHOLE else "ch_busy"
    if card["kind"] in WHOLE:
        if card["kind"] == "assess_class" and not (a["template"].get("teacher_focus") or "").strip():
            return "gd_need_first"
        return "ch_nothing_left" if card["kind"] == "assess_class" and not to_assess(a, card["again"]) else None
    there = {s["id"] for s in cls["students"]}
    if card["sid"] not in there:
        return "ch_pupil_gone"
    subs = [a["submissions"].get(sid) or {} for sid in about(a, card)]
    if any(s.get("confirmed") for s in subs) and not shown.get("confirmed") \
            or card["kind"] == "read" and subs[0].get("transcript_status") == "checked" and not shown.get("checked"):
        return "ch_card_old"
    if card["page_id"]:
        p = next((p for p in a["pages"] if p["id"] == card["page_id"]), None)
        if not p:
            return "ch_page_gone"
        if (p.get("student_id") or None) != (card["from"] if card["kind"] == "give" else card["sid"]):
            return "ch_stale"
    return "ch_stale" if card["kind"] == "text" and not _stands(a, card, card["before"]) else None


def _stands(a: dict, card: dict, text: str) -> bool:
    """Is `text` still where the card found the passage?"""
    sub = a["submissions"].get(card["sid"]) or {}
    if card["page_id"] is None:
        whole = sub.get("transcript") or "" if sub.get("free_text") else ""
    else:
        p = next((p for p in a["pages"] if p["id"] == card["page_id"]), {})
        lines = p.get("lines") or []
        whole = lines[card["line"]].get("text") or "" if card["line"] < len(lines) and not sub.get("free_text") else ""
    return whole[card["at"]:card["at"] + len(text)] == text and (bool(text) or bool(whole))


def put_text(api, a: dict, card: dict, old: str, new: str) -> None:
    """The passage old → new, saved the way the window saves a corrected line."""
    swap = lambda s: s[:card["at"]] + new + s[card["at"] + len(old):]  # noqa: E731
    if card["page_id"] is None:
        with library.editing(a["id"]) as now:
            sub = now["submissions"][card["sid"]]
            sub["transcript"] = swap(sub["transcript"])
        return
    lines = copy.deepcopy(next(p for p in a["pages"] if p["id"] == card["page_id"])["lines"])
    lines[card["line"]]["text"] = swap(lines[card["line"]]["text"])
    api.save_lines(a["id"], card["page_id"], lines)


OWNER = ("student_id", "sorted_by", "taken_off", "group", "match", "pos", "pos_by")


def apply(api, a: dict, card: dict) -> tuple[bool, dict]:
    """Does it. (worked, what the card keeps for undo)."""
    kind, aid = card["kind"], a["id"]
    if kind == "text":
        put_text(api, a, card, card["before"], card["after"])
        return True, {}
    if kind == "give":
        was = {p["id"]: {k: copy.deepcopy(p[k]) for k in OWNER if k in p} for p in a["pages"]}
        now = api.assign_page(aid, card["page_id"], card["sid"])
        moved = [p["id"] for p in now["pages"] if p.get("student_id") != was.get(p["id"], {}).get("student_id")]
        return True, {"pages": {i: was[i] for i in moved if i in was}}
    if kind == "read":
        return bool(api.reread_page(aid, card["page_id"])), {}
    if kind == "read_class":
        return api.reread_all(aid)["ok"], {}
    if kind == "consistency":
        return bool(api.check_consistency(aid)), {}
    return (api.reassess_all(aid)["ok"] if card["again"] else bool(api.assess(aid))), {}


def undo(api, a: dict, card: dict) -> str | None:
    """Takes a corrected passage or a given page back; the reason (text key) if something changed since."""
    if card["kind"] == "text":
        if not _stands(a, card, card["after"]):
            return "ch_stale_undo"
        put_text(api, a, card, card["after"], card["before"])
        return None
    if card["kind"] != "give":
        return "ch_not_open"
    with library.editing(a["id"]) as now:
        pages = {p["id"]: p for p in now["pages"]}
        if any(i not in pages or pages[i].get("student_id") != card["sid"] for i in card["pages"]):
            return "ch_stale_undo"
        for i, fields in card["pages"].items():
            for k in OWNER:
                pages[i].pop(k, None)
            pages[i].update(fields)
        pageorder.apply(now["pages"])
        api._runner._rebuild_transcripts(now)
    return None
