"""The order of one pupil's pages – so their work reads in the right order, whatever order the photos came in.

1. Without AI: page numbers written on the sheet ("Seite 2", "2/3", "S. 2"), else the task numbers on the page
   ("Aufgabe 1" before "Aufgabe 3"); pages without any hint stay right after the page they followed in the upload.
   (Not used: "the page with the name first" – checked on a real class set, the name is also found on later pages.)
2. Only if that leaves it open: the AI model gets the start and the end of every page and gives the order
   (a sentence that goes on, a task that continues).
The result is stored as `pos` on the pages: the upload positions of this pupil's pages, handed out in the new
order – so sorting all pages by (pos, order) keeps every pupil's block in place. The teacher's order (pos_by
'teacher') is never changed."""
from __future__ import annotations

import re

_PAGE = [re.compile(p, re.I) for p in (
    r"\b(?:seite|page|blatt|sheet|s\.)\s*(\d{1,2})\b(?:\s*(?:/|von|of)\s*\d{1,2})?",
    r"^\s*[-–(]?\s*(\d{1,2})\s*(?:/|von|of)\s*(\d{1,2})\s*[-–)]?\s*$",  # alone on its line: "= 3/4" is a fraction
    r"^\s*[-–(]?\s*(\d{1,2})\s*[-–)]?\s*$",            # a lone number at the top or bottom of the page
)]
AI_ORDER = False  # see apply(): measured, does more harm than good
_TASK = re.compile(r"\b(?:aufgabe|aufg\.?|task|exercise|question|nr\.?|a)\s*(\d{1,2})\b", re.I)


def _edge_lines(text: str) -> list[str]:
    """Where a page number is written: the first or last three lines."""
    lines = [l for l in (text or "").splitlines() if l.strip()]
    return lines[:3] + lines[-3:]


def _total(pages: list[dict]) -> int | None:
    """The m of page numbers like "2/3": at least two pages carry it with different numbers – else "3/4" alone on a
    line is a fraction (#233)."""
    found: dict[int, dict[str, int]] = {}
    for p in pages:
        for m in filter(None, map(_PAGE[1].search, _edge_lines(p.get("text", "")))):
            if 1 <= int(m[1]) <= int(m[2]):
                found.setdefault(int(m[2]), {}).setdefault(p["id"], int(m[1]))
    totals = [m for m, by in found.items() if len(by) > 1 and len(set(by.values())) == len(by)]
    return totals[0] if len(totals) == 1 else None


def page_number(text: str, total: int | None = None) -> int | None:
    """A page number written on the sheet; "2/3" only if the pupil's pages count to that total (_total)."""
    for l in _edge_lines(text):
        for k, rx in enumerate(_PAGE):
            m = rx.search(l)
            if m and (k != 1 or (int(m.group(2)) == total and int(m.group(1)) <= total)):
                n = int(m.group(1))
                if 1 <= n <= 30:
                    return n
    return None


def first_task(text: str) -> int | None:
    nums = [int(n) for n in _TASK.findall(text or "") if 0 < int(n) <= 30]
    return min(nums) if nums else None


def order(pages: list[dict]) -> tuple[list[dict], str]:
    """One pupil's pages in reading order, and how that was decided: page_no · tasks · upload · open."""
    pages = sorted(pages, key=lambda p: p["order"])
    if len(pages) < 2:
        return pages, "upload"
    total = _total(pages)
    nums = [page_number(p.get("text", ""), total) for p in pages]
    if all(n is not None for n in nums) and len(set(nums)) == len(nums):
        return [p for _, p in sorted(zip(nums, pages), key=lambda x: x[0])], "page_no"
    # task numbers: a page without one belongs right after the page before it (it continues that task)
    keys, last = [], None
    for i, p in enumerate(pages):
        t = first_task(p.get("text", ""))
        if t is not None:
            last = t
        keys.append((t if t is not None else (last if last is not None else 0), i))
    out = [p for _, p in sorted(zip(keys, pages), key=lambda x: x[0])]
    with_task = sum(1 for p in pages if first_task(p.get("text", "")) is not None)
    if out != pages:
        return out, "tasks"
    return out, "upload" if with_task >= len(pages) - 1 else "open"  # too few hints: the AI may decide


ORDER_SCHEMA = {"type": "object", "properties": {"order": {"type": "array", "items": {"type": "integer"}}},
                "required": ["order"]}


def ai_order(model: str, pages: list[dict], cancel=None) -> list[dict] | None:
    """The AI model puts the pages in order from their beginnings and ends. None if its answer is not a full order."""
    from . import ollama
    parts = []
    for i, p in enumerate(pages, 1):
        lines = [l for l in (p.get("text") or "").splitlines() if l.strip()]
        parts.append(f"PAGE {i}\nBEGINNING: {' / '.join(lines[:4])[:400]}\nEND: {' / '.join(lines[-3:])[:300]}")
    prompt = ("These are the pages of ONE pupil's handwritten test, numbered in the order they were photographed – "
              "that order is usually right. Change it ONLY if the content clearly shows another order (a sentence that "
              "breaks off at the end of one page and goes on at the beginning of another, a task that continues). "
              "Answer with the page numbers in reading order.\n\n" + "\n\n".join(parts))
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], ORDER_SCHEMA, options={"temperature": 0},
                           cancel=cancel)
    idx = [int(i) for i in res.get("order", []) if str(i).isdigit()]
    if sorted(idx) != list(range(1, len(pages) + 1)):
        return None
    return [pages[i - 1] for i in idx]


def apply(all_pages: list[dict], model: str | None = None, cancel=None) -> int:
    """Put every pupil's pages in order (stored as pos). Returns how many pupils' order changed."""
    by: dict[str, list[dict]] = {}
    for p in all_pages:
        if p.get("student_id"):
            by.setdefault(p["student_id"], []).append(p)
    changed = 0
    for pages in by.values():
        if any(p.get("pos_by") == "teacher" for p in pages):
            continue
        new, how = order(pages)
        # The AI step is switched off: measured on 21 real pupils (12 Nov 2026) it restored 0 of 21 shuffled orders
        # from the pages' beginnings and ends and made 2 of 21 correct orders worse. Upload order stays instead.
        if AI_ORDER and how == "open" and model and not (cancel and cancel()):
            try:
                ai = ai_order(model, new, cancel=cancel)
            except Exception:  # noqa: BLE001 – keep the upload order
                ai = None
            if ai:
                new, how = ai, "ai"
        before = [p["id"] for p in sorted(pages, key=key)]
        slots = sorted(p["order"] for p in pages)
        for slot, p in zip(slots, new):
            p["pos"], p["pos_by"] = slot, how
        changed += [p["id"] for p in new] != before
    return changed


def move(all_pages: list[dict], page_id: str, delta: int) -> bool:
    """The teacher moves one page earlier (-1) or later (+1) within the pupil's work. From then on this pupil's
    order is the teacher's (pos_by 'teacher') and PenPal does not reorder it any more."""
    page = next((p for p in all_pages if p["id"] == page_id), None)
    if not page or not page.get("student_id"):
        return False
    mine = sorted((p for p in all_pages if p.get("student_id") == page["student_id"]), key=key)
    i = mine.index(page)
    j = i + delta
    if not 0 <= j < len(mine):
        return False
    mine.insert(j, mine.pop(i))
    for slot, p in zip(sorted(p["order"] for p in mine), mine):
        p["pos"], p["pos_by"] = slot, "teacher"
    return True


def key(p: dict):
    """Sort key for pages: a pupil's pages in their reading order, every pupil's block where it was uploaded."""
    return (p.get("pos", p.get("order", 0)), p.get("order", 0))
