"""What the teacher changed in an assessment – decided here only (#190). The window, the assistant in the chat, assessing
again and undo all ask this module; what the AI proposed is kept next to every value the teacher can change. (Learning
compares value by value on its own: it needs both versions of each, not whether something was changed.)"""
import hashlib
import json
import time

from . import library, session

# everything of a submission that assessing writes and undo brings back
UNDO_KEYS = ("assessment", "final_override", "override_unchecked", "confirmed", "errors", "removed_errors")
LISTS = ("positives", "negatives")
TEXTS = ("overall", "strengths", "development", "language")  # the feedback texts the teacher can write in


def _plain(v):
    """Compared without spaces around a text and without empty lines or entries."""
    if isinstance(v, str):
        return v.strip() or None
    if isinstance(v, list):
        return [x for x in map(_plain, v) if x] or None
    if isinstance(v, dict):
        return {k: x for k, y in v.items() if (x := _plain(y))} or None
    return v


def remember_ai(assessment: dict) -> None:
    """Right after the AI's answers, before anything of the teacher's is put back: keep its texts for comparison."""
    for r in (assessment.get("parts") or {}).values():
        r["ai_lists"] = {k: list(r.get(k) or []) for k in LISTS}
    for s in (assessment.get("language_scores") or {}).values():
        s["ai_comment"] = "" if s.get("by_teacher") else s.get("comment") or ""  # left open: what stands there is the teacher's (#296)
    fb = assessment.get("feedback")
    if fb:
        fb["ai"] = {**(fb.get("ai") or {}), **{k: json.loads(json.dumps(fb[k])) for k in TEXTS if k in fb}}


def of_task(r: dict) -> list[str]:
    """points, comment, ticks (✓ ½ ✗ –), lists (the text under ✓/✗; unknown for assessments from before #190)."""
    out = []
    if r.get("points") != r.get("ai_points"):
        out.append("points")
    if _plain(r.get("comment")) != _plain(r.get("ai_comment")):
        out.append("comment")
    if any(c.get("ai_status") and c.get("status") != c["ai_status"] for c in r.get("checks") or []):
        out.append("ticks")  # the lists follow the ticks
    elif "ai_lists" in r and any(_plain(r.get(k)) != _plain(r["ai_lists"].get(k)) for k in LISTS):
        out.append("lists")
    return out


def of(sub: dict) -> dict:
    """{'parts': {task: [what]}, 'language': [ids], 'deduction': True, 'feedback': [texts], 'errors': removed ones} –
    only what was changed, {} = nothing. The teacher's own grade is not listed: it always stays."""
    ass = sub.get("assessment") or {}
    if not ass:
        return {}
    fb = ass.get("feedback") or {}
    ai = fb.get("ai") or {}
    found = {
        "parts": {pid: what for pid, r in (ass.get("parts") or {}).items() if (what := of_task(r))},
        "language": [k for k, s in (ass.get("language_scores") or {}).items()
                     if ("ai_grade" in s and s.get("grade") != s["ai_grade"])
                     or ("ai_comment" in s and _plain(s.get("comment")) != _plain(s["ai_comment"]))],
        "deduction": ass.get("deduction_ai") is not None and ass.get("deduction") != ass["deduction_ai"],
        "feedback": [k for k in TEXTS if k in ai and _plain(fb.get(k)) != _plain(ai[k])],
        "errors": len(sub.get("removed_errors") or []),
    }
    return {k: v for k, v in found.items() if v}


def older(sub: dict) -> bool:
    """Assessed before #190: the AI's texts were not kept (except the overall text), so changes to strengths, next steps,
    language texts and ✓/✗ lists cannot be told."""
    fb = (sub.get("assessment") or {}).get("feedback") or {}
    return "strengths" in fb and "strengths" not in (fb.get("ai") or {})


def without_removed(errors: list[dict], removed: list[dict] | None) -> list[dict]:
    """Newly found language errors without those the teacher removed ('not an error'). Each removal takes one error: the
    same word may be marked twice, and the teacher left the other one in."""
    left = list(errors)
    rest = list(removed or [])
    for field in ("correction", "mark"):  # the same correction first; the AI may word it differently the next time
        for r in list(rest):
            hit = next((e for e in left if _plain(e.get("quote")) == _plain(r.get("quote"))
                        and _plain(e.get(field)) == _plain(r.get(field))), None)
            if hit is not None:
                left.remove(hit)
                rest.remove(r)
    return left


