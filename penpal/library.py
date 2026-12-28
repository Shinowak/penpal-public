"""Where classes, assignments and pupils' work are stored.

Plain folders + JSON next to each other, so teachers can see, back up and delete
their data themselves:

    Documents/PenPal/
        7b History (k3f9)/
            class.json
            curriculum/            uploaded curricula + extracted text
            Exam French Revolution (p2a7)/
                assignment.json
                pages/             the photos (copied, normalised)
                material/          uploaded marking schemes etc.
                results/           exported Word / Excel files
"""

import contextlib
import io
import json
import logging
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import config, vault

_lock = threading.RLock()
log = logging.getLogger("penpal")


_MISSING = object()


def merge3(base, mine, theirs):
    """Three-way merge: what the teacher changed (base → mine) is applied on top of the current state (theirs),
    so changes the background made meanwhile (e.g. expectations drafted by the AI) are not lost. Where both
    changed the same thing, the teacher wins. Lists of {"id": …} are merged item by item (tasks by their key)."""
    if mine == base:
        return theirs
    if theirs == base or theirs is _MISSING:
        return mine
    if all(isinstance(x, dict) for x in (base, mine, theirs)):
        out = {}
        for k in list(mine) + [k for k in theirs if k not in mine]:
            b, m, t = base.get(k, _MISSING), mine.get(k, _MISSING), theirs.get(k, _MISSING)
            v = merge3(b, m, t)
            if v is not _MISSING:
                out[k] = v
        return out
    if all(isinstance(x, list) and all(isinstance(i, dict) and "id" in i for i in x) for x in (base, mine, theirs)):
        key = lambda i: i.get("key", i["id"])  # noqa: E731
        b, t = {key(i): i for i in base}, {key(i): i for i in theirs}
        out = [merge3(b.get(key(i), _MISSING), i, t.get(key(i), _MISSING)) for i in mine]
        out += [i for i in theirs if key(i) not in b and all(i["id"] != m["id"] and key(i) != key(m) for m in mine)]  # added meanwhile
        return [i for i in out if i is not _MISSING]
    if all(isinstance(x, list) for x in (base, mine, theirs)) and len(base) == len(mine) == len(theirs):
        return [merge3(b, m, t) for b, m, t in zip(base, mine, theirs)]  # same shape (e.g. the blocks): by position
    return mine


def atomic(fn):
    """Read → change → save as one step: background work cannot write in between (and be overwritten)."""
    import functools

    @functools.wraps(fn)
    def run(*args, **kw):
        with _lock:
            return fn(*args, **kw)
    return run


