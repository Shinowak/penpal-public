"""Notices the teacher can look up, and the complete log (#191).

Notices: what the teacher must know – lost, refused, kept, changed, failed, finished by the AI. Kept for the present
session (from opening to closing PenPal) and the two before that had any, as text keys, shown in the window's language.
The log: every job, step and request to the AI, to follow things up; saved as a file only when the teacher asks for it.
Both lie in the library folder, encrypted with it, and stay on this computer. Writing them never stops the work.
Names: the log gets pseudonyms before it is written. Notices keep names for the window (private mode) and lose them when
the class or the pupil is deleted (forget)."""
import atexit
import json
import logging
import shutil
import threading
import time
from pathlib import Path

from . import library, privacy, vault

log = logging.getLogger("penpal")
START = time.time()  # this session
SESSIONS = 3
KEEP = 300  # notices of one session
LOG_BYTES = 40_000_000  # of one session; the oldest part goes first
# what the AI's answers showed while they were checked: these concern the teacher, the others (a loop stopped, a quote
# dropped) PenPal has settled itself – they are in the log
FOR_TEACHER = {"nt_by_curriculum", "nt_points_scaled", "nt_all_na", "nt_salvaged", "nt_think_short", "nt_kept_teacher",
               "nt_points_outside", "nt_no_maximum", "nt_changed_meanwhile", "nt_texts_changed_meanwhile", "nt_confirmed_meanwhile", "nt_incomplete", "nt_task_gone",
               "nt_errors_incomplete"}
WARN = {"nt_states_kept", "snap_done_no_photo", "snap_done_to_bin", "act_tasks_changed", "act_tasks_kept", "act_scheme_thin", "act_scheme_lines_added", "act_feedback_kept",
        "nt_own_words",
        "act_older_texts", "act_reread_kept", "act_inbox_kept", "act_reread_shorter", "act_grid_kept", "act_sorted_left", "act_import_fail", "act_covered_head", "fl_turbo_failed",
        "act_import_skipped",
        "act_line_kept", "act_no_maximum", "act_tasks_typed",
        "act_own_grades_check",
        "act_scale_check",
        "act_party_failed", "chk_typed_replaced", "ln_deduction_changed", "cons_reopened", "bell_lost", "sf_no_pdf", "c_curr_descr_missing",
        "sf_pdf_missing",
        "sf_photos_missing",
        "sf_class_pdf_failed",
        "sf_marks_left_out",
        "ph_added_issues", "ph_added_dups", "ph_add_failed", "wz_bg_error", "enc_failed", "act_curriculum_skipped",
        "act_guidance_empty", "bell_damaged", "bell_rules_damaged", "nt_accelerator_missing",
        "ph_whole_text_kept", "act_curriculum_edits_replaced",
        "enc_key_first", "enc_resumed_on", "enc_resumed_off", "enc_on_here", "enc_stays_on",
        "act_places_aside", "act_places_in_use", "ai_failed_why", "act_places_left", "act_places_resumed",
        "act_places_undone", "act_places_split", "act_places_partial"}
_lock = threading.RLock()
_buffer: list[dict] = []   # events not written to the log yet
_waiting: list[dict] = []  # notices not written yet (library being moved, key missing, disk full) – shown all the same
_who: dict[str, str] = {}  # job → the pupil it is working on
_jobs: dict[str, tuple] = {}  # job → (assignment, name): at its end the queue has already let go of it
_seen = 0.0
_hold = False  # the library is being moved: nothing is written into the old or the new folder


class Unreadable(Exception):
    """The notices are there but cannot be read now (key missing or another one) – never overwritten."""


def _dir() -> Path:
    d = library.root() / "hinweise"
    d.mkdir(exist_ok=True)
    return d


def _key_missing() -> bool:
    return vault.key_missing(library.root())


