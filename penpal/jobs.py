"""What a job of the queue is about (#195): said next to the job itself, by the names of its parameters. The queue, the
bell, the log and the chat read `describe` – nobody guesses from the position of an argument."""
import inspect
import logging
from pathlib import Path

from . import library, privacy

log = logging.getLogger("penpal")
ROLES = {"assignment", "cls", "pupils", "pupil", "pages", "page", "files"}
ASSESSES = {None, "listed", "stale", "all"}


def about(assesses: str | None = None, **roles: str):
    """@about(assignment="assignment_id", pupils="student_ids"): which parameter of the job names what.
    assesses: whose assessment the job writes – 'listed' (its pupils), 'stale' (those whose criteria changed) or 'all'."""
    if assesses not in ASSESSES:  # a typo would silently let the chat collide with an assessment
        raise TypeError(f"assesses={assesses!r}: one of {sorted(filter(None, ASSESSES))}")

    def mark(fn):
        params = inspect.signature(fn).parameters
        for role, param in roles.items():
            if role not in ROLES or param not in params:
                raise TypeError(f"{fn.__name__}: {role}={param} is no parameter of this job")
        fn.about = {"roles": roles, "assesses": assesses}
        return fn
    return mark


def describe(fn, args) -> dict:
    """{aid, cid, pupils, assesses, count, context, who}. context: 'S3 HW DE · Klimadiagramm' or the class. who: {name,
    pseudonym} if the job is about one pupil – the window shows the one that fits the privacy mode. count: how many
    pupils, pages or files it was given (None = not said, e.g. the whole class or a folder)."""
    out = {"aid": None, "cid": None, "pupils": None, "assesses": None, "count": None, "context": "", "who": None}
    spec = getattr(fn, "about", None)
    if not spec:
        return out
    try:
        given = inspect.signature(fn).bind(None, *args).arguments  # None = report
    except TypeError as e:
        log.warning("job %s does not fit its arguments: %s", getattr(fn, "__name__", "?"), e)
        return out
    got = {role: given.get(param) for role, param in spec["roles"].items()}
    lists = [got[r] for r in ("pupils", "pages", "files") if isinstance(got.get(r), list)]
    out.update(aid=got.get("assignment"), cid=got.get("cls"), assesses=spec["assesses"],
               count=None if not lists or any(Path(f).is_dir() for f in got.get("files") or []) else len(lists[0]),
               pupils=got["pupils"] if isinstance(got.get("pupils"), list) else None)
    try:
        a = library.get_assignment(out["aid"]) if out["aid"] else None
        cls = library.get_class(a["class_id"] if a else out["cid"]) if a or out["cid"] else None
    except Exception:  # noqa: BLE001 – deleted meanwhile
        return out
    if cls:
        out.update(cid=cls["id"], context=f"{cls['name']} · {a['title']}" if a else cls["name"])
    if a:
        owner = {p["id"]: p.get("student_id") for p in a.get("pages", [])}
        pages = (got.get("pages") or []) + [got.get("page")]
        sids = {*(out["pupils"] or []), got.get("pupil"), *(owner.get(p) for p in pages)} - {None}
        one = next((s for s in cls["students"] if sids == {s["id"]}), None)
        if one:
            out["who"] = {"name": one["name"], "pseudonym": privacy.label(privacy.pseudonyms(cls).get(one["id"], 0))}
    return out