def unique_path(path: Path) -> Path:
    """'Lena Schmidt – Feedback.docx' is taken → '… (2).docx': nothing is overwritten."""
    n, p = 2, path
    while p.exists():
        p = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return p


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def _slug(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().strip(".")
    return (s or "Unnamed")[:60]


def root() -> Path:
    s = config.load()
    p = Path(s.get("library") or (_documents() / "PenPal"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def plain_temp_dir() -> Path:
    """For the few moments another program needs a pupil's file as a plain file (LibreOffice, the system's text
    recognition): inside PenPal's folder, not the system's temp folder, and emptied at every start – nothing stays
    behind after a crash (#34)."""
    d = root() / ".plain-temp"
    d.mkdir(exist_ok=True)
    return d


def out_dir(kind: str, assignment_id: str | None = None, stamp: bool = False) -> Path:
    """Where handed-out files go. kind: 'results' (feedback sheets, Excel – per assignment and day), 'Texte', 'Druck'.
    With an output folder chosen in setup/settings: <folder>/<class>/<assignment>/<date> or <folder>/Texte …;
    otherwise inside the library as before (the assignment's 'results' folder)."""
    import time as _t
    chosen = config.load().get("output_dir")
    day = _t.strftime("%Y-%m-%d %H-%M-%S" if stamp else "%Y-%m-%d")  # stamp: each output its own folder (#32)
    if kind == "results":
        if chosen:
            a = get_assignment(assignment_id)
            cls = get_class(a["class_id"])
            p = Path(chosen) / _slug(cls["name"]) / _slug(a["title"]) / day
        else:
            p = assignment_dir(assignment_id) / "results" / day
    else:
        p = (Path(chosen) if chosen else root()) / kind
    p.mkdir(parents=True, exist_ok=True)
    return p


def _documents() -> Path:
    home = Path.home()
    for name in ("Documents", "Dokumente"):
        if (home / name).is_dir():
            return home / name
    return home


def _read(path: Path) -> dict:
    with _lock:
        return json.loads(vault.read_text(path))


version = 0  # goes up with every write – lets callers cache what they read from the library


def _write(path: Path, data) -> None:
    global version
    with _lock:
        version += 1
        tmp = path.with_suffix(".tmp")
        vault.write_text(tmp, json.dumps(data, indent=1, ensure_ascii=False))
        tmp.replace(path)
        _shorts.pop(path, None)


# ------------------------------------------------------------------ classes

def _class_dirs():
    for d in sorted(root().iterdir()):
        if (d / "class.json").exists():
            yield d


_broken: list[str] = []  # files the last overview could not read – the window names them (#31)


def broken_files() -> list[str]:
    return list(_broken)


def note_broken(name: str, err) -> None:
    log.warning("unreadable %s: %s", name, err)
    if name not in _broken:
        _broken.append(name)


def _try_read(path: Path) -> dict | None:
    """A damaged file is left as it is and named to the teacher – it never takes the whole overview down (#31)."""
    try:
        return _read(path)
    except Exception as e:  # noqa: BLE001 – cut off, not JSON, locked with another key …
        note_broken(f"{path.parent.name}/{path.name}", e)
        return None


# assignment.json → (the state of the file and the class list, what the overview shows of it): the start page asks
# often, and only what changed is read again (#250). Every way of writing in here takes its entry out – time and size
# alone miss two saves within one tick of the disk's clock.
_shorts: dict[Path, tuple[tuple, str]] = {}


def _short(path: Path, c: dict) -> dict | None:
    """What the overview shows of an assignment; None = unreadable (named to the teacher)."""
    with _lock:  # nothing is saved between looking at the file and reading it
        try:
            st = path.stat()
        except OSError as e:
            note_broken(f"{path.parent.name}/{path.name}", e)
            return None
        state = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, [s["id"] for s in c["students"]])
        if path not in _shorts or _shorts[path][0] != state:
            _shorts.pop(path, None)
            a = _try_read(path)
            if a is None:
                return None
            _shorts[path] = state, json.dumps(
                {k: a[k] for k in ("id", "title", "date", "opened_at") if k in a}
                | {"progress": _progress(a, c), "stages": stages(a, c), "log": (a.get("ai_log") or [])[-20:]})
        return json.loads(_shorts[path][1])  # a new copy each time: the window's side may change it


def list_classes() -> list[dict]:
    out = []
    _broken.clear()
    for d in _class_dirs():
        c = _try_read(d / "class.json")
        if c is None:
            continue
        files = [x / "assignment.json" for x in sorted(d.iterdir()) if (x / "assignment.json").exists()]
        c["assignments"] = [a for a in (_short(f, c) for f in files) if a is not None]
        c["assignments"].sort(key=lambda a: a.get("date") or "", reverse=True)
        out.append(c)
    out.sort(key=lambda c: c.get("created", 0))
    return out


def class_dir(class_id: str) -> Path:
    for d in _class_dirs():
        if d.name.endswith(f"({class_id})"):
            return d
    raise KeyError(class_id)


def get_class(class_id: str) -> dict:
    return _read(class_dir(class_id) / "class.json")


def save_class(c: dict) -> dict:
    _write(class_dir(c["id"]) / "class.json", c)
    return c


def create_class(name: str, subject: str, year: str, scale_id: str, students: list[str]) -> dict:
    cid = new_id()
    d = root() / f"{_slug(name)} ({cid})"
    d.mkdir(parents=True)
    (d / "curriculum").mkdir()
    c = {"id": cid, "name": name, "subject": subject, "year": year, "scale_id": scale_id,
         "students": [{"id": new_id(), "name": n.strip()} for n in students if n.strip()],
         "curricula": [], "created": time.time()}
    _write(d / "class.json", c)
    return c


def similar(a: str, b: str) -> float:
    import difflib
    return difflib.SequenceMatcher(None, a.casefold(), b.casefold()).ratio()


RENAME_SIMILAR = 0.8   # a typo fix ('Bauerr' → 'Bauer') – the pupil keeps the id and with it the work
SUGGEST_SIMILAR = 0.7  # a removed pupil's work is offered to a remaining pupil with a name this close


def student_work(class_id: str) -> dict[str, dict]:
    """Per pupil id: pages and assessed/checked work in all assignments of the class – what a removal would touch."""
    out: dict[str, dict] = {}

    def entry(sid, title):
        w = out.setdefault(sid, {"pages": 0, "assessed": 0, "assignments": []})
        if title not in w["assignments"]:
            w["assignments"].append(title)
        return w
    for d in _assignment_dirs(class_id):
        a = _read(d / "assignment.json")
        for p in a.get("pages", []):
            if p.get("student_id"):
                entry(p["student_id"], a["title"])["pages"] += 1
        for sid, sub in a.get("submissions", {}).items():
            if sub.get("assessment") or sub.get("confirmed") or sub.get("transcript_status") == "checked":
                entry(sid, a["title"])["assessed"] += 1
    return out


def match_students(old: list[dict], names: list[str], work: dict | None = None):
    """New list of names → pupils. Returns (pupils, removed, renamed).
    Same name → same pupil; with one name twice in the list, the entry that holds work is kept first (removing the
    duplicate must never take the work along). An unmatched name very close to a no longer listed one is a typo
    fix and keeps that pupil's id – whatever the position in the list (deleting a line shifts all positions)."""
    work = work or {}

    def weight(s):
        w = work.get(s["id"], {})
        return w.get("assessed", 0) * 100 + w.get("pages", 0)
    names = [n.strip() for n in names if n.strip()]
    free = list(old)
    out: list[dict | None] = [None] * len(names)
    for i, n in enumerate(names):
        cands = [s for s in free if s["name"] == n]
        if cands:
            s = max(cands, key=weight)  # ties: the first one, as before
            free.remove(s)
            out[i] = s
    renamed = []
    pairs = sorted(((similar(o["name"], names[i]), i, k) for i in range(len(names)) if out[i] is None
                    for k, o in enumerate(free)), key=lambda x: -x[0])
    taken = set()
    for r, i, k in pairs:
        if r < RENAME_SIMILAR:
            break
        if out[i] is None and k not in taken:
            taken.add(k)
            out[i] = dict(free[k], name=names[i])
            renamed.append({"id": free[k]["id"], "from": free[k]["name"], "to": names[i]})
    removed = [o for k, o in enumerate(free) if k not in taken]
    return [s or {"id": new_id(), "name": names[i]} for i, s in enumerate(out)], removed, renamed


def set_students(class_id: str, names: list[str], work: dict | None = None) -> dict:
    """Keeps ids of pupils whose names are unchanged or only corrected (their work stays linked)."""
    c = get_class(class_id)
    c["students"], _, _ = match_students(c["students"], names, work if work is not None else student_work(class_id))
    return save_class(c)


def class_assignments(class_id: str) -> list[dict]:
    return [_read(d / "assignment.json") for d in _assignment_dirs(class_id)]


def readable_assignments(class_id: str) -> dict[str, dict]:
    """{id: assignment}; a damaged one is left out and named to the teacher (#31)."""
    return {a["id"]: a for a in (_try_read(d / "assignment.json") for d in _assignment_dirs(class_id)) if a is not None}


def release_pupils(a: dict, valid: set[str], gone: set[str], transfer: dict[str, str]) -> bool:
    """After pupils left the class list: their pages go to the teacher-chosen pupil (transfer) or back to 'not
    assigned' – never stay attached to a pupil nobody can see. Their submission moves along or is dropped (the
    snapshot taken before keeps it). Returns whether anything changed."""
    changed = False
    for p in a.get("pages", []):
        sid = p.get("student_id")
        if sid and sid not in valid:
            to = transfer.get(sid)
            p.update(student_id=to, sorted_by="teacher" if to else None)
            changed = True
    subs = a.get("submissions", {})
    for sid in [s for s in subs if s in gone]:
        sub = subs.pop(sid)
        changed = True
        to = transfer.get(sid)
        if to and to not in subs:
            subs[to] = dict(sub, stale=True)
        elif to:
            subs[to]["stale"] = True
    return changed


def delete_class(class_id: str) -> int:
    """For good, also in the saved states (#260). Returns how many of those could not be changed."""
    global version
    folder = class_dir(class_id).name
    shutil.rmtree(class_dir(class_id))
    kept = _leave_snapshots(folder)
    _shorts.clear()  # nothing of the pupils stays, not even in memory
    version += 1  # a deletion is a change too: nobody goes on with a list that still names it
    return kept


# ------------------------------------------------------------------ assignments

def _assignment_dirs(class_id: str):
    d = class_dir(class_id)
    return [x for x in sorted(d.iterdir()) if (x / "assignment.json").exists()]


def assignment_dir(assignment_id: str) -> Path:
    for c in _class_dirs():
        for x in c.iterdir():
            if x.name.endswith(f"({assignment_id})") and (x / "assignment.json").exists():
                return x
    raise KeyError(assignment_id)


def get_assignment(assignment_id: str) -> dict:
    return _read(assignment_dir(assignment_id) / "assignment.json")


def save_assignment(a: dict) -> dict:
    from . import edits, session
    edits.settle(a)
    session.settle(a)
    _write(assignment_dir(a["id"]) / "assignment.json", a)
    return a


_moved: list[tuple[Path, Path]] = []  # files moved inside the open editing() blocks, guarded by _lock


@contextlib.contextmanager
def editing(assignment_id: str):
    """Read → change → save as one step: `with library.editing(aid) as a: a[...] = ...`.
    Every read-modify-write of an assignment goes through here (or through an atomic() window method), so the
    window and the background never overwrite each other's changes with an older copy. Keep slow work (AI calls,
    image processing) outside the block – it holds the lock. An exception inside the block saves nothing. Page files
    moved inside the block (_move_all) go back when it fails or the save does: the photos stay where the saved state
    says (#25)."""
    with _lock:
        a = get_assignment(assignment_id)
        before = len(_moved)
        try:
            yield a
            save_assignment(a)
        except BaseException:
            for src, dst in reversed(_moved[before:]):
                dst.replace(src)
            raise
        finally:
            del _moved[before:]


def create_assignment(class_id: str, title: str, date: str, template: dict) -> dict:
    aid = new_id()
    d = class_dir(class_id) / f"{_slug(title)} ({aid})"
    for sub in ("", "pages", "material", "results"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    a = {"id": aid, "class_id": class_id, "title": title, "date": date, "template": template,
         "materials": [], "curriculum_refs": [], "grade_suggestion": True,
         "pages": [], "submissions": {}, "created": time.time()}
    _write(d / "assignment.json", a)
    return a


def delete_assignment(assignment_id: str) -> None:
    global version
    shutil.rmtree(assignment_dir(assignment_id))
    _shorts.clear()
    version += 1


def settled(sub: dict) -> bool:
    """The teacher has checked this pupil's text or confirmed the assessment made from it."""
    return sub.get("transcript_status") == "checked" or bool(sub.get("confirmed"))


def text_hash(text: str) -> str:
    """A short fingerprint of a pupil's text – kept with the assessment made from it, to notice a later change."""
    import hashlib
    return hashlib.sha1(" ".join((text or "").split()).encode("utf-8")).hexdigest()[:16]


def submission(a: dict, student_id: str) -> dict:
    """Get (and create on first use) a pupil's submission inside an assignment."""
    from . import session
    return a["submissions"].setdefault(student_id, {
        "pages": [], "transcript": "", "transcript_status": "none", "errors": [],
        "assessment": None, "confirmed": False, "session": session.new(),
    })


def _progress(a: dict, cls: dict | None = None) -> dict:
    """Counts for the class as it is now – work left behind by pupils no longer in the list does not count
    (it would ask for 'confirm 2' although every pupil is done)."""
    try:
        ids = {s["id"] for s in (cls or get_class(a["class_id"]))["students"]}
    except (KeyError, OSError, ValueError):
        ids = None
    subs = [s for sid, s in a.get("submissions", {}).items() if ids is None or sid in ids]
    return {
        "photos": sum(1 for s in subs if s["pages"]),
        "texts": sum(1 for s in subs if s["transcript_status"] in ("auto", "checked")),
        "checked": sum(1 for s in subs if s["transcript_status"] == "checked"),
        "assessed": sum(1 for s in subs if s.get("assessment")),
        "confirmed": sum(1 for s in subs if s.get("confirmed")),
        "unsorted": sum(1 for p in a.get("pages", []) if not p.get("student_id")),
    }


def stage(sub: dict | None) -> int:
    """How far one pupil's work is: 0 nothing · 1 photos · 2 text read · 3 checked · 4 assessed · 5 confirmed."""
    sub = sub or {}
    return (5 if sub.get("confirmed") else 4 if sub.get("assessment") else 3 if sub.get("transcript_status") == "checked"
            else 2 if sub.get("transcript") else 1 if sub.get("pages") else 0)


def stages(a: dict, cls: dict) -> list[int]:
    return [stage(a.get("submissions", {}).get(s["id"])) for s in cls["students"]]


def progress(a: dict) -> dict:
    return _progress(a)


# ------------------------------------------------------------------ files

def next_order(a: dict) -> int:
    """The place of a new page: after every other one – also after deleted pages, which may come back (#233)."""
    return 1 + max((p.get("order", 0) for p in a["pages"] + [p for e in a.get("trash", []) for p in e["pages"]]), default=-1)


def add_page(a: dict, src: Path, jpeg_bytes: bytes) -> dict:
    pid = new_id()
    target = assignment_dir(a["id"]) / "pages" / f"{pid}.jpg"
    vault.write_bytes(target, jpeg_bytes)
    page = {"id": pid, "file": target.name, "original": src.name, "student_id": None,
            "order": next_order(a), "detected_name": None, "text": "", "status": "new"}
    a["pages"].append(page)
    return page


# ------------------------------------------------------------------ recycle bin for pupils' pages
# A deleted file (or page) is gone everywhere at once – from its pupil, the text, the check, an assessment built on
# it – but kept for TRASH_DAYS in the assignment's bin: one click puts everything back as it was.

TRASH_DAYS = 30


def _empty_submission(sub: dict) -> None:
    """A pupil without pages: nothing that was built on the pages stays (text, check, assessment, notes on it, session)."""
    from . import session
    sub.update(pages=[], transcript="", transcript_status="none", flag=None, assessment=None, errors=[],
               confirmed=False, free_text=False, pages_changed=False, session=session.new())
    for k in ("final_override", "override_unchecked", "stale", "aside"):
        sub.pop(k, None)


def _versions(folder: Path, file: str) -> list[Path]:
    """A page photo and every version of it – turned copies are named <id>_r90_<time>.jpg (#31): bin, restore and
    final deletion take them all, so no turned copy stays behind (also for data protection)."""
    base = Path(file).stem.split("_")[0]
    return [f for f in folder.glob(base + "*") if f.is_file() and (f.stem == base or f.stem.startswith(base + "_"))]


def _move_all(pairs: list[tuple[Path, Path]]) -> None:
    """Move files all or nothing (#31): if one move fails, those already moved go back and the error is raised –
    no page ends up listed in one place with its photo in the other. Only inside editing(), which moves them back if
    the save fails."""
    done = []
    try:
        for src, dst in pairs:
            src.replace(dst)
            done.append((src, dst))
    except OSError:
        for src, dst in reversed(done):
            dst.replace(src)
        raise
    _moved.extend(done)


def trash_pages(a: dict, page_ids: list[str]) -> dict:
    """Move pages (with their files) to the bin. Pupils left without pages are emptied – their work as it was is
    kept in the bin entry to come back with the pages."""
    import copy
    gone = [p for p in a["pages"] if p["id"] in page_ids]
    folder = assignment_dir(a["id"]) / "pages"
    bin_dir = folder / "trash"
    bin_dir.mkdir(exist_ok=True)
    _move_all([(f, bin_dir / f.name) for p in gone for f in _versions(folder, p["file"])])
    a["pages"] = [p for p in a["pages"] if p not in gone]
    left = {p.get("student_id") for p in a["pages"]}
    subs = {}
    for sid in {p.get("student_id") for p in gone if p.get("student_id")}:
        sub = submission(a, sid)
        subs[sid] = copy.deepcopy(sub)
        if sid not in left:
            _empty_submission(sub)
    entry = {"id": new_id(), "at": time.time(), "pages": gone, "subs": subs,
             "name": ", ".join(dict.fromkeys(p.get("original", "") for p in gone))}
    a.setdefault("trash", []).append(entry)
    return entry


def restore_pages(a: dict, entry_id: str) -> bool:
    """Back from the bin: files, pages (still with their pupil, if the pupil is still in the class) and – for a pupil
    who has had no new work since – the text, check and assessment as they were."""
    entry = next((e for e in a.get("trash", []) if e["id"] == entry_id), None)
    if not entry:
        return False
    folder = assignment_dir(a["id"]) / "pages"
    bin_dir = folder / "trash"
    _move_all([(f, folder / f.name) for p in entry["pages"] for f in _versions(bin_dir, p["file"])])
    pupils = {s["id"] for s in get_class(a["class_id"])["students"]}
    for p in entry["pages"]:
        if p.get("student_id") not in pupils:
            p.update(student_id=None, sorted_by=None)
        a["pages"].append(p)
    for sid, old in entry["subs"].items():
        cur = submission(a, sid)
        # the whole work on it comes back – text, check, language marks, assessment, notes – unless the teacher has
        # worked on this pupil since (new assessment): then only the pages return and the work is marked to redo
        untouched = not cur.get("assessment") or cur.get("assessment") == old.get("assessment")
        if sid in pupils and untouched:
            keep_new = [pid for pid in cur.get("pages", []) if pid not in old.get("pages", [])]
            a["submissions"][sid] = old | ({"pages": old.get("pages", []) + keep_new} if keep_new else {})
    a["trash"] = [e for e in a["trash"] if e is not entry]
    return True


def heal_empty(a: dict) -> bool:
    """Pupils whose pages are all gone (also from older versions, which left 'checked' behind): free again – no text,
    no check. A confirmed assessment is never dropped silently: it stays, marked as no longer fitting its pages."""
    changed = False
    has = {p.get("student_id") for p in a.get("pages", []) if p.get("student_id")}
    for sid, sub in a.get("submissions", {}).items():
        if sid in has or sub.get("free_text"):
            continue
        if sub.get("confirmed") and sub.get("assessment"):
            if not sub.get("pages_changed"):
                sub["pages_changed"] = True
                changed = True
            continue
        if sub.get("transcript") or sub.get("transcript_status", "none") != "none" or sub.get("assessment") or sub.get("pages"):
            _empty_submission(sub)
            changed = True
    return changed


def purge_trash(a: dict, days: float = TRASH_DAYS) -> bool:
    """Entries older than `days`: deleted for good (files included). True if anything went."""
    old = [e for e in a.get("trash", []) if time.time() - e["at"] > days * 86400]
    if not old:
        return False
    bin_dir = assignment_dir(a["id"]) / "pages" / "trash"
    for e in old:
        for p in e["pages"]:
            for f in _versions(bin_dir, p["file"]):
                f.unlink(missing_ok=True)
    a["trash"] = [e for e in a["trash"] if e not in old]
    return True


def material_text(a: dict, which: str = "all", with_scheme: bool = False, cap: int | None = None) -> str:
    """Text of the task material (and optionally of the marking-scheme files) as read by PenPal."""
    out = []
    folders = [("content", a.get("content_docs", []))] + ([("material", a.get("materials", []))] if with_scheme else [])
    for folder, docs in folders:
        d = assignment_dir(a["id"]) / folder
        for doc in docs:
            if which != "all" and which.lower() not in (doc.get("name") or "").lower():
                continue
            f = d / (doc["file"] + ".txt")
            if f.exists():
                out.append(f"[{doc.get('name', doc['file'])}]\n" + vault.read_text(f)[:cap])
    return "\n\n".join(out)


def log_ai(assignment_id: str, key: str, tab: str, **params) -> None:
    """What the AI finished for this assignment – shown in the page (tab dot, 'new' list). key = text key of the page."""
    with editing(assignment_id) as a:
        a["ai_log"] = (a.get("ai_log") or [])[-99:] + [{"at": time.time(), "key": key, "tab": tab, "p": params}]


def parts(template: dict) -> list[dict]:
    """All task parts of an assignment template."""
    return [p for b in template["blocks"] if b["kind"] == "parts" for p in b["parts"]]


def give_keys(template: dict, known: dict[str, str] | None = None) -> dict:
    """Every task gets a key that stays when the teacher changes its label (its id) and is never used again (#237).
    known: {label: key} as last saved, None for an assignment from before there were keys: there the label is the key.
    A single task without a key is new, also under the label of a deleted one; a template without any is an older copy."""
    tasks = parts(template) if template.get("blocks") else []
    copy = {} if any(p.get("key") for p in tasks) else {p["id"]: p["id"] for p in tasks} if known is None else known
    used, taken = set(), set()
    for p in tasks:
        if p.get("key") in used | {None}:
            key = copy.get(p["id"])
            p["key"] = key if key and key not in used else new_id()
        used.add(p["key"])
        pid, n = p["id"], 2
        while p["id"] in taken:  # added in the background while the teacher chose the same label
            p["id"], n = f"{pid}-{n}", n + 1
        taken.add(p["id"])
    return template


def page_path(a: dict, page_id: str) -> Path:
    p = next(p for p in a["pages"] if p["id"] == page_id)
    return assignment_dir(a["id"]) / "pages" / p["file"]


def store_document(folder: Path, src: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{new_id()}_{_slug(src.name)}"
    vault.copy_in(src, target)
    return target


# ------------------------------------------------------------------ reuse an assignment

def copy_assignment(assignment_id: str, target_class_id: str, title: str, date: str) -> dict:
    """Same task, expectations and materials in another class (or next year). No pupils' work is copied."""
    import copy as _copy
    src = get_assignment(assignment_id)
    target = get_class(target_class_id)
    new = create_assignment(target_class_id, title or src["title"], date, _copy.deepcopy(src["template"]))
    sdir, ddir = assignment_dir(assignment_id) / "material", assignment_dir(new["id"]) / "material"
    for m in src.get("materials", []):
        for suffix in ("", ".txt"):
            f = sdir / (m["file"] + suffix)
            if f.exists():
                shutil.copy2(f, ddir / f.name)
    new["materials"] = _copy.deepcopy(src.get("materials", []))
    # the task material (sources, climate data …) comes along too – quote checks and assessing need it
    cdir = assignment_dir(new["id"]) / "content"
    for m in src.get("content_docs", []):
        for suffix in ("", ".txt"):
            f = assignment_dir(assignment_id) / "content" / (m["file"] + suffix)
            if f.exists():
                cdir.mkdir(exist_ok=True)
                shutil.copy2(f, cdir / f.name)
    new["content_docs"] = _copy.deepcopy(src.get("content_docs", []))
    # curriculum references only stay if the target class uses the same curriculum
    titles = {c["title"] for c in target.get("curricula", [])}
    new["curriculum_refs"] = [r for r in src.get("curriculum_refs", []) if r.get("doc") in titles]
    new["grade_suggestion"] = src.get("grade_suggestion", True)
    new["copied_from"] = {"title": src["title"], "class": get_class(src["class_id"])["name"]}
    return save_assignment(new)


# ------------------------------------------------------------------ backup / restore / delete

# ------------------------------------------------------------------ automatic saved states (safety net)

SNAP_DIR = ".PenPal-Sicherungen"
KEEP_DAILY, KEEP_OTHER = 14, 10
_snap_lock = threading.Lock()


def _snap_root() -> Path:
    d = root() / SNAP_DIR
    d.mkdir(exist_ok=True)
    return d


def _for_snapshot(f: Path) -> bytes:
    """Encrypted once, as the whole saved state – so it still opens after the encryption was switched off and the
    key is gone (#240)."""
    try:
        return vault.read_bytes(f) if vault.enabled() else f.read_bytes()
    except Exception:  # noqa: BLE001 – a damaged file goes in as it is
        return f.read_bytes()


def snapshot(reason: str = "daily") -> str | None:
    """Zip of all texts, assessments, settings and histories of the library (no pictures – PenPal never changes a
    picture in place). Kept: the last 14 daily states and the last 10 before big AI jobs."""
    import zipfile
    with _snap_lock:
        base = root()
        name = f"{time.strftime('%Y-%m-%d %H-%M-%S')} {reason}.zip"
        target = _snap_root() / name
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in base.rglob("*"):
                if f.is_file() and SNAP_DIR not in f.parts and f.relative_to(base).parts[0] != "Protokoll" and f.suffix in (".json", ".txt") and not f.name.endswith(".tmp"):
                    z.writestr(str(f.relative_to(base)), _for_snapshot(f))
        vault.write_bytes(target, buf.getvalue())
        for kind, keep in (("daily", KEEP_DAILY), ("other", KEEP_OTHER)):
            olds = sorted(p for p in _snap_root().glob("*.zip") if (p.stem.endswith(" daily")) == (kind == "daily"))
            for p in olds[:-keep]:
                p.unlink(missing_ok=True)
        return name


def _leave_snapshots(folder: str) -> int:
    """Take one class out of every saved state; the other classes in it stay as they are."""
    import zipfile
    kept = 0
    with _snap_lock:
        for p in _snap_root().glob("*.zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(vault.read_bytes(p))) as z:
                    names = z.namelist()
                    stay = [n for n in names if not n.startswith(folder + "/")]
                    if len(stay) == len(names):
                        continue
                    buf = io.BytesIO()
                    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as new:
                        for n in stay:
                            new.writestr(z.getinfo(n), z.read(n))
                vault.write_bytes(p, buf.getvalue())
            except Exception as e:  # noqa: BLE001 – a damaged one: the teacher is told
                log.warning("saved state not changed: %s", type(e).__name__)
                kept += 1
    return kept


def snapshot_daily() -> str | None:
    """Once a day (at the first start of the day)."""
    today = time.strftime("%Y-%m-%d")
    if any(p.name.startswith(today) and p.stem.endswith(" daily") for p in _snap_root().glob("*.zip")):
        return None
    return snapshot("daily")


def snapshots(class_id: str | None = None) -> list[dict]:
    """Saved states, newest first – with a class: only those that contain it."""
    import zipfile
    out = []
    folder = class_dir(class_id).name if class_id else None
    for p in sorted(_snap_root().glob("*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(io.BytesIO(vault.read_bytes(p))) as z:
                if folder and not any(n.startswith(folder + "/") for n in z.namelist()):
                    continue
        except Exception:
            continue
        date, clock, reason = (p.stem.split(" ", 2) + ["", ""])[:3]
        out.append({"name": p.name, "date": date, "time": clock.replace("-", ":")[:5], "reason": reason, "kb": p.stat().st_size // 1024})
    return out


def restore_snapshot(name: str, class_id: str) -> dict:
    """Put one class back to a saved state. The present state is saved first, so this can be undone too. Photos follow
    into or out of the bin (#245). Returns what the teacher is told: how many pages came back without their photo
    (deleted for good since) and how many listed until now went into the bin."""
    global version
    import zipfile
    folder, told, moves = class_dir(class_id).name, {"no_photo": 0, "to_bin": 0}, []
    # read first: saving the present state may push this one out
    with zipfile.ZipFile(io.BytesIO(vault.read_bytes(_snap_root() / Path(name).name))) as z:
        files = {root() / n: vault.decrypt(z.read(n)) for n in z.namelist() if n.startswith(folder + "/")}
    if not files:
        raise ValueError("class not in this saved state")
    snapshot("before-restore")
    with _lock:  # no background save can slip in between
        for f in [f for f in files if f.name == "assignment.json"]:
            try:
                saved = json.loads(files[f])
            except ValueError:  # was damaged then: put back as it was, the overview names it
                continue
            pairs, counts = _fit_photos(f.parent, saved)
            files[f] = json.dumps(saved, indent=1, ensure_ascii=False).encode("utf-8")
            moves += pairs
            told = {k: told[k] + counts[k] for k in told}
        _replace_all(files, moves)
        version += 1  # lists kept in memory are read again
        _shorts.clear()
    return told


def _replace_all(files: dict[Path, bytes], moves: list[tuple[Path, Path]]) -> None:
    """Write the files and move the photos, all or nothing: the new files and copies of the old ones are written next to
    them first; if a move or a replacement fails, what was done before it is taken back."""
    def beside(f, what):
        return f.with_name(f"{f.name}.{what}.tmp")
    done, before = [], len(_moved)
    try:
        for f, data in files.items():
            f.parent.mkdir(parents=True, exist_ok=True)
            vault.write_bytes(beside(f, "new"), data)
            if f.exists():
                shutil.copy2(f, beside(f, "old"))
        _move_all(moves)
        for f in files:
            beside(f, "new").replace(f)
            done.append(f)
    except BaseException:
        for f in done:
            if beside(f, "old").exists():
                beside(f, "old").replace(f)
            else:
                f.unlink()
        for src, dst in reversed(_moved[before:]):
            dst.replace(src)
        raise
    finally:
        del _moved[before:]
        for f in files:
            for what in ("new", "old"):
                with contextlib.suppress(OSError):
                    beside(f, what).unlink(missing_ok=True)


def _fit_photos(folder: Path, saved: dict) -> tuple[list[tuple[Path, Path]], dict]:
    """An assignment's photos for a saved state of it: which ones move into or out of the bin, and the counts for the
    teacher. Pages the saved state does not know – added since, or added and deleted – are in the bin of `saved` then."""
    pages, bin_dir = folder / "pages", folder / "pages" / "trash"
    bin_dir.mkdir(parents=True, exist_ok=True)  # the whole assignment may have been deleted since
    f = folder / "assignment.json"
    now = (_try_read(f) if f.exists() else None) or {}
    trash = saved.get("trash", [])
    known = {p["id"] for p in saved["pages"] + [p for e in trash for p in e["pages"]]}
    listed = now.get("pages", [])
    if f.exists() and not now:  # damaged: nobody lists the photos added since – they go into the bin, not out of sight (#261)
        found = sorted((x for x in pages.iterdir() if x.is_file() and "_enh" not in x.stem), key=lambda x: x.stat().st_mtime)
        newest = {x.stem.split("_")[0]: x.name for x in found}  # of a turned photo the last version
        listed = [{"id": pid, "file": name, "original": name, "student_id": None, "order": i, "detected_name": None,
                   "text": "", "status": "new"} for i, (pid, name) in enumerate(newest.items()) if pid not in known]
    added = {"id": new_id(), "at": time.time(), "pages": listed,
             "name": ", ".join(dict.fromkeys(p.get("original", "") for p in listed if p["id"] not in known))}
    deleted_at = {p["id"]: e["at"] for e in now.get("trash", []) for p in e["pages"]}
    deleted_at |= {p["id"]: added["at"] for p in listed}  # into the bin now: the full time there, not the rest of an old one
    for e in trash:
        e["at"] = max([e["at"]] + [deleted_at[p["id"]] for p in e["pages"] if p["id"] in deleted_at])
    for e in now.get("trash", []) + [added]:
        if rest := [p for p in e["pages"] if p["id"] not in known]:
            # only the pages: the pupil's text and assessment are those of the saved state
            trash.append(e | {"pages": rest, "subs": {}})
    if trash:
        saved["trash"] = trash
    in_bin = [p for e in trash for p in e["pages"]]
    moves, no_photo = [], 0
    for wanted, here, there in ((saved["pages"], pages, bin_dir), (in_bin, bin_dir, pages)):
        for p in wanted:
            away = _versions(there, p["file"])
            moves += [(x, here / x.name) for x in away]
            if not away and not _versions(here, p["file"]) and not p.get("deleted"):
                p["deleted"] = True
                no_photo += wanted is saved["pages"]
    return moves, {"no_photo": no_photo, "to_bin": len({p["id"] for p in listed} & {p["id"] for p in in_bin})}


def backup_class(class_id: str, dest_dir: str, password: str = "") -> str:
    """One file with everything of a class – for a USB stick or the school server. With a password it is
    encrypted and can be opened on any computer with PenPal (and only with the password)."""
    import zipfile
    d = class_dir(class_id)
    c = get_class(class_id)
    stamp = time.strftime("%Y-%m-%d")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in d.rglob("*"):
            if f.is_file() and not f.name.endswith(".tmp"):
                z.writestr(str(Path(d.name) / f.relative_to(d)), vault.read_bytes(f))
    data = vault.lock_with_password(buf.getvalue(), password) if password else buf.getvalue()
    target = unique_path(Path(dest_dir) / f"PenPal-Sicherung {_slug(c['name'])} {stamp}{'.penpal' if password else '.zip'}")
    target.write_bytes(data)
    return str(target)


def restore_class(zip_path: str, password: str = "") -> dict:
    global version
    import zipfile
    raw = vault.unlock_with_password(Path(zip_path).read_bytes(), password)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        top = names[0].split("/")[0]
        if not any(n.endswith("class.json") for n in names):
            raise ValueError("not a PenPal backup")
        dest = root() / top
        if dest.exists():  # already there → restore next to it under a new id
            cid = new_id()
            dest = root() / (top.rsplit("(", 1)[0].strip() + f" – restored ({cid})")
        dest.mkdir(parents=True)
        for n in names:
            rel = Path(*Path(n).parts[1:])
            if not rel.parts or ".." in rel.parts:
                continue
            out = dest / rel
            if n.endswith("/"):
                out.mkdir(parents=True, exist_ok=True)
            else:
                out.parent.mkdir(parents=True, exist_ok=True)
                vault.write_bytes(out, z.read(n))
    version += 1
    c = _read(dest / "class.json")
    if not dest.name.endswith(f"({c['id']})"):  # a copy next to the original: new ids everywhere, or both
        c["id"] = dest.name.rsplit("(", 1)[1].rstrip(")")  # copies would find each other's assignments
        for a in [d for d in dest.iterdir() if (d / "assignment.json").exists()]:
            aj = _read(a / "assignment.json")
            aj["class_id"], aj["id"] = c["id"], new_id()
            _write(a / "assignment.json", aj)
            a.rename(a.with_name(a.name.rsplit("(", 1)[0].strip() + f" ({aj['id']})"))
        _write(dest / "class.json", c)
    return c


def delete_photos(class_id: str) -> int:
    """Data economy: remove all photos of a class but keep texts, grades and exports – under the lock, so no page
    is saved in between with its photo already gone (#31)."""
    with _lock:
        return _delete_photos(class_id)


def _delete_photos(class_id: str) -> int:
    n = 0
    for a in _assignment_dirs(class_id):
        for f in (a / "pages").rglob("*.jpg"):  # the bin (pages/trash) too
            f.unlink()
            n += 1
        aj = _try_read(a / "assignment.json")
        if aj is None:  # damaged: its photos go all the same, the overview names it
            continue
        for p in aj.get("pages", []) + [p for e in aj.get("trash", []) for p in e["pages"]]:
            p["deleted"] = True
        _write(a / "assignment.json", aj)
    return n


def due_for_deletion() -> list[dict]:
    today = time.strftime("%Y-%m-%d")
    return [{"id": c["id"], "name": c["name"], "date": c["delete_after"]}
            for c in (_try_read(d / "class.json") for d in _class_dirs()) if c and c.get("delete_after") and c["delete_after"] <= today]


# ------------------------------------------------------------------ comment bank (Textbausteine)

def _bank_file() -> Path:
    return root() / "textbausteine.json"


def comments() -> list[dict]:
    f = _bank_file()
    return _read(f) if f.exists() else []


def add_comment(text: str, subject: str = "") -> list[dict]:
    bank = comments()
    if text.strip() and not any(b["text"] == text.strip() for b in bank):
        bank.append({"id": new_id(), "text": text.strip(), "subject": subject, "uses": 0})
    _write(_bank_file(), bank)
    return bank


def use_comment(cid: str) -> None:
    bank = comments()
    for b in bank:
        if b["id"] == cid:
            b["uses"] = b.get("uses", 0) + 1
    _write(_bank_file(), bank)


def delete_comment(cid: str) -> list[dict]:
    bank = [b for b in comments() if b["id"] != cid]
    _write(_bank_file(), bank)
    return bank