def _load() -> dict:
    f = library.root() / "hinweise" / "hinweise.json"
    if _hold or not f.exists():
        return {"seen": 0, "sessions": []}
    try:
        return json.loads(vault.read_text(f))
    except ValueError:  # damaged: set aside, the teacher is told
        f.rename(f.with_name(f"hinweise-defekt-{time.time_ns()}.json"))
        _waiting.insert(0, _item("bell_damaged", warn=True))
        return {"seen": 0, "sessions": []}
    except Exception as e:
        raise Unreadable(type(e).__name__) from e


def _save(data: dict) -> None:
    f = _dir() / "hinweise.json"
    tmp = f.with_suffix(".tmp")
    vault.write_text(tmp, json.dumps(data, ensure_ascii=False))
    tmp.replace(f)


def _item(key, p=None, aid=None, tab="", who="", job="", warn=None) -> dict:
    return {"at": time.time(), "key": key, "p": p or {}, "aid": aid, "tab": tab, "who": who, "job": job,
            "warn": key in WARN or key.startswith(("err_", "nt_")) if warn is None else warn}


def _merged(data: dict) -> dict:
    """The stored notices with the waiting ones in the present session."""
    now = next((s for s in data["sessions"] if s["start"] == START), None)
    if now is None:
        now = {"start": START, "items": []}
        data["sessions"] = (data["sessions"] + [now])[-SESSIONS:]
    now["items"] = now["items"] + _waiting
    for _ in range(len(now["items"]) - KEEP):  # what the AI noticed goes first, what was lost or refused stays longest
        now["items"].remove(next((i for i in now["items"] if i["key"].startswith("nt_")), now["items"][0]))
    return data


def _store() -> None:
    if _hold or _key_missing():
        return
    try:
        data = _load()
        if _waiting:
            _save(_merged(data))
            _waiting.clear()
    except Exception as e:  # a notice is never worth stopping the work; it waits
        log.warning("notice not saved: %s", type(e).__name__)


def add(key: str, p: dict | None = None, aid: str | None = None, tab: str = "", who: str = "", job: str = "",
        warn: bool | None = None) -> None:
    item = _item(key, p, aid, tab, who, job, warn)
    with _lock:
        _buffer.append({"at": item["at"], "type": "notice", **{k: v for k, v in item.items() if v and k != "at"}})
        _waiting.append(item)
        del _waiting[:-KEEP]
        _store()


def sessions() -> dict:
    """{'unread': n, 'unreadable': bool, 'sessions': [{'start', 'current', 'items'}]}, the present session first."""
    with _lock:
        unreadable = False
        try:
            data = _load()
        except Unreadable:
            data, unreadable = {"seen": 0, "sessions": []}, True
        data = _merged(data)
        last = max(data.get("seen") or 0, _seen)
    out = [{"start": s["start"], "current": s["start"] == START,
            "items": [i | {"new": i["at"] > last} for i in reversed(s["items"])]} for s in reversed(data["sessions"])]
    return {"unread": sum(i["new"] for s in out for i in s["items"]), "unreadable": unreadable, "sessions": out}


def seen() -> None:
    global _seen
    with _lock:
        _seen = time.time()
        if _hold or _key_missing():
            return
        try:
            _save(_load() | {"seen": _seen})
        except Exception as e:
            log.warning("notices not marked as seen: %s", type(e).__name__)


def forget(parts: list[str], aids: set[str]) -> None:
    """Pupils or their class are deleted: their names leave the notices of these assignments (and of none in particular)."""
    with _lock:
        _store()
        mine = lambda i: i["aid"] in aids or not i["aid"]  # noqa: E731
        clean = lambda i: privacy.mask_shown_all(i, parts) if mine(i) else i  # noqa: E731
        _waiting[:] = [clean(i) for i in _waiting]
        if _hold or _key_missing():
            return
        try:
            data = _load()
            for s in data["sessions"]:
                s["items"] = [clean(i) for i in s["items"]]
            _save(data)
        except Exception as e:
            log.warning("names not removed from the notices: %s", type(e).__name__)
            raise