def touch(sub: dict, patch: dict) -> None:
    """The teacher changes something: where and when is noted, so a job asked for earlier leaves it alone (#202). Places:
    a task's id, 'language:<id>', 'feedback:<text>', 'deduction', 'errors', 'confirmed'."""
    places = [*(patch.get("parts") or {}), *(f"language:{k}" for k in patch.get("language_scores") or {}),
              *(f"feedback:{k}" for k in patch.get("feedback") or {}), *(k for k in ("deduction", "errors") if k in patch),
              *(["confirmed"] if patch.get("confirmed") else [])]
    now = time.time()
    sub["touched"] = {**(sub.get("touched") or {}), **dict.fromkeys(places, now)}


def touched_since(sub: dict, asked: float | None) -> set[str]:
    """The places the teacher changed after `asked` (a click that started a job); None = not known, nothing."""
    return {k for k, at in (sub.get("touched") or {}).items() if at > asked} if asked else set()


def stays(sub: dict, keep: bool, late: set[str]) -> dict:
    """What a new assessment leaves as it is, in the form of `of`: everything the teacher changed (keep), and always what
    they changed after asking for it – also if it is the AI's own value again."""
    ass = sub.get("assessment") or {}
    out = of(sub) if keep else {}
    late_of = lambda prefix, there: [k.split(":", 1)[1] for k in late if k.startswith(prefix) and k.split(":", 1)[1] in there]  # noqa: E731
    parts = {**(out.get("parts") or {}), **{k: ["late"] for k in late if k in (ass.get("parts") or {})}}
    language = {*(out.get("language") or []), *late_of("language:", ass.get("language_scores") or {})}
    feedback = {*(out.get("feedback") or []), *late_of("feedback:", ass.get("feedback") or {})}
    found = {"parts": parts, "language": sorted(language), "feedback": sorted(feedback),
             "deduction": bool(out.get("deduction") or "deduction" in late and "deduction" in ass),
             "errors": len(sub.get("removed_errors") or []) if keep or "errors" in late else 0}
    return {k: v for k, v in found.items() if v}


def carry_over(sub: dict, result: dict, whole: bool, mine: dict, late: set[str]) -> None:
    """Put what `stays` (mine) from `sub` into the new `result`: language grades, deduction, feedback texts. whole:
    everything was assessed again (else language and deduction were not touched). A kept text asks to be checked: it was
    written for the assessment before."""
    prev = sub.get("assessment") or {}
    if whole:
        for k in mine.get("language") or []:
            if k in (result.get("language_scores") or {}):
                old = prev["language_scores"][k]
                result["language_scores"][k].update({
                    f: old.get(f) for f in ("grade", "comment")  # only what was changed
                    if not (f == "grade" and old.get("scale"))  # given on a scale the class no longer has (#236)
                    and (f"language:{k}" in late or f"ai_{f}" in old and _plain(old.get(f)) != _plain(old[f"ai_{f}"]))})
        if mine.get("deduction") and "deduction" in result:
            result["deduction"] = prev["deduction"]
    if mine.get("feedback") and result.get("feedback"):
        result["feedback"].update({k: prev["feedback"].get(k) for k in mine["feedback"]}, check=True)


# ------------------------------------------------------------------ a task gets another label or is deleted (#237)
# The label of a task (its id) is the teacher's and may change or be given to another task; its key never does. The
# assessments are filed by label, so they follow at every save; whatever outlives a save (cards of the assistant, cases of
# 'check consistency', waiting jobs, undo steps) names tasks by key.

def labels(a: dict) -> dict[str, str]:
    """{label: key} of the assignment's tasks."""
    if not a["template"].get("blocks"):
        return {}
    return {p["id"]: p["key"] for p in library.parts(library.give_keys(a["template"], a.get("labels")))}


def _references(a: dict):
    """(entry, field with the label) of every case and card that names tasks."""
    yield from ((f, "part") for f in (a.get("consistency") or {}).get("flags") or [])
    for c in (c for m in session.messages(a) for c in m.get("changes") or []):
        yield from ((c, k) for k in ("task", "tasks") if c.get(k))


def settle(a: dict) -> None:
    """At every save: new tasks get their key, and what is known about a task follows its label. A deleted task's
    assessments are set aside and come back with it. None of this counts as a change of the teacher."""
    if not (a.get("template") or {}).get("blocks"):
        return
    was, now = a.get("labels"), labels(a)
    label = {key: pid for pid, key in now.items()}
    for ref, field in _references(a):
        many = isinstance(ref[field], list)
        if "keys" not in ref:
            ref["keys"] = [(was or now).get(x) for x in (ref[field] if many else [ref[field]])]
        shown = [label.get(k, x) for k, x in zip(ref["keys"], ref[field] if many else [ref[field]])]
        ref[field] = shown if many else shown[0]
    if was is not None and was != now:
        relabel(a, was, now)
    a["labels"] = now


