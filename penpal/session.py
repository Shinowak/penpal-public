"""A submission's session (ADR 0017): what happened to it, in order, and the conversation held about it. It lives in the
submission, so it goes to the bin, comes back and is deleted with it. Questions about the whole assignment keep their
conversation at the assignment.

The events are found at every save by comparing with what the session saw last – whoever changed the submission,
nothing has to report it."""
import hashlib
import json
import time
import uuid

TOGETHER = 600  # seconds: the teacher's changes to the same thing within this time are one event


def new() -> dict:
    return {"id": uuid.uuid4().hex[:8], "chat": [], "events": [], "seen": {}}


def _of(a: dict, sid: str) -> dict:
    return ((a.get("submissions") or {}).get(sid) or {}).get("session") or {}


# --------------------------------------------------------------------------- conversation

def conversation(a: dict, sid: str = "") -> list[dict]:
    """The conversation about one submission; without sid the one about the assignment."""
    return (_of(a, sid) if sid else a).get("chat") or []


def _all(a: dict):
    """Every session, also those in the bin."""
    subs = [*(a.get("submissions") or {}).values(), *(s for e in a.get("trash") or [] for s in (e.get("subs") or {}).values())]
    return (s["session"] for s in subs if s.get("session"))


def messages(a: dict):
    """Every message of every conversation of this assignment."""
    yield from a.get("chat") or []
    for s in _all(a):
        yield from s.get("chat") or []


def say(a: dict, sid: str, message: dict, where: str | None = None) -> str | None:
    """Add a message; returns the session's id. where: the session the question was asked in – the answer goes there, also
    when the submission lies in the bin by now, and nowhere when it is gone for good."""
    if not sid:
        a.setdefault("chat", []).append(message)
        return None
    if where:
        s = next((s for s in _all(a) if s.get("id") == where), None)
    else:
        from . import library
        s = library.submission(a, sid).setdefault("session", new())
    if s is None:
        return None
    s.setdefault("chat", []).append(message)
    return s["id"]


def clear(a: dict, sid: str = "") -> None:
    """The conversation goes, the events stay."""
    (_of(a, sid) if sid else a)["chat"] = []


# --------------------------------------------------------------------------- events

def _hash(x) -> str:
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]


def _look(sub: dict, pages: list[dict], keys: dict[str, str]) -> dict:
    """What the session compares."""
    ass = sub.get("assessment") or {}
    fb = ass.get("feedback") or {}
    return {
        "read": _hash(sorted([p["id"], p.get("read_by"), [l.get("ai") or l.get("text", "") for l in p.get("lines") or []]] for p in pages)),
        "text": _hash(sub["transcript"]) if sub.get("transcript") else "",
        "checked": sub.get("transcript_status") == "checked",
        "made": ass.get("created") or (0 if ass else None),
        "parts": {keys.get(pid, pid): {"points": r.get("points"), "ticks": _hash([c.get("status") for c in r.get("checks") or []]),
                                       "comment": _hash(r.get("comment") or ""), "lists": _hash([r.get("positives"), r.get("negatives")])}
                  for pid, r in (ass.get("parts") or {}).items()},
        "rest": {"feedback": _hash({k: v for k, v in fb.items() if k != "ai"}), "language": _hash(ass.get("language_scores")),
                 "deduction": ass.get("deduction"), "errors": _hash(sub.get("errors") or [])},
        "confirmed": bool(sub.get("confirmed")),
        "grade": sub.get("final_override"),
    }