# ------------------------------------------------------------------ what PenPal reports to the window passes here

ENDS = ("done", "cancelled", "error", "paused")


def watch(ev: dict, job: dict | None = None) -> bool:
    """Every event on its way to the window (with the real names): the log keeps it, and what the teacher must know
    becomes a notice. True = a new notice. job: the job of the calling thread – None for a thread outside the queue."""
    global _hold
    kind = ev.get("type")
    if kind not in ("task", "trace", "lost", "paused", "ai_model") or ev.get("ev") == "text" \
            or ev.get("step") == "token" or "tokens" in ev and kind == "task":
        return False
    jid = ev.get("id") if kind == "task" else (job or {}).get("id")
    end = kind == "task" and ev.get("state") in ENDS
    with _lock:
        if job:
            _jobs[jid] = (job["about"]["aid"] or job["about"]["cid"], job["name"])
        aid, fn = (_jobs.pop if end else _jobs.get)(jid, (None, ""))
        if fn == "apply_places":
            _hold = not end
        _buffer.append({"at": time.time(), **ev, "aid": aid})
        added = False
        if kind == "task":
            if ev.get("step") == "assess" and ev.get("name"):
                _who[jid] = ev["name"]
            if end:
                _who.pop(jid, None)
                for s in ev.get("summary") or []:
                    add(s["key"], s.get("p"), s.get("aid"), s.get("tab", ""))
                    added = True
                if ev["state"] == "error":
                    add(ev.get("key") or "err_unexpected", None, aid, job=fn or ev.get("kind", ""), warn=True)
                    added = True
                _store()
        elif ev.get("ev") == "note" and ev.get("key") in FOR_TEACHER:
            add(ev["key"], ev.get("p"), aid, "assess", who=_who.get(jid, ""))
            added = True
        if end or ev.get("ev") == "end" or len(_buffer) > 50:
            flush()
    return added


_classes: tuple = (None, [])


def _without_names(events: list[dict]) -> list[dict]:
    """Pseudonyms for the pupils of the class an event belongs to, ▇▇▇ for every other name (a pseudonym is only unique
    within its class). Each event says which class and assignment it belongs to."""
    global _classes
    if _classes[0] != library.version:
        _classes = (library.version, library.list_classes())
    cls_of = {a["id"]: (c, f"{c['name']} · {a['title']}") for c in _classes[1] for a in c["assignments"]}
    cls_of |= {c["id"]: (c, c["name"]) for c in _classes[1]}
    parts = privacy.name_parts(s["name"] for c in _classes[1] for s in c["students"])

    def hide(ev, cls):
        return privacy.in_texts(ev, lambda s: privacy.mask_shown(privacy.to_pseudonyms(s, cls) if cls else s, parts))
    out = []
    for ev in events:
        cls, where = cls_of.get(ev.get("aid")) or (None, "")
        out.append(hide(ev | {"where": where}, cls))
    return out


def _log_dirs() -> list[Path]:
    return sorted((library.root() / "hinweise").glob("protokoll-*"), key=lambda p: int(p.name.split("-")[1]))


def flush() -> None:
    """Write the events since the last time as one small file. '.log': not part of the daily saved states."""
    with _lock:
        if not _buffer or _hold or _key_missing():
            del _buffer[:-2000]
            return
        events = _buffer[:]
        _buffer.clear()
        try:
            d = _dir() / f"protokoll-{START:.0f}"
            if not d.exists():
                d.mkdir()
                for old in _log_dirs()[:-SESSIONS]:
                    shutil.rmtree(old, ignore_errors=True)
            text = json.dumps(_without_names(json.loads(json.dumps(events, default=str))), ensure_ascii=False)
            vault.write_text(d / f"{time.time_ns()}.log", text)
            files = sorted(d.glob("*.log"))
            size = sum(f.stat().st_size for f in files)
            while size > LOG_BYTES and len(files) > 1:
                size -= files[0].stat().st_size
                files.pop(0).unlink()
                (d / "gekuerzt").touch()
        except Exception as e:
            log.warning("log not saved: %s", type(e).__name__)


