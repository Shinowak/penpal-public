"""The second opinion (GLOSSARY, #161): another model ticks off the same expectations. It never changes a proposal – where it
judges differently, the teacher decides.

Kept beside the assessment (submission['opinion']), by the key of the task: {'made', 'at', 'model', 'tasks': {key: {'checks':
[{expectation, status, note, kept?}]} or {'none': 'photo' | 'open' | 'failed'}}}. 'made' names the assessment it belongs to: a new
one has no second opinion yet, and the old assessment brought back by undo has its own again."""
from __future__ import annotations

from . import assess, catalog, config, edits, library, ollama, plan


def model() -> str | None:
    """The model the teacher chose for it – None: switched off, or the same model that assesses."""
    eff = config.effective_models()
    name = eff["opinion"][0]
    return name if name and ollama._norm(name) != ollama._norm(eff["assess"][0] or "") else None


def refused(hw: dict) -> str | None:
    """Why the chosen model cannot work here (a text key), None if it can."""
    if not ollama.has_model(model()):
        return "so_missing"
    key = config.effective_models()["opinion"][1]
    return "so_no_fit" if any(m["key"] == key and m["fit"] == "no" for m in catalog.recommend(hw)) else None


def of(sub: dict) -> dict | None:
    """The second opinion on the assessment as it is now."""
    s, ass = sub.get("opinion"), sub.get("assessment")
    return s if s and ass and s.get("made") == ass.get("created") else None


def due(a: dict, ids: list[str]) -> list[str]:
    """Whose assessment is to be looked at: not confirmed, and without a second opinion or with a task that failed."""
    def missing(s: dict) -> bool:
        had = of(s)
        return not had or any(t.get("none") == "failed" for t in had["tasks"].values())
    return [sid for sid in ids if (s := a["submissions"].get(sid)) and s.get("transcript") and s.get("assessment")
            and not s.get("confirmed") and missing(s)]


def why_none(template: dict, block: dict, part: dict, r: dict, text: str) -> str | None:
    """Why this task gets no second opinion: 'photo' (it would have to see the page), 'open' (no list to tick off)."""
    if assess.photos_for(template, part, text):
        return "photo"
    return "open" if plan.how(part, bool(block.get("grid"))) == "open" or block.get("grid") or not r.get("checks") else None


def view(a: dict) -> dict:
    """For the window: {pupil: {'open': {task: [{i, status, note}]}, 'none': {task: why}}}. Open is what the teacher has not
    decided yet: a status they set themselves is their word."""
    label, out = {key: pid for pid, key in edits.labels(a).items()}, {}
    for sid, sub in a["submissions"].items():
        if not (s := of(sub)):
            continue
        out[sid] = {"open": {}, "none": {}}
        for key, t in s["tasks"].items():
            pid = label.get(key)
            mine = (((sub["assessment"].get("parts") or {}).get(pid) or {}).get("checks")) or []
            if pid and t.get("none"):
                out[sid]["none"][pid] = t["none"]
            differ = [{"i": i, "status": o["status"], "note": o["note"]} for i, (c, o) in enumerate(zip(mine, t.get("checks") or []))
                      if c["expectation"] == o["expectation"] and c["status"] == c.get("ai_status") != o["status"] and not o.get("kept")]
            if pid and differ:
                out[sid]["open"][pid] = differ
    return out


def keep_first(a: dict, sid: str, pid: str, index: int) -> None:
    """The teacher keeps the first judgement: the note goes away."""
    checks = (((of(library.submission(a, sid)) or {}).get("tasks") or {}).get(edits.labels(a).get(pid)) or {}).get("checks") or []
    if index < len(checks):  # else: assessed again meanwhile, the note is gone already
        checks[index]["kept"] = True