def _changes(was: dict, now: dict, sub: dict, pages: list[dict], label: dict[str, str], events: list[dict]):
    """The events that lead from `was` to `now`."""
    if now["text"] and now["read"] != was.get("read"):
        yield {"k": "read", "by": sorted({p["read_by"] for p in pages if p.get("read_by")})}
    elif now["text"] != was.get("text", ""):
        yield {"k": "text"}
    if now["checked"] != was.get("checked", False):
        yield {"k": "checked" if now["checked"] else "unchecked"}
    if now["made"] != was.get("made"):
        ass = sub.get("assessment") or {}
        if now["made"] is None:
            yield {"k": "assessment_gone"}
        elif any(e.get("made") == now["made"] for e in events):  # an earlier one put back (undo)
            yield {"k": "assessment_back", "made": now["made"]}
        else:
            yield {"k": "assessed", "made": now["made"], "model": ass.get("model"), "thinking": ass.get("thinking"),
                   "points": {pid: r.get("points") for pid, r in (ass.get("parts") or {}).items()}}
    elif now["made"] is not None:
        for key, r in now["parts"].items():
            old = (was.get("parts") or {}).get(key)
            if old and (what := [k for k in r if r[k] != old.get(k)]):
                yield {"k": "changed", "key": key, "task": label.get(key, key), "what": what} \
                    | ({"from": old["points"], "to": r["points"]} if "points" in what else {})
        if what := [k for k, v in now["rest"].items() if v != (was.get("rest") or {}).get(k)]:
            yield {"k": "changed", "what": what}
    if now["confirmed"] != was.get("confirmed", False):
        yield {"k": "confirmed" if now["confirmed"] else "unconfirmed"}
    if now["grade"] != was.get("grade"):
        yield {"k": "grade", "from": was.get("grade"), "to": now["grade"]}


def _add(events: list[dict], e: dict, at: float) -> None:
    last = events[-1] if events else {}
    if e["k"] in ("text", "changed") and all(last.get(x) == e.get(x) for x in ("k", "key")) and at - last["at"] < TOGETHER:
        if "what" in e:
            last["what"] = sorted({*last["what"], *e["what"]})
        if "to" in e:
            last.setdefault("from", e["from"])
            last["to"] = e["to"]
        last["at"] = at
    else:
        events.append({"at": at, **e})


def settle(a: dict) -> None:
    """At every save: what happened to each submission since the last one goes into its session. A submission from before
    there were sessions starts with an empty one."""
    keys = a.get("labels") or {}
    label, at, pages = {k: pid for pid, k in keys.items()}, time.time(), {}
    for p in a.get("pages") or []:
        pages.setdefault(p.get("student_id"), []).append(p)
    for sid, sub in (a.get("submissions") or {}).items():
        now = _look(sub, pages.get(sid, []), keys)
        s = sub.get("session")
        if s is None:
            if sub.get("transcript") or sub.get("assessment"):
                sub["session"] = new() | {"seen": now}
            continue
        was = s.get("seen") or {}
        if was != now:
            for e in list(_changes(was, now, sub, pages.get(sid, []), label, s["events"])):
                _add(s["events"], e, at)
            s["seen"] = now


def told(a: dict, sid: str) -> str:
    """The events as the AI reads them."""
    said = {"read": "text read", "text": "text corrected", "checked": "text checked by the teacher", "unchecked": "text no longer checked",
            "assessed": "assessed", "assessment_gone": "assessment removed", "assessment_back": "earlier assessment put back",
            "changed": "changed", "confirmed": "confirmed by the teacher", "unconfirmed": "no longer confirmed", "grade": "grade set by the teacher"}
    out = []
    for e in _of(a, sid).get("events") or []:
        more = [str(e[k]) for k in ("task", "model") if e.get(k)] + (["by " + ", ".join(e["by"])] if e.get("by") else [])
        more += [", ".join(e["what"])] if e.get("what") else []
        more += [f"{'–' if e.get('from') is None else e['from']} → {'–' if e.get('to') is None else e['to']}"] if "to" in e else []
        more += [", ".join(f"{k} {'–' if v is None else v}" for k, v in e["points"].items())] if e.get("points") else []
        out.append(f"- {time.strftime('%Y-%m-%d %H:%M', time.localtime(e['at']))} {said[e['k']]}" + (f" ({'; '.join(more)})" if more else ""))
    return "\n".join(out)