atexit.register(flush)


# ------------------------------------------------------------------ the complete log as a file

OPEN = {"part", "model", "name"}  # what a note of the AI may say without the tick; the rest can quote a pupil


def _line(ev: dict, texts: dict, full: bool) -> list[str]:
    word = lambda k: texts.get("lg_" + k) or k  # noqa: E731

    def say(key, p):
        s = texts.get(key) or key
        for k, v in (p or {}).items():
            quiet = not full and key.startswith("nt_") and isinstance(v, str) and k not in OPEN
            s = s.replace("{" + k + "}", "…" if quiet else str(v))
        return s
    at = time.strftime("%H:%M:%S", time.localtime(ev["at"]))
    kind = ev.get("type")
    where = f" ({ev['where']})" if ev.get("where") else ""
    if kind == "notice":
        return [f"{at}  ! {say(ev['key'], ev.get('p'))}" + (f" [{ev['who']}]" if ev.get("who") else "") + where]
    if kind == "trace":
        if ev["ev"] == "note":
            return [f"{at}    · {say(ev['key'], ev.get('p'))}"]
        if ev["ev"] == "start":
            out = [f"{at}    → {word('request')} {ev.get('model')}{where}"
                   + "".join(f" · {word(k)}: {ev[k]}" for k in ("images", "thinks") if ev.get(k))]
            return out + ([_block(word("instructions"), ev.get("system")), _block(word("task"), ev.get("prompt"))] if full else [])
        words = round((ev.get("tokens") or 0) * .75)
        out = [f"{at}    ← {word('answered' if ev.get('done') else 'stopped')} · {words} {word('words')} · {ev.get('secs') or 0} s"]
        return out + ([_block(word("thinking"), ev.get("think")), _block(word("answer"), ev.get("out"))] if full else [])
    skip = {"at", "type", "id", "kind", "label", "state", "summary", "pausable", "refresh", "lane", "aid", "where"}
    shown = {"step", "what", "part", "key", "reader", "model", "name"}
    rest = " · ".join(f"{k}: {v}" for k, v in ev.items() if k not in skip and v not in (None, "")
                      and (full or k in shown or isinstance(v, int | float)))
    return [f"{at}  {ev.get('kind') or kind} {word(ev['state']) if ev.get('state') else ''}{where}" + (f" · {rest}" if rest else "")]


def _block(title: str, text: str | None) -> str:
    return f"        [{title}]\n" + "\n".join("        " + x for x in (text or "–").splitlines())


def export(out: Path, texts: dict, full: bool, head: str) -> Path:
    """The kept sessions as one readable text file, with pseudonyms as stored; names of pupils added since are hidden
    too. full: with the requests to the AI and its answers – they contain pupils' texts."""
    flush()
    say = lambda k, dflt: texts.get("lg_" + k) or dflt  # noqa: E731
    lines = [head, ""]
    for d in _log_dirs():
        lines.append(time.strftime("===== %d.%m.%Y %H:%M =====", time.localtime(int(d.name.split("-")[1]))))
        if (d / "gekuerzt").exists():
            lines.append(say("cut", "(the oldest entries were removed)"))
        for f in sorted(d.glob("*.log")):
            try:
                for ev in json.loads(vault.read_text(f)):
                    lines += _line(ev, texts, full)
            except Exception as e:  # one unreadable part does not cost the others
                lines.append(f"{say('unreadable', '(a part could not be read)')} {type(e).__name__}")
        lines.append("")
    parts = privacy.name_parts(s["name"] for c in library.list_classes() for s in c["students"])
    target = library.unique_path(out / time.strftime("PenPal-Protokoll %Y-%m-%d %H-%M.txt"))
    target.write_text(privacy.mask_shown("\n".join(lines), parts), encoding="utf-8")
    return target