def relabel(a: dict, was: dict[str, str], now: dict[str, str]) -> None:
    """Every assessment of the assignment – also confirmed ones, in the bin and kept for undo in the chat – filed under the
    labels `now` instead of `was`."""
    subs = a.get("submissions") or {}
    for sub in [*subs.values(), *(s for e in a.get("trash") or [] for s in (e.get("subs") or {}).values())]:
        before = state(sub)
        follow(sub, was, now, sub)
        if (sub.get("made") or {}).get("state") == before:  # untouched since it was assessed: undo stays possible
            sub["made"]["state"] = state(sub)
    for c in (c for m in session.messages(a) for c in m.get("changes") or []):
        if c.get("undo"):
            before = state(c["undo"])
            follow(c["undo"], was, now, c)
            made = (subs.get(c.get("sid")) or {}).get("made") or {}
            if made.get("from") == before:
                made["from"] = state(c["undo"])


def follow(sub: dict, was: dict[str, str], now: dict[str, str], home: dict) -> None:
    """One assessment from the labels `was` to `now`. What belongs to a deleted task goes to home['aside'] under its key;
    a task that is back gets its own from there."""
    label = {key: pid for pid, key in now.items()}
    ass = sub.get("assessment") or {}
    basis, touched = ass.get("basis") or {}, sub.get("touched") or {}
    parts, crit, marks = {}, {}, {k: v for k, v in touched.items() if k not in was}
    if "_g" in basis:
        crit["_g"] = basis["_g"]
    aside = home.get("aside") or {}
    back = {key: aside.pop(key) for key in list(aside) if key in label and key not in was.values()} if ass else {}
    for pid in dict.fromkeys([*(ass.get("parts") or {}), *was]):
        key = was.get(pid)
        if key is None and pid not in now:  # of a task deleted before tasks had keys: stays where it is
            key, to = "?" + pid, pid
        else:
            key = key or "?" + pid
            to = label.get(key)
        entry = {"part": (ass.get("parts") or {}).get(pid), "touched": touched.get(pid), "text": ass.get("text_hash"),
                 "basis": {x: basis[pid + x] for x in ("", "#max") if pid + x in basis}}
        if to is None:
            if entry["part"]:
                aside[key] = entry
        else:
            back[key] = entry
            label.setdefault(key, to)
    for key, e in back.items():
        pid = label[key]
        if e["part"]:
            parts[pid] = e["part"]
        crit |= {pid + x: v for x, v in e["basis"].items()}
        if e["basis"] and e["text"] != ass.get("text_hash"):  # the pupil's text was corrected while the task was away
            crit[pid] = None
        if e["touched"]:
            marks[pid] = e["touched"]
    if ass.get("parts") or parts:
        ass["parts"] = parts
    if basis:
        ass["basis"] = crit
    if touched or marks:
        sub["touched"] = marks
    if aside or "aside" in home:
        home["aside"] = aside


def with_labels(a: dict, names: dict[str, str]) -> dict:
    """The assignment as a running job knows it: under the labels the job started with. Never saved like this."""
    if a["labels"] != names:
        relabel(a, a["labels"], names)
    return a


def state(sub: dict) -> str:
    """Fingerprint of everything undo would bring back – to notice that something changed since."""
    return hashlib.sha1(json.dumps([sub.get(k) or None for k in UNDO_KEYS], sort_keys=True).encode()).hexdigest()


# ------------------------------------------------------------------ tasks typed while a job waits or runs (#244)

TASK_TEXTS = ("max", "task", "expectations")  # what a file or a draft fills in


def _key(part: dict) -> str:
    return part.get("key") or part["id"]  # the key stays when the task gets another label (#237)


def touch_tasks(a: dict, template: dict) -> None:
    """The teacher saves the assignment's settings: which tasks change is noted with the time, as in touch()."""
    parts = lambda t: {_key(p): p for p in library.parts(t)} if t.get("blocks") else {}  # noqa: E731
    old, now = parts(a["template"]), time.time()
    for key, p in parts(template).items():
        if new := {k: now for k in TASK_TEXTS if (p.get(k) or "") != (old.get(key, {}).get(k) or "")}:
            a.setdefault("tasks_touched", {}).setdefault(key, {}).update(new)


def tasks_typed_since(a: dict, asked: float) -> dict[str, set[str]]:
    """{task: what the teacher filled in or changed there after `asked`, the click that started a job}: it stays."""
    at = a.get("tasks_touched") or {}
    return {p["id"]: {k for k, t in at.get(_key(p), {}).items() if t > asked and p.get(k)} for p in library.parts(a["template"])}
