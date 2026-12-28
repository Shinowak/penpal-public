"""AI suggestions for marking. The teacher decides; everything here is a proposal.

Guards against invented content:
  * evidence quotes must literally appear in the pupil's text, else dropped
  * curriculum quotes must literally appear in the uploaded curriculum, else dropped
  * points are clamped to the allowed range
"""

import difflib
import json
import math
import re
from dataclasses import dataclass, replace

from . import documents, ollama, plan, privacy, subjects

LANG_NAME = {"de": "German", "en": "English"}


def _sys(feedback_lang: str, address: str, rules: str = "") -> str:
    you = "informal 'du'" if address == "du" else "'you'"
    return (
        "You assist a teacher in Germany with marking pupils' written work. You only make proposals; "
        "the teacher decides. Be fair, specific and concise. Base every statement on the pupil's text "
        "and the given expectations – never invent facts about the text. "
        f"Write all feedback in {LANG_NAME.get(feedback_lang, 'German')}, addressing the pupil with {you}. "
        "Never use the pupil's name (marking may be anonymous). "
        "Quotes must be copied EXACTLY from the pupil's text (no corrections, no paraphrase)."
    ) + (rules or "")


def half_up(x: float) -> float:
    """To half points, 0.25 → 0.5 (as in the window – Python's round() would give 0.0 for 2.25 → 2.0)."""
    import math
    return math.floor(x * 2 + 0.5) / 2


STRICTNESS = {"mild": "Be generous: give credit for partly correct answers and the right idea.",
              "normal": "",
              "strict": "Be strict: only precise, complete answers count as fulfilled."}
TONE = {"encouraging": "Tone of the feedback: warm and encouraging, praise first.",
        "neutral": "",
        "direct": "Tone of the feedback: short, factual and direct."}


def guidance(template: dict) -> str:
    """The teacher's own standard for this test (required before PenPal assesses), as one prompt line."""
    g = (template.get("teacher_focus") or "").strip()
    extra = " ".join(x for x in (STRICTNESS.get(template.get("strictness") or "", ""),
                                 TONE.get(template.get("tone") or "", "")) if x)
    if not g and not extra:
        return ""
    return "\nTHE TEACHER'S OWN GUIDANCE FOR THIS TEST (it decides – follow it): " + " ".join(x for x in (g, extra) if x)


# --------------------------------------------------------------------------- sorting pages

def match_student(text: str, students: list[dict]) -> tuple[str | None, float]:
    """Find the pupil's name in the first lines of a page (no AI needed). Returns (id, confidence).
    If the name fits two pupils (about) equally well the page stays open for the teacher (#233)."""
    hits, conf = fitting_students(text, students)
    return (hits[0] if len(hits) == 1 else None), conf


def fitting_students(text: str, students: list[dict]) -> tuple[list[str], float]:
    """Every pupil the name in the first lines fits best – several if it does not tell them apart. The full name or the
    first name with an initial decides; a first name alone counts only if nobody's surname is there too."""
    words, initials = _name_words(text)
    named, first = {}, {}
    for s in students:
        parts = [re.sub("[-.]", " ", w.lower()).split() for w in privacy.words_of(s["name"])]  # 'Weber, Tom' → tom weber (#68)
        parts = [p for p in parts if p]
        if parts:
            named[s["id"]] = _full_name(words, initials, parts)
            first[s["id"]] = _first_name(words, parts[0])
    best = 0.0
    for scores in (named, first):
        top = max(scores.values(), default=0.0)
        best = max(best, top)
        if top >= 0.82:  # misread names that differ by a hair do not decide, a name written exactly does
            return [sid for sid, r in scores.items() if r >= max(0.82, top - (0 if top >= 1 else 0.05))], round(top, 2)
    return [], round(best, 2)


def _name_words(text: str) -> tuple[list[str], list[bool]]:
    """The words of the first lines, and which of them may be a shortened surname: on the same line as the word before,
    not a task mark ("a)", "A 1") and not a word of the page's head ("Klasse 7a", "Datum:")."""
    words, initials = [], []
    for line in text.splitlines()[:6]:
        found = [m for m in re.finditer(r"[\w.]+", line.lower()) if m[0].strip(".")]
        for i, m in enumerate(found):
            w, after = m[0].strip("."), line[m.end():].lstrip()
            mark = after[:1] in (")", ":") or (after[:1].isdigit() and (not m[0].endswith(".") or w in ("a", "s", "nr")))
            words.append(m[0])
            initials.append(i > 0 and not mark and w not in ("kl", "klasse", "class", "kurs", "datum", "date", "fach"))
    return words, initials


def _alike(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def _runs(words: list[str], n: int):
    return (words[i:i + n] for i in range(len(words) - n + 1))


def _first_name(words: list[str], name: list[str]) -> float:
    """How well the first name is found on the page. A short one only as written: "ein" is not "Erin"."""
    target = " ".join(name)
    if len(target) < 3:
        return 0.0
    ratios = [_alike(" ".join(w.strip(".") for w in run), target) for run in _runs(words, len(name))]
    best = max((r for r in ratios if r == 1 or len(target) > 5), default=0.0)
    return best + 0.01 * (len(name) - 1) if best else 0.0  # "Anna-Lena" on the page is Anna-Lena, not Anna


def _full_name(words: list[str], initials: list[bool], parts: list[list[str]]) -> float:
    """How well first name AND surname are found: in either order, run together ("AnnaBerg"), without the middle name,
    or with the surname cut to its initial. Word by word, so a long first name does not make up for another surname."""
    if len(parts) < 2:
        return 0.0
    first, rest = parts[0], [w for p in parts[1:] for w in p]
    score = 0.0
    for target, bonus in ((first + rest, 0.05), (rest + first, 0.05), (first + parts[-1], 0), (parts[-1] + first, 0)):
        for run in _runs(words, len(target)):
            run = [w.strip(".") for w in run]
            if all(_alike(a, b) > 0.5 for a, b in zip(run, target)):
                r = _alike(" ".join(run), " ".join(target))
                score = max(score, r + bonus if r == 1 else min(r + bonus, 0.99))
    given, family = "".join(first), "".join(rest)
    n = len(given)
    for w in (w.replace(".", "") for w in words):  # one word: a part of it must be the first name, not only the surname
        for a, b, whole in ((w[:n], w[n:], given + family), (w[-n:], w[:-n], family + given)):
            if _first_name([a], [given]) >= 0.8 and _alike(b, family) > 0.5:
                score = max(score, _alike(w, whole))
    n = len(first)
    for i, run in enumerate(_runs(words, n + 1)):  # "Tom W." – one letter, or a few with a full stop; also in the class list
        short = run[-1].strip(".")
        if initials[i + n] and ((len(short) == 1 or run[-1].endswith(".")) and any(w.startswith(short) for w in rest)
                                or any(len(w) == 1 and short.startswith(w) for w in rest)):
            score = max(score, _first_name(run[:-1], first))
    return score


# --------------------------------------------------------------------------- materials

PARTS_SCHEMA = {
    "type": "object",
    "properties": {"parts": {"type": "array", "items": {"type": "object", "properties": {
        "id": {"type": "string"}, "title": {"type": "string"}, "max": {"type": "number"},
        "task": {"type": "string"}, "expectations": {"type": "string"}},
        "required": ["id", "task", "expectations"]}},
        "has_material": {"type": "boolean"}, "material_note": {"type": "string"}},
    "required": ["parts", "has_material"],
}


def _parts_schema(criteria: list[dict]) -> dict:
    if not criteria:
        return PARTS_SCHEMA
    import copy
    sch = copy.deepcopy(PARTS_SCHEMA)
    sch["properties"]["parts"]["items"]["properties"]["criteria"] = {
        "type": "array", "items": {"type": "string", "enum": [c["id"] for c in criteria]}}
    return sch


def read_marking_scheme(model: str, text: str, template: dict, lang: str, **kw) -> dict:
    """Uploaded expectations / marking scheme → task + expectations + max points per part.
    Also notices whether the document contains task material (sources, data, texts the pupils
    work with) – PenPal then takes it over as task material, so nothing has to be uploaded twice."""
    block = next((b for b in template["blocks"] if b["kind"] == "parts"), None)
    ids = [p["id"] for p in block["parts"]] if block else ["A1"]
    criteria = template.get("criteria") or []
    crit_text = ("\n- criteria: which of these assessment criteria the part mainly assesses (1–2 ids):\n"
                 + "\n".join(f"  {c['id']} = {c['name']['en']} ({c['covers']['en']})" for c in criteria)) if criteria else ""
    prompt = (
        "Below is a teacher's marking scheme / expected answers (Erwartungshorizont) for a written test.\n"
        f"The test has these parts: {', '.join(ids)}. For each part, extract:\n"
        "- task: the task as stated,\n- expectations: ALL expected content for that part as a list, one "
        "expected point per line starting with '• '. Keep the teacher's wording. Do NOT summarise, shorten "
        "or drop anything – every requirement, fact and criterion in the document must appear. If one "
        "paragraph contains several distinct points (e.g. 'Achievements: …; Important facts: …'), give "
        "each its own line,\n"
        "- max: maximum points (BE) if stated, else 0." + crit_text + "\n"
        "If the document has more or fewer parts, return what is there with ids A1, A2, …\n"
        "Finally: has_material = true if the document ALSO contains task material the pupils work with – "
        "e.g. a source text, article, data table, climate data, statistics, a described map or picture, "
        "a text for mediation – not just task wording, answer lines or solutions. material_note = a few "
        "words naming that material (in the document's language), else empty.\n"
        f"Keep the document's language.\n\n--- DOCUMENT ---\n{text[:24000]}"
    )
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], _parts_schema(criteria), **kw)
    valid = {c["id"] for c in criteria}
    for p in res.get("parts", []):
        p["criteria"] = sorted({c for c in p.get("criteria") or [] if c in valid})[:2]
    added = restore_scheme_lines(text, res.get("parts", []))
    return {"parts": res.get("parts", []), "has_material": bool(res.get("has_material")),
            "material_note": (res.get("material_note") or "").strip(), "added": added}


# Where the marking scheme starts in a document that also holds the pupils' sheet, and a task heading in it.
_SCHEME_START = re.compile(
    r"^\s*(EHZ|Erwartungshorizont|Musterl[öo]sung\w*|L[öo]sung\w*|Bewertungs\w*|Korrektur\w*|Marking scheme|Mark scheme"
    r"|Expected answers?|Answer key|Solutions?|Corrig[ée]\w*|Bar[èe]me)\b(?:\s*\([^()\n]{0,30}\))?"
    r"(?:\s+(?:zu[rm]?|für|for|of|du|de la|des)\b[^\n:]{0,30})?\s*:?\s*$", re.I | re.M)  # a heading, not 'Lösungsweg siehe Heft'
# a task heading that is only a number ('3.', '4b)') – PenPal cannot tell which task it is, so the task before it ends
_NUMBER_HEADING = re.compile(r"^\s*(?!\d+\.\d+\.\d)\d+\s*[a-z]?\s*[.):]\s*\S{0,20}\s*$", re.I)
# lines that say how to mark, not what is expected – as an expectation no pupil could ever fulfil them
_MARKING_NOTE = re.compile(r"^(Hinweise?|Anmerkung\w*|Achtung|Tipp|Summe|Gesamt\w*|Insgesamt|Punkte\w*|Bewertung\w*"
                           r"|Nicht gewertet|L[öo]sung\w*|Siehe|Vgl|Notes?|Total|Sum|Marks?|Points?|Not credited|See|Remarque|Total des points)\b", re.I)
# a heading alone on its line: 'Aufgabe 3:', 'Aufgabe 2 (je 1 P):', 'Task 4b' – not a table row ('A1  Einleitung | / 2 | …')
_TASK_HEADING = re.compile(r"^\s*(?:Aufgabe|Teilaufgabe|Task|Question|Exercise|Exercice|Frage|A)\s*(\d+\s*[a-z]?)\b(?![.,]\d)"
                           r"(?:\s*\([^()|]{0,30}\))?[^|\n]{0,40}$", re.I)


def _task_key(pid: str) -> str:
    return re.sub(r"^(aufgabe|teilaufgabe|task|question|exercise|exercice|frage|a)\s*", "", (pid or "").strip().lower()).replace(" ", "")


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"\w+", s.lower()) if len(w) > 1 or w.isalpha()}


def thin_scheme_parts(parts: list[dict]) -> list[str]:
    """Tasks with one expectation (or none) for 4 points or more: there is no checklist (ADR 0005) and the points are
    a free estimate – the teacher is asked to add the expected points (#155)."""
    return [p.get("id", "") for p in parts
            if float(p.get("max") or 0) >= 4 and len(expectation_items(p.get("expectations", ""))) < 2]


def _overlap(a: str, b: str) -> bool:
    """Do two lines say the same – most words of the shorter one are in the other (a table row 'Zellkern | B – …'
    and the AI's 'Zellkern: B – …')?"""
    wa, wb = _words(a), _words(b)
    small = min(wa, wb, key=len)
    return bool(small) and len(wa & wb) / len(small) >= 0.8


def restore_scheme_lines(text: str, parts: list[dict]) -> dict:
    """The AI reading of a marking scheme sometimes keeps only the first line of a task (#155: five definitions for
    10 points, one arrived). Every substantive line under a task heading of the scheme that is not among that task's
    expectations is added to them, in place. Lines of the pupils' sheet (before an 'EHZ'/'Erwartungshorizont'/'Lösung'
    heading) are no expectations. Returns {part id: number of lines added} – the teacher is told."""
    head = _SCHEME_START.search(text or "")
    start = head.end() if head else 0
    sheet = [ln.strip() for ln in (text or "")[:start].splitlines() if ln.strip()]
    by_key = {_task_key(p.get("id", "")): p for p in parts}
    found: dict[str, list[str]] = {}
    current = None
    for raw in (text or "")[start:].splitlines():
        line = _expectation(raw)
        m = _TASK_HEADING.match(raw)
        if m:
            current = by_key.get(m.group(1).replace(" ", "").lower())
            continue
        if line.startswith("[") or _NUMBER_HEADING.match(raw):  # a figure description, or a task PenPal can't name
            current = None
            continue
        if current is None or not re.search(r"[^\W\d_]", line) or "©" in line \
                or len(re.sub(r"[_.\s]", "", line)) < 2 or _MARKING_NOTE.match(line):
            continue
        if any(difflib.SequenceMatcher(None, line.lower(), s.lower()).ratio() >= 0.8 for s in sheet):
            continue  # the task wording or a table header of the pupils' sheet
        found.setdefault(current["id"], []).extend(_split_at_points(line))
    added = {}
    for pid, lines in found.items():
        part = next(p for p in parts if p.get("id") == pid)
        have = expectation_items(part.get("expectations", ""))
        if not any(_overlap(h, ln) for h in have for ln in lines):
            continue  # what the AI read for this task is not under this heading (or it read nothing): not its scheme
        before, n = list(have), 0
        for line in lines:
            w = _words(line)
            known = set().union(*map(_words, have)) if have else set()
            if not w or len(w & known) / len(w) >= 0.8:
                continue  # the AI kept it, perhaps worded or split differently
            cut = next((i for i, h in enumerate(have) if _words(h) and len(_words(h) & w) / len(_words(h)) >= 0.8), None)
            if cut is None:
                have.append(line)
            else:  # the AI kept only the start of this line: the whole line replaces it
                have[cut] = line
            n += 1
        if have != before:
            part["expectations"] = "\n".join("• " + h for h in have)
            added[pid] = n
    return added


_POINT_MARK = re.compile(r"\(\s*\d+(?:[.,]\d+)?\s*(?:P|BE|Pkt\.?|Punkte?|VP|marks?|pts?|points?)\s*\)\s*[,;]?\s*", re.I)


def _split_at_points(line: str) -> list[str]:
    """'A (1 P), und zugleich B (1 P).' → two expectations: each mark of points closes one."""
    out, pos = [], 0
    for m in _POINT_MARK.finditer(line):
        if line[m.end():].strip(" .;,"):
            out.append(line[pos:m.end()].strip().rstrip(",;").strip())
            pos = m.end()
    out.append(line[pos:].strip())
    return [o for o in out if o]


def read_task_sheet(model: str, text: str, template: dict, **kw) -> dict:
    """The test itself (the pupils' task sheet) → tasks and points per part – no expectations: those come from the
    marking scheme or the teacher. Also notices task material on the sheet (source, chart, text …)."""
    criteria = template.get("criteria") or []
    crit_text = ("\n- criteria: which of these assessment criteria the part mainly assesses (1–2 ids):\n"
                 + "\n".join(f"  {c['id']} = {c['name']['en']} ({c['covers']['en']})" for c in criteria)) if criteria else ""
    prompt = (
        "Below is a written test as the pupils get it (task sheet). List EVERY task / sub-task in order, with:\n"
        "- id: its number or label exactly as on the sheet (e.g. 1, 2a, A3, Aufgabe 4 → 4); if unnumbered A1, A2 …,\n"
        "- title: a few words naming it (operator + topic, e.g. 'Klimadiagramm beschreiben'),\n"
        "- task: the task wording WORD FOR WORD (without the material itself),\n"
        "- max: the maximum points stated for it (BE, Punkte, P., marks) – 0 if none is stated; never guess,\n"
        "- expectations: always empty." + crit_text + "\n"
        "Sub-tasks with their own points (1a, 1b) are parts of their own; a heading without its own task is not.\n"
        "Finally: has_material = true if the sheet ALSO contains material the pupils work with – a source text, "
        "article, data table, climate data, statistics, a described map or picture – not just task wording or "
        "answer lines. material_note = a few words naming that material (in the document's language), else empty.\n"
        f"Keep the document's language.\n\n--- TEST ---\n{text[:24000]}"
    )
    import copy
    schema = copy.deepcopy(_parts_schema(criteria))
    schema["properties"]["parts"]["items"]["required"] = ["id", "title", "task", "max"]  # a short title helps the overview
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], schema, **kw)
    valid = {c["id"] for c in criteria}
    parts, seen = [], set()
    for i, p in enumerate(res.get("parts", [])):
        pid = (p.get("id") or f"A{i + 1}").strip()
        if pid in seen or not (p.get("task") or "").strip():
            continue
        seen.add(pid)
        parts.append({"id": pid, "title": (p.get("title") or "").strip(), "max": p.get("max") or 0,
                      "task": p["task"].strip(), "criteria": sorted({c for c in p.get("criteria") or [] if c in valid})[:2]})
    return {"parts": parts, "has_material": bool(res.get("has_material")),
            "material_note": (res.get("material_note") or "").strip()}


def fill_grid_task(block: dict, new_parts: list[dict]) -> None:
    """Tasks read from a file into a grid block (#44): it keeps its criteria, the file gives the task of the whole text."""
    task = "\n".join(f"{p['title']}: {p['task']}" if p.get("title") else p["task"]
                     for p in new_parts if (p.get("task") or "").strip())
    if task:  # a file without task wording leaves the teacher's task as it is
        block["task"] = task


def _plain_id(pid: str) -> str:
    """'A1', '1', '1.' and 'Aufgabe 1' are the same task."""
    return _task_key(pid).strip("().:")


def _unused(part: dict, assessed) -> bool:
    """An empty placeholder of the subject's template that nobody has filled in or assessed – points of their own are the
    teacher's too."""
    return not ((part.get("task") or "").strip() or (part.get("expectations") or "").strip() or part["id"] in assessed
                or part.get("thorough") or part.get("criteria_by_teacher")) \
        and _no_title(part) and (part.get("max") or 0) in subjects.placeholder_points()


def _no_title(part: dict) -> bool:
    """No title yet, or only the template's 'Aufgabe 1'."""
    return bool(re.fullmatch(r"((Aufgabe|Assignment) \d+)?", (part.get("title") or "").strip()))


def _match_parts(old: list[dict], new_ids: list[str]) -> list[dict | None]:
    """The task of the work each task of the file means: the same id, then '1' = 'A1'; by position only if no id fits at
    all and both have the same number of tasks – a task must never get the expectations of another."""
    found: list[dict | None] = [None] * len(new_ids)
    free = list(old)
    for same in (lambda p, i: p["id"] == i, lambda p, i: _plain_id(p["id"]) == _plain_id(i)):
        for n, pid in enumerate(new_ids):
            hit = next((p for p in free if same(p, pid)), None) if found[n] is None else None
            if hit is not None:
                found[n] = hit
                free.remove(hit)
    return list(old) if not any(found) and len(old) == len(new_ids) else found


def merge_parts(old: list[dict], read: list[dict], with_criteria: bool, assessed=(), late: dict | None = None) -> dict:
    """Tasks read from a file (task sheet or marking scheme) into the tasks of the assignment – one rule for both (#188).
    Whatever the file says nothing about stays, and so do always the teacher's criteria, 'gründlich' and the unit. Where
    the file says something else, it counts – but titles are the AI's wording and only fill an empty one. A recognised
    task keeps its id, so its assessments still fit. Tasks missing in the file stay behind the others, except unused
    placeholders. `assessed`: ids of tasks with an assessment. `late`: what the teacher typed since the file was
    given (edits.tasks_typed_since) – it stays (#244).
    → parts, read (the tasks that were in the file), names (id in the file → id here), changed, kept and typed (ids, for
    the teacher)."""
    names, ids, typed = {}, [], []
    for i, p in enumerate(read):
        pid = (p.get("id") or "").strip() or f"A{i + 1}"
        base = _plain_id(pid) if _plain_id(pid)[:1].isdigit() else pid
        label, k = base, 2
        while _plain_id(label) in map(_plain_id, ids):  # the same id again: '1-2', the same at every reading
            label, k = f"{base}-{k}", k + 1
        ids.append(label)
        names.setdefault(p.get("id") or pid, label)
    matched = _match_parts(old, ids)
    with_a = bool(old) and all(re.match(r"A\d", p["id"]) for p in old)
    taken = {p["id"] for p in old} | set(assessed)  # an assessment of a deleted task must not pass to a new one
    out, changed = [], []
    for pid, n, prev in zip(ids, read, matched):
        unused = prev is None or _unused(prev, assessed)
        if prev is not None and (not unused or _plain_id(prev["id"]) == _plain_id(pid)):
            pid = prev["id"]
        else:
            pid = base = f"A{pid}" if with_a and pid[:1].isdigit() else pid
            k = 2
            while pid in taken:
                pid, k = f"{base}-{k}", k + 1
            taken.add(pid)
        part = subjects.new_part(pid) | (prev or {}) | {"id": pid}
        if prev is not None and pid != prev["id"]:
            part["title"] = ""  # a placeholder used for another task: 'Aufgabe 1' would be wrong
        if _no_title(part) and (n.get("title") or "").strip():
            part["title"] = n["title"].strip()
        says = {k: v for k in ("max", "task", "expectations")
                if (v := n[k].strip() if isinstance(n.get(k), str) else n.get(k))}
        if with_criteria and not part.get("criteria_by_teacher"):
            says["criteria"] = n.get("criteria") or part.get("criteria") or []
        mine = (late or {}).get(prev["id"], ()) if prev is not None else ()
        if any(k in mine and _squeezed(part[k]) != _squeezed(v) for k, v in says.items()):
            typed.append(pid)
        says = {k: v for k, v in says.items() if k not in mine}
        if not unused and any(part.get(k) and _squeezed(part[k]) != _squeezed(v) for k, v in says.items()):
            changed.append(pid)
        part.update(says)
        if "expectations" in says:
            part.pop("scheme_source", None)  # the file's, no longer the AI's draft
        out.append(part)
    used = [id(p) for p in matched if p is not None]
    kept = [p for p in old if id(p) not in used and not _unused(p, assessed)]
    return {"parts": out + kept, "read": out, "changed": changed, "kept": [p["id"] for p in kept], "typed": typed,
            "names": {i: out[ids.index(label)]["id"] for i, label in names.items()}}


def _squeezed(v):
    return " ".join(v.split()) if isinstance(v, str) else v


COMP_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
        "code": {"type": "string"}, "title": {"type": "string"}, "quote": {"type": "string"}},
        "required": ["title", "quote"]}}},
    "required": ["items"],
}


def _index_chunk(model: str, ch: dict, pages: list[dict], cancel=None, depth: int = 0, **kw) -> tuple[list[dict], bool]:
    """Competences of one piece. A cut-off answer is rescued as far as it is complete; if nothing can be
    rescued the piece is split in two and tried again (once). Returns (items, complete)."""
    prompt = (
            "This is an excerpt of an official curriculum (pages marked [[page N]]). List ALL competences, "
            "learning objectives, topics and content areas it defines – every numbered topic (e.g. E.1, E.2, "
            "E.3, Q1.1 …) must appear. For each: code (exactly as in the document, else empty), a short title "
            "IN THE DOCUMENT'S LANGUAGE (never translate), and quote: ONE short sentence or phrase copied WORD "
            "FOR WORD from the excerpt that states it (no page markers). Do not add anything that is not in the "
            "excerpt. Skip tables of contents and prefaces. Keep it short: title at most 10 words, quote at "
            "most 15 words, each competence only once.\n\n" + ch["text"]
        )
    try:
        res = ollama.chat_json(model, [{"role": "user", "content": prompt}], COMP_SCHEMA, salvage=True,
                               options={"num_predict": 3500}, cancel=cancel, **kw)
    except ollama.OllamaError:
        res = None
    if res is None or res.get("_salvaged"):
        # no answer – or one that was cut off because the piece lists more than fits into one answer (dense pages of
        # competences): read it in two halves instead of keeping a part of it. Twice at most (quarters); only then
        # what could be rescued is kept and the piece counts as not read completely.
        sub = documents.chunks([p for p in pages if ch["from"] <= p["page"] <= ch["to"]], max_chars=len(ch["text"]) // 2 + 1)
        if depth < 2 and len(sub) > 1 and not (cancel and cancel()):
            got, ok = [], True
            for s in sub:
                items, done = _index_chunk(model, s, pages, cancel, depth + 1, **kw)
                got += items
                ok = ok and done
            return got, ok
        if res is None:
            return [], False
    items = []
    for it in res.get("items", []):
        page = documents.find_quote(pages, it.get("quote", ""))
        if page:  # only keep what really is in the document
            items.append({"code": (it.get("code") or "").strip(), "title": it["title"].strip(),
                          "quote": it["quote"].strip(), "page": page})
    return items, not res.get("_salvaged")


def curriculum_index(model: str, pages: list[dict], progress=None, cancel=None, start: dict | None = None,
                     on_piece=None, **kw) -> tuple[list[dict], list]:
    """List the competences / topics of an uploaded curriculum – with verified quotes and pages.
    A piece the model cannot answer properly is skipped (and reported) instead of failing everything.
    start = {'piece': i, 'items': [...], 'skipped': [...]} goes on after a pause; on_piece(state) is called after
    every finished piece with exactly that state (to be saved)."""
    parts = documents.chunks(pages)
    first = 0
    out, skipped = [], []
    if start and start.get("pieces") == len(parts):
        first, out, skipped = start["piece"], list(start["items"]), [tuple(x) for x in start.get("skipped", [])]
    for i, ch in enumerate(parts):
        if i < first:
            continue
        if cancel and cancel():
            break
        if progress:
            progress(i, len(parts), ch["from"], ch["to"], [x["title"] for x in out[-3:]], len(out))
        items, complete = _index_chunk(model, ch, pages, cancel, **kw)
        if cancel and cancel():  # an interrupted piece is read again after a pause, never kept half
            break
        out += items
        if not complete:
            skipped.append((ch["from"], ch["to"]))
        if on_piece:
            on_piece({"piece": i + 1, "pieces": len(parts), "items": out, "skipped": skipped})
    if progress:
        progress(len(parts), len(parts), None, None, [], len(out))
    # drop duplicates: same quote, a quote contained in another, or the same code + title
    uniq = []
    for it in out:
        q = documents.normalise(it["quote"])
        ct = (it.get("code", "").lower(), documents.normalise(it["title"]))
        dup = next((u for u in uniq if q in documents.normalise(u["quote"]) or documents.normalise(u["quote"]) in q
                    or (ct[0] and ct == (u.get("code", "").lower(), documents.normalise(u["title"])))), None)
        if dup is None:
            uniq.append(it)
        elif not dup.get("code") and it.get("code"):
            dup["code"] = it["code"]
    return uniq, skipped


PICK_SCHEMA = {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "integer"}}},
               "required": ["ids"]}


REFS_SCHEMA = {"type": "object", "properties": {"refs": {"type": "array", "items": {"type": "object", "properties": {
    "n": {"type": "integer"}, "kind": {"type": "string", "enum": ["topic", "skill"]},
    "parts": {"type": "array", "items": {"type": "string"}}, "why": {"type": "string"}},
    "required": ["n", "kind", "why"]}}}, "required": ["refs"]}


def suggest_references(model: str, items: list[dict], parts: list[dict], title: str, year: str, lang: str,
                       **kw) -> list[dict]:
    """Curriculum references for a test, ready to be shown as a list the teacher checks (not ticks):
    each with kind (topic/content vs. skill/competence), the task part(s) it belongs to and a one-line
    reason. Only items from the list – by number – so nothing can be invented."""
    if not items:
        return []
    listing = "\n".join(f"{i}: [p. {it.get('page')}{', ' + it['year'] if it.get('year') else ''}"
                        f"{', ' + it['strand'] if it.get('strand') else ''}{', ' + it['kind'] if it.get('kind') else ''}] "
                        f"{it.get('code', '')} {it['title']}" + (f" (in topic '{it['topic']}')" if it.get("topic") else "")
                        + f" – „{it.get('quote', '')[:80]}“" for i, it in enumerate(items[:400]))
    # task wording alone can be very short ("Drawing") – the start of the expectations says what it is about
    tasks = "\n".join(f"{p['id']} ({p.get('max') or '?'} BE): {p.get('task') or p.get('title') or ''}"
                       + (f"\n   expected: {' '.join((p.get('expectations') or '').split())[:300]}" if p.get('expectations') else "")
                       for p in parts)[:5000]
    prompt = (f"A written test \"{title}\" for year group {year or 'unknown'}. Its tasks:\n{tasks}\n\n"
              "From the numbered curriculum entries below, choose those this test really draws on – usually 3 to 8: "
              "the content TOPIC(S) it belongs to (kind = topic) and the SKILLS/competences the tasks demand "
              "(kind = skill, e.g. reading a climate chart, working with sources). Prefer entries for the class's "
              f"year group ({year or '?'}) when the curriculum distinguishes years. For each: n = its number, kind, "
              "parts = the task ids it belongs to, why = ONE short sentence in "
              f"{LANG_NAME.get(lang, 'German')} why it fits. Never invent entries.\n\n" + listing)
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], REFS_SCHEMA, salvage=True, **kw)
    out, seen = [], set()
    valid_parts = {p["id"] for p in parts}
    for r in res.get("refs", []):
        i = r.get("n")
        if isinstance(i, int) and 0 <= i < min(len(items), 400) and i not in seen:  # only entries the model saw
            seen.add(i)
            got = [x for x in r.get("parts") or [] if x in valid_parts] or \
                [x for x in sorted(valid_parts) if re.search(rf"\b{re.escape(x)}\b", r.get("why") or "")]
            # an ordered curriculum knows what the entry is; the model only decides for entries not yet ordered
            known = {"skill": "skill", "topic": "topic", "content": "topic"}.get(items[i].get("kind") or "")
            out.append(dict(items[i], kind=known or (r.get("kind") if r.get("kind") in ("topic", "skill") else "topic"),
                            parts=got,
                            why=(r.get("why") or "").strip(), source="ai"))
    return out[:10]


def suggest_competences(model: str, items: list[dict], task_text: str, **kw) -> list[int]:
    """Which curriculum items fit this assignment? Returns indices into items (used by the scheme draft)."""
    if not items:
        return []
    listing = "\n".join(f"{i}: {it.get('code', '')} {it['title']}" for i, it in enumerate(items[:400]))
    prompt = ("Task(s) of a written test:\n" + task_text[:4000] +
              "\n\nFrom this list of curriculum items, choose the (at most 6) that this test assesses most "
              "directly. Answer with their numbers.\n\n" + listing)
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], PICK_SCHEMA, **kw)
    return [i for i in res.get("ids", []) if isinstance(i, int) and 0 <= i < min(len(items), 400)][:6]


# --------------------------------------------------------------------------- language errors

ERR_SCHEMA = {
    "type": "object",
    "properties": {"errors": {"type": "array", "items": {"type": "object", "properties": {
        "quote": {"type": "string"}, "mark": {"type": "string"},
        "correction": {"type": "string"}, "note": {"type": "string"}},
        "required": ["quote", "mark", "correction"]}}},
    "required": ["errors"],
}


def error_stats(transcript: str, errors: list[dict]) -> dict:
    """Plain counting – no AI: how many errors, per 100 words, per correction mark."""
    words = len(re.findall(r"\w+", transcript))
    by_mark: dict[str, int] = {}
    for e in errors:
        by_mark[e["mark"]] = by_mark.get(e["mark"], 0) + 1
    return {"words": words, "total": len(errors), "per100": round(len(errors) / words * 100, 1) if words else 0,
            "by_mark": dict(sorted(by_mark.items(), key=lambda kv: -kv[1]))}


def suggest_deduction(stats: dict, max_deduction: float) -> float:
    """Proposal only: 0 below 3 errors/100 words, half the maximum up to 6, full maximum above."""
    r = stats.get("per100", 0)
    if r < 3:
        return 0.0
    return float(max_deduction) if r > 6 else half_up(max_deduction / 2)


def language_errors(model: str, transcript: str, image_b64, subject: str, lang: str, rules: str = "",
                    text_lang: str | None = None, **kw) -> list[dict]:
    text_lang = text_lang or subjects.SUBJECTS[subject]["text_language"]
    marks = subjects.marks_for(subject, text_lang)
    legend = ", ".join(f"{m['code']} = {m['en']}" for m in marks)
    target = LANG_NAME.get(text_lang, "German")
    prompt = (
        f"Mark the language errors in this pupil's {target} text, like a teacher marking in the margin.\n"
        f"Use only these correction marks: {legend}.\n"
        "For each error give: quote = the wrong word(s) copied EXACTLY from the text (short, 1–5 words), "
        "mark = one code from the list, correction = the correct form, note = a very short explanation "
        f"(in {LANG_NAME.get(lang, 'German')}) or empty.\n"
        "Only real errors – no style preferences. Photos of the original pages are attached: if the typed "
        "text and the photo disagree about a spelling, trust the photo – the pupil's actual mistakes count.\n\n"
        + (rules or "") + "\n--- TEXT ---\n" + transcript
    )
    msg = {"role": "user", "content": prompt}
    images = image_b64 if isinstance(image_b64, list) else ([image_b64] if image_b64 else [])
    if images:
        msg["images"] = images[:3]  # all pages of the submission (max. 3), so the photo can overrule the typed text
    # only runs when language is assessed: thinking first, so the pupils' errors are found as written (#164)
    res = ollama.chat_json(model, [msg], ERR_SCHEMA, **{"think": plan.think("errors"), **kw})
    if not isinstance(res.get("errors"), list):  # no list is not 'no errors'
        ollama.notice("nt_errors_incomplete")
        return []
    codes = {m["code"] for m in marks}
    out, seen = [], []
    for e in res.get("errors", []):
        q, corr = (e.get("quote") or "").strip(), (e.get("correction") or "").strip()
        if e.get("mark") not in codes or not documents.quote_in_text(transcript, q, min_len=1):
            if q:
                ollama.notice("nt_error_dropped", q=q[:80])
            continue
        if not corr or corr == q:  # "Flugschrift → Flugschrift" is no error
            continue
        key = (q.lower(), e.get("mark"))
        occurrences = max(len(x.findall(transcript)) for x in documents.quote_patterns(q)) or 1
        if sum(1 for k in seen if k == key) >= occurrences:  # same mistake twice is fine, invented repeats aren't
            continue
        seen.append(key)
        out.append({"quote": q, "mark": e["mark"], "correction": corr, "note": (e.get("note") or "").strip()})
    return out


# --------------------------------------------------------------------------- content parts

PART_SCHEMA = {
    "type": "object",
    "properties": {
        # the order is the order of the answer (#173): strengths and weaknesses first, the points built on them last
        "positives": {"type": "array", "items": {"type": "string"}},
        "negatives": {"type": "array", "items": {"type": "string"}},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "points_reason": {"type": "string"},
        "points": {"type": "number"},
        "comment": {"type": "string"},
    },
    "required": ["positives", "negatives", "evidence", "points_reason", "points", "comment"],
}


CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {"type": "array", "items": {"type": "object", "properties": {
            # note first, then status and points built on it (#173)
            "n": {"type": "integer"}, "quote": {"type": "string"}, "note": {"type": "string"},
            "status": {"type": "string", "enum": ["full", "partial", "missing", "na"]}, "points": {"type": "number"}},
            "required": ["n", "quote", "note", "status", "points"]}},
        "extra": {"type": "string"},
        "points_reason": {"type": "string"},
        "comment": {"type": "string"},
    },
    "required": ["items", "extra", "points_reason", "comment"],
}


def expectation_items(expectations: str) -> list[str]:
    """One expectation per line/bullet (the way teachers write an Erwartungshorizont)."""
    return [e for line in (expectations or "").splitlines() if (e := _expectation(line))]


# Numbering or a bullet before an expectation – not a minus sign, a decimal number, a date or a century (#237)
_MONTH = (r"(?:Jan(?:uary?)?|Feb(?:ruary?)?|März|Mar(?:ch)?|Apr(?:il)?|Ma[iy]|Jun[ie]?|Jul[iy]?|Aug(?:ust)?|Sept?(?:ember)?"
          r"|O[kc]t(?:ober)?|Nov(?:ember)?|De[zc](?:ember)?)")
_LINE_MARK = re.compile(r"^\s*(?:[•·*]\s*|[-–]\s+(?!\s|\d+(?:[.,]\d+)?\s*(?:°|$))|\d{1,2}\)\s*"
                        rf"|\d{{1,2}}\.\s*(?![\s\d]|{_MONTH}\b\.?\s*(?:\d|$)|Jahrhundert|Jh\b))", re.I)
_NO_EXPECTATION = re.compile(r"[\W_]*|[a-z]\)|/\s*\d+|(?:\d+(?:[.,]\d+)?\s*)?(?:P|BE|VP|Pkt)\.?", re.I)  # empty, a label, mere points


def _expectation(line: str) -> str:
    """A line of a marking scheme without its numbering or bullet, '' if it expects nothing. Short ones count ('CO2')."""
    s = _LINE_MARK.sub("", line, count=1).strip()
    return "" if _NO_EXPECTATION.fullmatch(s) else s


def _material_block(material: str) -> str:
    if not material.strip():
        return ""
    return ("\n\nTASK MATERIAL – the source/text the pupils worked with. Use it ONLY to check whether the pupil's "
            "statements and quotes are correct and how well the answer refers to the material. It does NOT define "
            "points – the expectations do.\n--- MATERIAL ---\n" + material[:9000] + "\n--- END MATERIAL ---")


@dataclass(frozen=True)
class Context:
    """What the AI gets for assessing one task of one pupil, whatever the kind of request (#200) – built once by the job.
    Each request says how it uses it: a marking scheme decides the points alone, curriculum and descriptors only where it
    does not hold (ADR 0005, 0011); material never gives points (ADR 0007)."""
    text: str                # the pupil's text, names hidden
    focus: str               # subject focus and the teacher's own guidance
    refs: list               # curriculum of this assignment
    feedback_lang: str
    address: str
    rules: str = ""          # learned rules
    material: str = ""
    images: list | None = None
    levels: str = ""         # official attainment descriptors of the task's criteria
    standard: str = ""       # the teacher's confirmed judgements of other pupils (teacher_standard)
    names: tuple | list = ()  # the class's names: hidden in the task as the AI reads it, never in what is kept (#260)

    def shown(self, part: dict) -> dict:
        """The task as the AI reads it."""
        return privacy.nameless_part(part, self.names)


def assess_part(model: str, part: dict, ctx: Context, on_curriculum=None, **kw) -> dict:
    """With a bulleted Erwartungshorizont: tick off every expectation (full / partial / missing,
    with a quote) and derive the points from that – consistent and traceable, like the teacher's
    ✓/✗ lists. Without one: holistic judgement.
    The order the teacher set (#50): 1. the marking scheme decides the points; 2. where it does not hold (no scheme for
    this part, or no expectation fits this pupil's answer) the curriculum, the official level descriptors and the
    teacher's own marking sheet do – marked as such, so the teacher always sees it. on_curriculum() is called when that
    takes a second request.
    A task without a maximum is judged all the same, but without points (#269)."""
    if not float(part.get("max") or 0):
        # a stand-in, so that the AI is not asked for something between 0 and 0
        stated = sum(expectation_points(i) or 0 for i in expectation_items(part.get("expectations", "")))
        return _without_points(part, ctx.feedback_lang, assess_part(model, part | {"max": stated or 10}, ctx, on_curriculum, **kw))
    items = expectation_items(part.get("expectations", ""))
    if plan.how(part) != "open":
        r = _assess_checklist(model, part, items, ctx, **kw)
        if r.get("points") is not None or r.get("incomplete") or not (ctx.refs or ctx.levels):
            return r
        if on_curriculum:
            on_curriculum()
        ollama.notice("nt_by_curriculum", part=part["id"])  # no expectation fits this pupil's variant
        h = _assess_holistic(model, part, replace(ctx, standard=""), scheme_missed=True, **kw)  # judged by another variant
        return dict(h, mode="curriculum", judged_by="curriculum", checks=r.get("checks") or [])
    r = _assess_holistic(model, part, ctx, **kw)
    return dict(r, judged_by="curriculum") if not items and (ctx.refs or ctx.levels) else r


def part_focus(template: dict, part: dict, focus: str) -> str:
    """The focus of the subject, with the criteria this task assesses."""
    crit = {c["id"]: c for c in template.get("criteria") or []}
    assessed = [crit[c] for c in part.get("criteria") or [] if c in crit]
    return focus + ("\nThis task assesses: " + "; ".join(f"{c['name']['en']} ({c['covers']['en']})" for c in assessed) if assessed else "")


def second_checks(model: str, part: dict, ctx: Context, **kw) -> list[dict]:
    """The expectations of a task ticked off by another model, for the second opinion ([] = no usable answer)."""
    items = expectation_items(part.get("expectations", ""))
    if not float(part.get("max") or 0):  # as in assess_part: not between 0 and 0
        part = part | {"max": sum(expectation_points(i) or 0 for i in items) or 10}
    return _assess_checklist(model, part, items, ctx, **kw)["checks"]


PHOTO_HINT = ("\n\nPHOTOS of the pupil's pages are attached. Parts of the answer may be drawn or filled in rather than "
              "written – diagrams (e.g. a climate chart: temperature curve, precipitation bars, axes, labels, scale), maps, "
              "tables, sketches, markings, ticked boxes, numbers in blanks. Judge those FROM THE PHOTO: check them against "
              "the expectations as carefully as text (correct values plotted? axes labelled? colours/legend? correct "
              "place?). Evidence from the photo: write it as a short description in square brackets starting with "
              "'Foto:' (e.g. [Foto: Temperaturkurve rot, y-Achse in °C beschriftet]). If the photo is unclear, say so "
              "instead of guessing.")


# Words in a task or its expectations that say: the pupil draws, labels, ticks or fills in something – the answer
# (or a part of it) is on the page, not in the text that was read. German, English, French (the school's sections).
# Naming a diagram or a map alone is not enough ("Werte das Klimadiagramm aus" is answered in words).
_VISUAL = r"(diagramm\w*|tabelle|karte|grafik|skizze|mind ?map|zeitstrahl|zeitleiste|schaubild|schema|kurve|stammbaum|diagram|chart|graph|table|map|timeline|sketch|tableau|schéma|carte|graphique|frise)"
_ON_THE_PAGE = re.compile(
    # doing something on the page
    r"zeichn|skizzier|beschrift|ankreuz|kreuz\w*\b.{0,30}\ban\b|markier|trag\w*\b.{0,40}\bein\b|einzutragen|eingetragen"
    r"|ausfüll|füll\w*\b.{0,30}\b(aus|ein)\b|lückentext|verbinde\b|ordne\w*\b.{0,40}\bzu\b.{0,30}(pfeil|linie|strich)|unterstreich|\bfärb|anmal|mal\w*\b.{0,20}\ban\b"
    r"|schraffier|umkreis|einkreis|konstruier"
    r"|\bdraw|\bsketch\b|\blabel|\btick\b|fill in|underline|\bcolou?r in|\bshade\b|\bplot\b|annotate|\bcircle the"
    r"|dessine|coche|souligne|colorie|\breli(e|ez|er)\b|entoure|légende[zr]"
    # making or completing a diagram, table, map …
    r"|(erstell|ergänz|vervollständig|entwirf|entwerf|gestalt|fertig\w*\b.{0,20}\ban|leg\w*\b.{0,30}\ban|complete|create|make|construct|complète|réalise|construis)\w*\b.{0,60}\b" + _VISUAL +
    # what a marking scheme says about something drawn
    r"|achsen?beschrift|\bachsen?\b|\bsäulen?\b|\bbalken\b|\blegende\b|maßstab|\bpfeile?\b|\baxis\b|\baxes\b|\barrows?\b|\bflèches?\b|\baxes?\b.{0,20}(gradu|légend)"
    # what a marking scheme says about how something drawn looks (neat, ruler, colours, squares of the grid)
    r"|\blineal|\bfarb(e|en|ig|lich)\b|\bsauber|kästchen|\bcolou?rs?\b|\bruler\b|\bneat(ly|ness)?\b|\bcouleurs?\b|\brègle\b|\bsoign"
    r"|\[foto|\[photo", re.I | re.S)


def part_needs_photo(part: dict) -> bool:
    """Does assessing this part need the photos of the pages – is something drawn, labelled, ticked or filled in?
    Judged from the task, its title and the expectations (generously: in doubt the photos are looked at). For a
    pure text task the text was read from the photos already – sending them again costs about half a minute per
    part and pupil (measured 2026-11-15: 3 photos ≈ 9000 word pieces, 36 s; without 1.4 s)."""
    return bool(_ON_THE_PAGE.search(" \n ".join(str(part.get(k) or "") for k in ("title", "task", "expectations"))))


def photos_for(template: dict, part: dict, text: str) -> bool:
    """The assignment's setting: False = never · 'all' = for every part · else (True, 'auto') = where it is needed –
    parts with something on the page, and work with hardly any text (then the photo is all there is)."""
    mode = template.get("image_analysis", True)
    if mode is False:
        return False
    return mode == "all" or part_needs_photo(part) or len((text or "").split()) < 25


def _only_heading(quote: str, expectation: str, part: dict) -> bool:
    """Is the quoted 'evidence' nothing but the term that is asked for (the text before ':' in the expectation, e.g.
    'Mitose') or the part's title – i.e. the printed heading of an empty answer?"""
    norm = lambda x: re.sub(r"[\W_]+", " ", (x or "").lower()).strip()  # noqa: E731
    q = norm(quote)
    if not q:
        return False
    labels = {norm(expectation.split(":", 1)[0]) if ":" in expectation else "", norm(part.get("title", "")), norm(part.get("id", ""))}
    return q in {lab for lab in labels if lab}


def _visual(q: str) -> bool:
    return q.startswith("[") and q[1:].lower().startswith(("foto", "photo"))


def _user_msg(prompt: str, images) -> dict:
    msg = {"role": "user", "content": prompt}
    if images:
        msg["images"] = list(images)[:3]
    return msg


SHEET_WINS = ("Where the teacher's own guidance or marking sheet says otherwise, the teacher's sheet wins – it is made "
              "for this test")


def curriculum_line(ref: dict) -> str:
    """One curriculum reference as a prompt line: '- code title' (the same in assessment and chat, #54)."""
    return f"- {ref.get('code', '')} {ref.get('title', '')}".replace("-  ", "- ")


def _curriculum_for_feedback(refs: list[dict]) -> str:
    """The curriculum of this test – the teacher's decision (#49): it shapes the comment and the next steps, the
    points come from the marking scheme alone."""
    if not refs:
        return ""
    return ("\n\nCURRICULUM COMPETENCES of this test (use them only for the comment and next steps – they do not change "
            "any status or points):\n" + "\n".join(curriculum_line(r) for r in refs[:8]))


def _levels_block(levels: str, decides: bool) -> str:
    """Official attainment descriptors of the criteria this part assesses (A best … FX)."""
    if not levels:
        return ""
    use = ("use them together with the curriculum to judge the level and propose points" if decides else
           "use them only to word the comment – the expectations decide the points")
    return f"\n\nOFFICIAL ATTAINMENT DESCRIPTORS of the criteria of this task ({use}). {SHEET_WINS}:\n" + levels


EXAMPLES_FROM = 2  # confirmed submissions before the teacher's judgements become the standard (like ADR 0006)
EXAMPLES_MAX = 6
EXAMPLE_QUOTE_MAX = 200  # characters of the pupil's words per example: six stay small even in the 16k context
CHECK_STATUSES = ("full", "partial", "missing")


def teacher_examples(assignment: dict, part_id: str, exclude: str, name_parts: list[str]) -> list[dict]:
    """The teacher's confirmed judgements of other pupils' answers to this task – the standard the AI follows (#166).
    Only from confirmed submissions, only once at least two are confirmed, only entries with the pupil's words, names
    masked; different statuses first so the AI sees where the teacher draws the line."""
    confirmed = [(sid, s) for sid, s in (assignment.get("submissions") or {}).items()
                 if s.get("confirmed") and sid != exclude]
    if len(confirmed) < EXAMPLES_FROM:
        return []
    buckets: dict[str, list[dict]] = {}
    for _, s in confirmed:
        for c in ((s.get("assessment") or {}).get("parts", {}).get(part_id) or {}).get("checks") or []:
            quote = (c.get("quote") or "").strip()
            if c.get("status") in CHECK_STATUSES and c.get("expectation") and (quote or c["status"] == "missing"):
                buckets.setdefault(c["status"], []).append({
                    "expectation": privacy.mask_text(c["expectation"], name_parts), "status": c["status"],
                    "quote": privacy.mask_text(quote, name_parts)[:EXAMPLE_QUOTE_MAX] or "(nothing found)"})
    out = []
    while len(out) < EXAMPLES_MAX and any(buckets.values()):
        for st in CHECK_STATUSES:
            if buckets.get(st) and len(out) < EXAMPLES_MAX:
                out.append(buckets[st].pop(0))
    return out


STANDARD = ("\n\nTHE TEACHER'S OWN JUDGEMENTS of other pupils' answers to this part (confirmed by the teacher). They "
            "are the standard: judge this pupil exactly as strictly or generously as the teacher did:\n")


def _examples_block(examples) -> str:
    if not examples:
        return ""
    rows = "\n".join(f"- [{e['status']}] {e['expectation']} ← \"{e['quote']}\"" for e in examples)
    return STANDARD + rows


JUDGED_MAX = 4  # open judgements: the range from the fewest to the most points, few because each is longer


def teacher_standard(assignment: dict, part: dict, how: str, exclude: str, name_parts: list[str]) -> str:
    """The teacher's confirmed judgements of other pupils' answers to this task, as the AI reads them (#166, #200): ticked
    expectations for a checklist; for an open question or a grid the points with the teacher's text under ✓ and ✗ –
    only judgements made for the task and the maximum as they are now ('5 of 5' is not '5 of 10')."""
    if how in ("checklist", "thorough"):
        return _examples_block(teacher_examples(assignment, part["id"], exclude, name_parts))
    now, pid = basis(assignment["template"]) if assignment.get("template") else {}, part["id"]
    judged = []
    for sid, s in (assignment.get("submissions") or {}).items():
        ass = s.get("assessment") or {}
        r, made = (ass.get("parts") or {}).get(pid) or {}, ass.get("basis") or {}
        same = all(made.get(k, now.get(k)) == now.get(k) for k in (pid, f"{pid}#max"))  # no basis: from before it existed
        if s.get("confirmed") and sid != exclude and same and (r.get("positives") or r.get("negatives")) \
                and r.get("points") is not None and r["points"] <= part["max"]:
            judged.append(r)
    judged.sort(key=lambda r: r["points"])
    if len(judged) < EXAMPLES_FROM:
        return ""
    n = min(JUDGED_MAX, len(judged))
    rows = []
    for r in (judged[round(i * (len(judged) - 1) / (n - 1))] for i in range(n)):
        # names first, then the cut: half a name would not be recognised (ADR 0014)
        said = [f"{sign} " + privacy.mask_text(" ".join("; ".join(items).split()), name_parts)[:EXAMPLE_QUOTE_MAX]
                for sign, items in marked(r)]
        rows.append(" ".join([f"- {_num(r['points'])} of {_num(part['max'])} points.", *said]))
    return STANDARD + "\n".join(rows)


def _enclosed(ctx: Context, between: str = "") -> str:
    """The end of every assessing request: photos, what this kind adds, material, the teacher's standard, the text."""
    return ((PHOTO_HINT if ctx.images else "") + between + _material_block(ctx.material) + ctx.standard
            + "\n\n--- PUPIL'S TEXT (as read from the photos) ---\n" + (ctx.text or "(hardly any text – judge from the photos)"))


def _ask(model: str, part: dict, ctx: Context, prompt: str, schema: dict, how: str, **kw) -> dict:
    return ollama.chat_json(model, [{"role": "system", "content": _sys(ctx.feedback_lang, ctx.address, ctx.rules)},
                                    _user_msg(prompt, ctx.images)], schema, think=plan.think("thorough" if part.get("thorough") else how), part=part["id"], **kw)


def _assess_checklist(model: str, part: dict, items: list[str], ctx: Context, **kw) -> dict:
    images, feedback_lang = ctx.images, ctx.feedback_lang
    worth = line_points(part, items)
    listing = "\n".join(f"{i + 1}. {privacy.mask_text(it, ctx.names)} [{_num(w)} P]" for i, (it, w) in enumerate(zip(items, worth)))
    ai = ctx.shown(part)
    prompt = (
        f"Part {part['id']} – {ai.get('title', '')}\nTask: {ai.get('task') or '(see expectations)'}\n"
        f"Subject focus: {ctx.focus}\n\nExpected content (Erwartungshorizont):\n{listing}\n\n"
        "Check the pupil's answer to THIS part against EACH expectation, in this order:\n"
        "- quote: the pupil's words that show it, copied EXACTLY (empty if missing)"
        + (" – or, for something drawn or filled in, a [Foto: …] description" if images else "") + ";\n"
        f"- note: a very short reason in {LANG_NAME.get(feedback_lang, 'German')} – what is there and what is not;\n"
        "- status: 'full' if clearly fulfilled (equivalent wording counts – judge meaning, not exact words), "
        "'partial' if touched on but incomplete or imprecise, 'missing' if absent or wrong, 'na' (not applicable) "
        "ONLY if the expectation belongs to a different variant than the one this pupil worked on (e.g. the "
        "solution for another place, source or choice task) – never 'na' just because something is missing;\n"
        "- points: the points of this line the answer earns, out of the points in [brackets] after each expectation "
        "(those count, also where the line states other points). Full = all of them, "
        "missing or na = 0. For 'partial' weigh them from your note: how much of the expectation is there (more than 0, "
        "less than the line's points, halves allowed).\n"
        "Base the points first on your notes, then on the expectations, then on your own thinking.\n"
        "Then: extra = notable correct content beyond the list (or empty), points_reason = ONE sentence in "
        f"{LANG_NAME.get(feedback_lang, 'German')} for the teacher: why these points, from your notes, "
        "comment = 2–3 sentences of feedback for the pupil.\nBe consistent: the same content must get the same status for every pupil."
        + _enclosed(ctx, _curriculum_for_feedback(list(ctx.refs)) + _levels_block(ctx.levels, False))
    )
    # a task the teacher marked 'gründlich' thinks at high (#163)
    res = _ask(model, part, ctx, prompt, CHECK_SCHEMA, "thorough" if part.get("thorough") else "checklist", **kw)
    by_n, twice = {}, False
    for it in res.get("items") or []:
        if isinstance(it, dict) and it.get("status") in ("full", "partial", "missing", "na"):
            twice |= it.get("n") in by_n and by_n[it["n"]]["status"] != it["status"]
            by_n[it.get("n")] = it
    if twice or any(i not in by_n for i in range(1, len(items) + 1)):
        # an expectation nobody judged is not a missing one – no half checklist that would be counted as one later
        return _incomplete(part, feedback_lang, mode="checklist", checks=[], extra="")
    checks = []
    for i, text in enumerate(items, 1):
        r = by_n[i]
        st = r["status"]
        q = (r.get("quote") or "").strip()
        if st != "missing" and q and not (images and _visual(q)) and not documents.quote_in_text(ctx.text, q, min_len=4):
            ollama.notice("nt_quote_dropped", part=part["id"], q=q[:120])
            q = ""  # quote not found in the pupil's text → don't show an invented quote (photo descriptions stay)
        if st in ("full", "partial") and q and _only_heading(q, text, part):
            # the "evidence" is just the printed term/heading (e.g. "Mitose:") – nothing was written under it
            ollama.notice("nt_heading_only", part=part["id"], q=q[:60])
            st, q = "missing", ""
            r = dict(r, note=("Keine Antwort – nur die Überschrift." if feedback_lang == "de" else "No answer – only the heading."))
        check = {"expectation": text, "status": st, "ai_status": st, "quote": q, "note": (r.get("note") or "").strip()}
        p = r.get("points")
        if st == "partial" and isinstance(p, (int, float)) and 0 < p < worth[i - 1]:
            check["share"] = round(float(p) / worth[i - 1], 4)  # the AI's weighing; the task's total is rounded
        checks.append(check)
    # expectations of another variant (other place / source / choice task) do not count for this pupil
    applicable = [c for c in checks if c["status"] != "na"]
    if not applicable:  # nothing in the scheme fits this pupil's variant – the teacher decides, no invented 0
        ollama.notice("nt_all_na", part=part["id"])
        note = "Keine Erwartung passt zu dieser Variante – bitte selbst bewerten." if feedback_lang == "de" else \
            "No expectation fits this variant – please assess it yourself."
        return {"ai_points": None, "points": None, "mode": "checklist", "checks": checks, "extra": "", "positives": [],
                "negatives": [], "evidence": [], "comment": note, "ai_comment": note}
    pts = checklist_points(part, applicable)
    off = points_mismatch(part, items)
    if off is not None:  # the scheme's points per line and the task's maximum differ: scaled, and the teacher knows
        ollama.notice("nt_points_scaled", part=part["id"], sum=off, max=part["max"])
    positives, negatives = check_lists(applicable, (res.get("extra") or "").strip())
    return {
        "ai_points": pts, "points": pts, "mode": "checklist", "checks": checks,
        "extra": (res.get("extra") or "").strip(), "points_reason": (res.get("points_reason") or "").strip(),
        "positives": positives, "negatives": negatives,
        "evidence": [c["quote"] for c in checks if c["quote"]][:4],
        "comment": (res.get("comment") or "").strip(), "ai_comment": (res.get("comment") or "").strip(),
    }


_POINTS_LAST = ("- points_reason: ONE sentence for the teacher: why these points – built first on your strengths and "
                "weaknesses above, then on the expectations, then on your own thinking,\n")


def _number(x) -> float | None:
    """The AI's number, or None if it gave none – never a 0 that nobody meant (#27)."""
    if isinstance(x, bool):
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _points(res: dict, part: dict) -> float | None:
    """The points the AI proposes; points the task cannot have (400 of 4, -5) are no proposal."""
    x = _number(res.get("points"))
    return x if x is not None and 0 <= x <= float(part["max"]) else None


def _said(res: dict) -> dict:
    """What the AI did say about an open question, although it gave no usable points."""
    text = (res.get("comment") or "").strip()
    return {"positives": [s.strip() for s in res.get("positives") or [] if isinstance(s, str) and s.strip()][:6],
            "negatives": [s.strip() for s in res.get("negatives") or [] if isinstance(s, str) and s.strip()][:5],
            "comment": text, "ai_comment": text}


def _incomplete(part: dict, feedback_lang: str, outside: float | None = None, **result) -> dict:
    """The AI left out what the points rest on, or named points the task cannot have (outside, #269): none are
    proposed, the teacher is told and decides (#27)."""
    if outside is None:
        ollama.notice("nt_incomplete", part=part["id"])
        why = "Die Antwort der KI war unvollständig – keine Punkte vorgeschlagen." if feedback_lang == "de" else \
            "The AI's answer was incomplete – no points proposed."
    else:
        n, top = _num(outside), _num(float(part["max"]))
        ollama.notice("nt_points_outside", part=part["id"], n=n, max=top)
        why = f"Die KI nannte {n} Punkte, möglich sind 0 bis {top} – keine Punkte vorgeschlagen." if feedback_lang == "de" else \
            f"The AI named {n} points, possible are 0 to {top} – no points proposed."
    return {"positives": [], "negatives": [], "evidence": [], "comment": "", "ai_comment": ""} | result | {
        "ai_points": None, "points": None, "points_reason": why, "incomplete": True}


def _no_points(res: dict, part: dict, feedback_lang: str, **result) -> dict:
    """No points the task can have: the AI named none, or some outside its range – said as what it is (#269)."""
    return _incomplete(part, feedback_lang, _number(res.get("points")), **result, **_said(res))


def _without_points(part: dict, feedback_lang: str, r: dict) -> dict:
    """The task has no maximum: what the AI found stays, its points mean nothing. Once the teacher enters a maximum,
    the ticks give the points (apply_maximum)."""
    ollama.notice("nt_no_maximum", part=part["id"])
    if r.get("incomplete"):
        return r
    why = "Für diese Aufgabe sind keine Höchstpunkte eingetragen – keine Punkte vorgeschlagen." if feedback_lang == "de" else \
        "This task has no maximum points – no points proposed."
    return r | {"ai_points": None, "points": None, "points_reason": why}


def _num(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _assess_holistic(model: str, part: dict, ctx: Context, scheme_missed: bool = False, **kw) -> dict:
    curr = "\n".join(f"- {r.get('code', '')} {r['title']}" for r in ctx.refs) or "(none selected)"
    missed = ("\nThe marking scheme above does NOT fit this pupil's answer (e.g. another variant or choice). Judge it "
              "by the curriculum competences, the attainment descriptors and the teacher's own guidance instead, and "
              "say so in the comment.\n" if scheme_missed else "")
    ai = ctx.shown(part)
    prompt = (
        f"Part {part['id']} – {ai.get('title', '')}\nTask: {ai.get('task') or '(see expectations)'}\n"
        f"Maximum: {part['max']} {part.get('unit', 'BE')}\n\nExpectations (Erwartungshorizont):\n"
        f"{ai.get('expectations') or '(none given – judge by the task)'}\n\n"
        f"Subject focus: {ctx.focus}\nCurriculum competences addressed (they decide where the expectations do not):\n{curr}\n"
        + missed + _levels_block(ctx.levels, True).lstrip("\n") + "\n\n"
        "Assess ONLY this part of the pupil's answer below. Give, in this order:\n"
        "- positives: 2–5 short points that are fulfilled (each starting without a symbol),\n"
        "- negatives: 1–4 short points that are missing or wrong,\n"
        "- evidence: 2–4 short quotes copied exactly from the pupil's text that support your judgement,\n"
        + _POINTS_LAST + f"- points: a fair proposal between 0 and {part['max']} (halves allowed),\n"
        "- comment: 2–3 sentences of feedback for the pupil." + _enclosed(ctx)
    )
    res = _ask(model, part, ctx, prompt, PART_SCHEMA, "curriculum" if scheme_missed else "open", **kw)
    given = _points(res, part)
    if given is None:
        return _no_points(res, part, ctx.feedback_lang)
    pts = min(float(part["max"]), half_up(given))
    return {
        "ai_points": pts, "points": pts, "points_reason": (res.get("points_reason") or "").strip(),
        "positives": [s.strip() for s in res.get("positives", []) if s.strip()][:6],
        "negatives": [s.strip() for s in res.get("negatives", []) if s.strip()][:5],
        "evidence": [q.strip() for q in res.get("evidence", []) if (ctx.images and _visual(q.strip())) or documents.quote_in_text(ctx.text, q)][:4],
        "comment": (res.get("comment") or "").strip(), "ai_comment": (res.get("comment") or "").strip(),
    }


def grid_levels_text(part: dict) -> str:
    return "\n".join(f"{pts}: {text}" for pts, text in part.get("levels") or [])


def assess_grid_criterion(model: str, part: dict, task: str, ctx: Context, **kw) -> dict:
    """One criterion of an official grid (#44, e.g. Language 2: Content 10, Organisation 8, Accuracy 8, Style 4):
    judged on the WHOLE text by its level descriptors – the level that fits best gives the points (whole points)."""
    curr = "\n".join(f"- {r.get('code', '')} {r['title']}" for r in ctx.refs) or "(none selected)"
    prompt = (
        f"OFFICIAL ASSESSMENT GRID – criterion '{part.get('title', '')}' ({part.get('aspects', '')})\n"
        f"Task of the whole work: {privacy.mask_text(task, ctx.names) or '(not given – judge the text as a piece of written production)'}\n"
        f"Maximum: {part['max']} points, whole points only.\n\nLevels (points: descriptor):\n{grid_levels_text(part)}\n\n"
        f"Subject focus: {ctx.focus}\nCurriculum competences addressed:\n{curr}\n\n"
        "Judge the WHOLE text for this criterion only. Choose the level whose descriptor fits best and give, in this "
        "order:\n"
        "- positives: 2–5 short points that are fulfilled (each starting without a symbol),\n"
        "- negatives: 1–4 short points that are missing or wrong,\n"
        "- evidence: 2–4 short quotes copied exactly from the pupil's text that support your judgement,\n"
        + _POINTS_LAST.replace("the expectations", "the level descriptors")
        + f"- points: within that level's range, between 0 and {part['max']},\n"
        "- comment: 2–3 sentences of feedback for the pupil on this criterion." + _enclosed(ctx)
    )
    res = _ask(model, part, ctx, prompt, PART_SCHEMA, "grid", **kw)
    given = _points(res, part)
    if given is None:
        return _no_points(res, part, ctx.feedback_lang, mode="grid")
    pts = min(float(part["max"]), float(math.floor(given + 0.5)))
    return {
        "ai_points": pts, "points": pts, "mode": "grid", "points_reason": (res.get("points_reason") or "").strip(),
        "positives": [s.strip() for s in res.get("positives", []) if s.strip()][:6],
        "negatives": [s.strip() for s in res.get("negatives", []) if s.strip()][:5],
        "evidence": [q.strip() for q in res.get("evidence", []) if (ctx.images and _visual(q.strip())) or documents.quote_in_text(ctx.text, q)][:4],
        "comment": (res.get("comment") or "").strip(), "ai_comment": (res.get("comment") or "").strip(),
    }


# --------------------------------------------------------------------------- scored language (English)

LANGSCORE_SCHEMA = {
    "type": "object",
    "properties": {"categories": {"type": "array", "items": {"type": "object", "properties": {
        "id": {"type": "string"}, "grade": {"type": "number"}, "comment": {"type": "string"}},
        "required": ["id", "grade", "comment"]}}},
    "required": ["categories"],
}


def assess_language_scored(model: str, block: dict, transcript: str, errors: list[dict], image_b64: str | None,
                           scale_hint: str, worst: float, best: float, feedback_lang: str, address: str, rules: str = "",
                           year: str = "", labels: list[str] | None = None, **kw) -> dict:
    """labels: the class's own grades (Noten 1–6, A–FX, best first) – then each category gets one of them (#44)."""
    cats = "\n".join(f"- {p['id']}: {p['title']} ({p.get('hint', '')})" for p in block["parts"])
    err = "\n".join(f"- [{e['mark']}] {e['quote']} → {e['correction']}" for e in errors[:80]) or "(none found)"
    prompt = (
        f"Assess the LANGUAGE of this pupil's text in these categories:\n{cats}\n\n" +
        (f"Grade each with one of these grades: {', '.join(labels)} ({labels[0]} = best, {labels[-1]} = worst). "
         if labels else f"Grade each on this scale: {scale_hint} ({worst:g} = worst, {best:g} = best). ") +
        "Consider range AND "
        f"accuracy, relative to what can be expected in this year group ({year or 'unknown'}). Errors already found:\n" + err +
        "\n\nFor each category give id, grade and a 1–2 sentence comment for the pupil.\n\n--- TEXT ---\n" + transcript
    )
    msg = {"role": "user", "content": prompt}
    if image_b64:
        msg["images"] = [image_b64]
    schema = LANGSCORE_SCHEMA
    if labels:
        schema = json.loads(json.dumps(LANGSCORE_SCHEMA))
        schema["properties"]["categories"]["items"]["properties"]["grade"] = {"type": "string", "enum": list(labels)}
    res = ollama.chat_json(model, [{"role": "system", "content": _sys(feedback_lang, address, rules)}, msg],
                           schema, think=plan.think("language"), part=(block.get("name") or {}).get(feedback_lang) or "Language", **kw)
    by_id = {c.get("id"): c for c in res.get("categories") or [] if isinstance(c, dict)}
    out = {}
    for p in block["parts"]:
        c = by_id.get(p["id"], {})
        if (c.get("grade") if labels else _number(c.get("grade"))) is None:  # left out: open, never the worst grade (#27)
            ollama.notice("nt_incomplete", part=p["title"])
            out[p["id"]] = {"ai_grade": None, "grade": None, "comment": (c.get("comment") or "").strip()}
            continue
        if labels:  # a grade that is none of the scale's stays open for the teacher – never guessed
            g = c.get("grade") if c.get("grade") in labels else None
            out[p["id"]] = {"ai_grade": g, "grade": g, "comment": (c.get("comment") or "").strip()}
            continue
        lo, hi = sorted((worst, best))
        g = max(lo, min(hi, round(_number(c["grade"]))))
        out[p["id"]] = {"ai_grade": g, "grade": g, "comment": (c.get("comment") or "").strip()}
    return out


# --------------------------------------------------------------------------- overall feedback

OVERALL_SCHEMA = {
    "type": "object",
    "properties": {
        "overall": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "development": {"type": "array", "items": {"type": "string"}},
        "language": {"type": "object", "additionalProperties": {"type": "string"}},
    },
    "required": ["overall", "strengths", "development", "language"],
}


def overall_feedback(model: str, transcript: str, parts_result: dict, errors: list[dict], template: dict,
                     feedback_lang: str, address: str, rules: str = "", first_note: str = "",
                     blocks: list[str] | tuple = (), refs: list[dict] | tuple = (), material: str = "", levels: str = "",
                     **kw) -> dict:
    """blocks: further building blocks the teacher chose for the sheet (feedback_blocks) – written in the same call."""
    from . import feedback_blocks
    lang_cats = [] if template.get("language", {}).get("mark_errors") is False else (template.get("language", {}).get("categories") or [])
    tasks = {p["id"]: p for b in template.get("blocks", []) if b.get("kind") == "parts" for p in b["parts"]}
    summary = json.dumps({k: {"task": (tasks.get(k) or {}).get("task", ""),
                              "expectations": " ".join(((tasks.get(k) or {}).get("expectations") or "").split())[:600],
                              **({"judged_by": "curriculum (the marking scheme did not fit)"} if v.get("judged_by") else {}),
                              "points": f"{v.get('points')} of {(tasks.get(k) or {}).get('max', '?')}",
                              "positives": v.get("positives", []), "negatives": v.get("negatives", [])}
                          for k, v in parts_result.items()}, ensure_ascii=False)
    err_counts = {}
    for e in errors:
        err_counts[e["mark"]] = err_counts.get(e["mark"], 0) + 1
    cats = ", ".join(f"{c['id']} ({c['en']})" for c in lang_cats) or "none"
    prompt = (
        "Write the summary feedback for this pupil's test.\n"
        + (guidance(template).strip() + "\n" if guidance(template) else "")
        + (f"The teacher's first impression of THIS pupil's work (use it for focus and tone, do not quote it): {first_note}\n"
           if first_note else "")
        + f"Results per part: {summary}\nLanguage errors by type: {err_counts}\n\n"
        "- overall: 3–5 sentences, encouraging but honest, referring to the parts (e.g. 'In Aufgabe 1 …').\n"
        "- strengths: 2–4 short points.\n- development: 2–4 short, concrete next steps.\n"
        f"- language: one short assessment (1–2 sentences) for each of these categories: {cats}. "
        "Use the category ids as keys.\n" + feedback_blocks.prompt_lines(list(blocks), feedback_lang)
        + _curriculum_for_feedback(list(refs)) + _levels_block(levels, False) + _material_block(material[:3000])
        + "\n--- PUPIL'S TEXT ---\n" + transcript
    )
    schema = OVERALL_SCHEMA
    if blocks:
        schema = {**OVERALL_SCHEMA, "properties": {**OVERALL_SCHEMA["properties"], **feedback_blocks.schema_props(list(blocks))}}
    res = ollama.chat_json(model, [{"role": "system", "content": _sys(feedback_lang, address, rules)},
                                   {"role": "user", "content": prompt}], schema, **kw)
    overall = (res.get("overall") or "").strip()
    return {
        "ai": {"overall": overall},
        "overall": (res.get("overall") or "").strip(),
        "strengths": [s.strip() for s in res.get("strengths", []) if s.strip()][:5],
        "development": [s.strip() for s in res.get("development", []) if s.strip()][:5],
        "language": {c["id"]: (res.get("language", {}).get(c["id"]) or "").strip() for c in lang_cats},
        **feedback_blocks.parse(res, list(blocks)),
    }


# --------------------------------------------------------------------------- teacher's first impression vs. PenPal

DEV_SCHEMA = {"type": "object", "properties": {
    "summary": {"type": "string"},
    "points": {"type": "array", "items": {"type": "string"}}}, "required": ["summary", "points"]}


def explain_deviation(model: str, first: dict, ai_label: str | None, gap: int | None, parts_result: dict,
                      template: dict, lang: str, **kw) -> dict:
    """The teacher judged first; PenPal explains where its checklist result differs (or agrees) – for the
    teacher, not the pupil. It never proposes a grade of its own: the teacher decides."""
    parts = {p["id"]: p for b in template["blocks"] if b["kind"] == "parts" for p in b["parts"]}
    lines = []
    for pid, r in parts_result.items():
        p = parts.get(pid, {})
        miss = [c["expectation"] for c in r.get("checks") or [] if c["status"] == "missing"]
        part = [c["expectation"] for c in r.get("checks") or [] if c["status"] == "partial"]
        lines.append(f"{pid} {p.get('title', '')}: {r.get('points')}/{p.get('max')} – "
                     f"missing: {miss or '-'}; partly: {part or '-'}; positives: {r.get('positives') or '-'}")
    direction = ("the checklist comes out LOWER than the teacher" if gap and gap > 0 else
                 "the checklist comes out HIGHER than the teacher" if gap and gap < 0 else
                 "the checklist matches the teacher's grade" if gap == 0 else "no grade given by the teacher")
    prompt = (
        "The teacher first judged this pupil's work on their own. Then PenPal checked it against the marking scheme.\n"
        f"Teacher's first impression – grade: {first.get('grade') or '(none)'}; notes: {first.get('note') or '(none)'}\n"
        f"Checklist result: {ai_label or '(incomplete)'} ({direction}).\nPer part:\n" + "\n".join(lines) + "\n\n"
        "Write for the TEACHER, in " + LANG_NAME.get(lang, "English")
        + (" (address the teacher informally with 'du', never 'Sie')" if lang == "de" else "") + ":\n"
        "- summary: one sentence – where the checklist differs from the teacher's impression, or that it agrees.\n"
        "- points: 1–4 short, concrete reasons, each naming the part and the expectation (e.g. 'A2: comparison of "
        "the two climates missing'). Where the teacher's notes mention something, say whether the checklist confirms it.\n"
        "Never suggest which grade is right and never argue the teacher out of their view – the teacher decides; "
        "you only make the differences visible. Never use the pupil's name."
    )
    res = ollama.chat_json(model, [{"role": "system", "content": "You help a teacher compare their own judgement "
                                    "with a marking-scheme checklist. Be brief, factual and neutral."},
                                   {"role": "user", "content": prompt}], DEV_SCHEMA, **kw)
    return {"summary": (res.get("summary") or "").strip(),
            "points": [x.strip() for x in res.get("points") or [] if x.strip()][:4]}


# --------------------------------------------------------------------------- consistency across pupils

CONS_SCHEMA = {"type": "object", "properties": {"flags": {"type": "array", "items": {"type": "object", "properties": {
    "a": {"type": "integer"}, "b": {"type": "integer"}, "reason": {"type": "string"},
    "favor": {"type": "string"}, "against": {"type": "string"}, "middle": {"type": "string"},
    "recommend": {"type": "string", "enum": ["favor", "against", "middle"]}},
    "required": ["a", "b", "reason", "favor", "against", "middle", "recommend"]}}}, "required": ["flags"]}


def consistency(model: str, expectation: str, entries: list[dict], lang: str, **kw) -> list[dict]:
    """entries: [{"n": 1, "status": "full", "quote": "..."}] – same expectation, different pupils.
    Returns pairs where equivalent content got a different status (for the teacher to look at)."""
    rated = [e for e in entries if e.get("quote") or e["status"] != "missing"]
    if len(rated) < 2 or len({e["status"] for e in entries}) < 2:
        return []
    listing = "\n".join(f"{e['n']}. [{e['status']}] {e.get('quote') or '(nothing found)'}{_reasoned(e)}" for e in entries)
    prompt = (
        f"Expectation in a marking scheme: {expectation}\n\nFor each pupil (number), the status a marker gave "
        "(full / partial / missing), the pupil's relevant words, the reason and who judged:\n" + listing + "\n\n"
        "Find pairs of pupils whose answers are essentially EQUIVALENT for this expectation but received a "
        "DIFFERENT status. Only clear cases; where the reasons name a real difference, there is none. For each: a, b (pupil "
        "numbers), a one-sentence reason (call them A and B, not by number), and three ways to "
        "resolve it, each ONE short sentence on why a teacher might choose it: favor = credit both (the higher status), "
        "against = credit neither (the lower status), middle = partial credit for both; recommend = the way you find "
        f"most defensible for this expectation. All text in {LANG_NAME.get(lang, 'German')}. If everything is "
        "consistent, return an empty list."
    )
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], CONS_SCHEMA, options={"temperature": 0}, think="medium", **kw)
    status = {e["n"]: e["status"] for e in entries}  # the same judgement twice is no contradiction, whatever the AI says (#237)
    return [f for f in res.get("flags", []) if f.get("a") in status and f.get("b") in status and status[f["a"]] != status[f["b"]]][:6]


def _reasoned(e: dict) -> str:
    return (f" – reason: {e['note']}" if e.get("note") else "") + (f" ({e['by']})" if e.get("by") else "")


UNEQUAL_SCHEMA = {"type": "object", "properties": {"flags": {"type": "array", "items": {"type": "object", "properties": {
    "a": {"type": "integer"}, "b": {"type": "integer"}, "reason": {"type": "string"}},
    "required": ["a", "b", "reason"]}}}, "required": ["flags"]}


def unequal_points(model: str, task: dict, entries: list[dict], lang: str, **kw) -> list[dict]:
    """A task without a checklist: pairs with an equivalent performance and different points (#230).
    entries: [{"n": 1, "points": 5, "max": 10, "note": what the judgement says, "by": who judged}]"""
    listing = "\n".join(f"{e['n']}. [{_num(e['points'])} of {_num(e['max'] or 0)}]{_reasoned(e)}" for e in entries)
    prompt = (
        f"Task: {task.get('title', '')} – {task.get('task') or '(no wording)'}\nExpectations: {task.get('expectations') or '(none)'}\n\n"
        "For each pupil (number), the points given and the reason for them (✓ strengths, ✗ weaknesses, comment), and who judged:\n"
        + listing + "\n\nFind pairs whose performance is described as essentially EQUIVALENT but who got clearly DIFFERENT points. "
        "Only clear cases; where the reasons name a real difference, there is none. For each: a, b (pupil numbers) and a "
        f"one-sentence reason (call them A and B, not by number), in {LANG_NAME.get(lang, 'German')}. If everything is consistent, return an empty list."
    )
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], UNEQUAL_SCHEMA, options={"temperature": 0}, think="medium", **kw)
    points = {e["n"]: e["points"] for e in entries}
    return [f for f in res.get("flags") or [] if f.get("a") in points and f.get("b") in points and points[f["a"]] != points[f["b"]]][:6]


CONTRA_SCHEMA = {"type": "object", "properties": {"flags": {"type": "array", "items": {"type": "object", "properties": {
    "n": {"type": "integer"}, "reason": {"type": "string"}}, "required": ["n", "reason"]}}}, "required": ["flags"]}


def contradictions(model: str, entries: list[dict], lang: str, **kw) -> list[dict]:
    """Judgements whose own reason says something else (#230) – [{n: place in entries from 1, reason}]."""
    listing = "\n".join(
        f"{n}. " + (f"[{e['status']}] {e['expectation'][:200]}" if e.get("status") else f"[{_num(e['points'])} of {_num(e['max'] or 0)} points]")
        + (f" | pupil: {e['quote']}" if e.get("quote") else "") + f" | reason: {e['note']}" for n, e in enumerate(entries, 1))
    prompt = (
        "Judgements of pupils' answers, each with the reason that was noted for it (full / partial / missing = how far the "
        "expectation is fulfilled):\n" + listing + "\n\nWhich judgements CONTRADICT their own reason – e.g. 'missing' although the "
        "reason says it is there, 'full' although the reason names something essential as missing, hardly any points although "
        "the reason only praises? Only clear contradictions, no matters of taste. For each: n (its number) and a one-sentence "
        f"reason in {LANG_NAME.get(lang, 'German')} (do not mention the number). If there is none, return an empty list."
    )
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], CONTRA_SCHEMA, options={"temperature": 0}, think="medium", **kw)
    found = {f["n"]: f for f in res.get("flags") or [] if isinstance(f.get("n"), int) and 1 <= f["n"] <= len(entries)}
    return list(found.values())[:8]


# --------------------------------------------------------------------------- quote check against the task material

def check_quotes(transcript: str, material: str) -> list[dict]:
    """Every quotation in the pupil's text (in quotation marks, ≥ 3 words) – is it really in the material?"""
    if not material.strip():
        return []
    found = re.findall(r'[„"“»‚]([^„"“”»«‚‘]{12,240})[“"”«‘]', transcript or "")
    out = []
    for q in found:
        q = q.strip(" .,;:")
        if len(q.split()) < 3:
            continue
        ok = documents.quote_in_text(material, q, min_len=10)
        out.append({"quote": q, "found": ok})
    return out[:20]


# --------------------------------------------------------------------------- what an assessment was based on

# points a teacher wrote at an expectation: '(2 P)', '[1 Punkt]', '(3 BE)', '(1 mark)', or '… 2 BE' at the end
_LINE_POINTS = re.compile(r"[(\[]\s*(\d+(?:[.,]\d+)?)\s*(?:P|BE|VP|Pkt|Punkte?|marks?|pts?|points?)\.?\s*[)\]]"
                          r"|\b(\d+(?:[.,]\d+)?)\s*BE\s*\.?\s*$", re.I)  # not '… nennt 3 Punkte' (aspects, not marks)


def expectation_points(expectation: str) -> float | None:
    """The points the marking scheme gives this expectation, or None if it states none."""
    m = _LINE_POINTS.search(expectation or "")
    return float((m.group(1) or m.group(2)).replace(",", ".")) if m else None


HALF = "½ "  # begins a line of the second list that is partly met: printed with this mark instead of ✗ (#303)


def check_lists(checks: list[dict], extra: str | None) -> tuple[list[str], list[str]]:
    """The sheet's two lists: what is met – and what is partly met (once, with ½ and what is missing) or missing."""
    partly = [HALF + c["expectation"] + (f" – {c['note']}" if c.get("note") else "") for c in checks if c["status"] == "partial"]
    return ([c["expectation"] for c in checks if c["status"] == "full"] + ([extra] if extra else []),
            partly + [c["expectation"] for c in checks if c["status"] == "missing"])


def marked(r: dict) -> list[tuple[str, list[str]]]:
    """What stands in the lists, by the mark it is shown with; empty ones left out."""
    neg = r.get("negatives") or []
    found = (("✓", list(r.get("positives") or [])), (HALF.strip(), [n.removeprefix(HALF) for n in neg if n.startswith(HALF)]),
             ("✗", [n for n in neg if not n.startswith(HALF)]))
    return [(sign, items) for sign, items in found if items]


def checklist_points(part: dict, checks: list[dict]) -> float:
    """Points of a ticked-off checklist (ADR 0005, #156). An expectation with its own points ('(3 P)') weighs them;
    lines without points share what is left of the maximum equally (all lines the same if none states points; none
    if the stated points already make the maximum); stated points that do not add up to the maximum are scaled to it
    (the teacher is told when the task is assessed, `points_mismatch`). Full = all points of the line, missing = none,
    partial = what the AI weighed from its note, else half (`_earned`, #173).
    Only the expectations that apply to this pupil's variant count ('na' is left out by the caller)."""
    weights = _line_weights(part, [c.get("expectation", "") for c in checks])
    total = sum(weights)
    got = sum(w * _earned(c) for w, c in zip(weights, checks))
    return half_up(float(part["max"]) * got / total)


def _line_weights(part: dict, expectations: list[str]) -> list[float]:
    """How much each line weighs: its stated points; lines without points share what the stated points leave of the
    maximum (all weigh the same if none states points)."""
    stated = [expectation_points(e) for e in expectations]
    given = sum(w for w in stated if w is not None)
    free = stated.count(None)
    if not given:
        share = 1.0  # no line states points: all weigh the same
    else:
        share = max(float(part["max"]) - given, 0.0) / free if free else 0.0  # what the stated points leave
    weights = [w if w is not None else share for w in stated]
    return weights if sum(weights) else [1.0] * len(expectations)  # only lines without points apply


def line_points(part: dict, expectations: list[str]) -> list[float]:
    """The points of each line in the task's points (scaled to its maximum) – what the AI weighs a partial answer in."""
    w = _line_weights(part, expectations)
    return [float(part["max"]) * x / sum(w) for x in w]


def _earned(check: dict) -> float:
    """Full = all of the line, missing = none, partial = what the AI weighed from its note (#173) – but only while the
    status is still the AI's own; a partial the teacher set counts half."""
    st = check["status"]
    if st == "full":
        return 1.0
    if st != "partial":
        return 0.0
    share = check.get("share")
    ok = check.get("ai_status") == "partial" and isinstance(share, (int, float)) and 0 < share < 1
    return float(share) if ok else 0.5


def points_mismatch(part: dict, items: list[str]) -> float | None:
    """The sum of the points written at the expectations, if it does not fit the task's maximum (more than the
    maximum, or every line has points and they add up to less) – else None."""
    stated = [expectation_points(i) for i in items]
    given = sum(w for w in stated if w is not None)
    if not given:
        return None
    mx = float(part.get("max") or 0)
    return given if given > mx or (None not in stated and given != mx) else None


def rederive(part: dict, r: dict) -> dict:
    """Points, ✓ and ✗ lists again from the checklist (after a status was changed)."""
    r = {k: v for k, v in r.items() if k != "typed"}
    app = [c for c in r.get("checks") or [] if c["status"] != "na"]
    if not app:  # nothing applies to this pupil's variant: no invented 0 – the teacher gives the points
        return dict(r, points=None, positives=[r["extra"]] if r.get("extra") else [], negatives=[])
    pts = checklist_points(part, app)
    pos, neg = check_lists(app, r.get("extra"))
    return dict(r, points=pts, positives=pos, negatives=neg)


def set_check_status(part: dict, r: dict, index: int, status: str) -> dict:
    """The teacher sets the status of one expectation (#186): a new assessment of the task with that status, its points
    and ✓/✗ lists derived again (rederive). The assessment passed in stays as it is."""
    if status not in ("full", "partial", "missing", "na"):
        raise ValueError(f"unknown status: {status}")
    checks = [dict(c) for c in r.get("checks") or []]
    checks[index]["status"] = status
    return rederive(part, dict(r, checks=checks))


def points_typed(part: dict, r: dict) -> bool:
    """The teacher typed the points ('typed', until a click on the checklist derives them again). Without the mark, from
    before #237: neither the AI's nor what the checklist gives with the teacher's ticks."""
    if r.get("typed"):
        return True
    app = [c for c in r.get("checks") or [] if c["status"] != "na"]
    return r.get("points") != r.get("ai_points") and r.get("points") != (checklist_points(part, app) if app else None)


def typed_points_replaced(part: dict, before: dict, after: dict) -> tuple[float, float] | None:
    """(typed, new) when the teacher had typed points of their own and deriving from the checklist replaced them – so
    they are told; None otherwise. The AI's own points are never 'typed', even if they were derived under an older
    maximum."""
    if before.get("points") is None or not points_typed(part, before) or after.get("points") == before.get("points"):
        return None
    return before["points"], after.get("points")


def points_if(part: dict, r: dict, expectation: str, status: str) -> float | None:
    """What the task would give if this expectation got `status` – the preview of a consistency decision."""
    checks = [dict(c, status=status) if c.get("expectation") == expectation else c for c in r.get("checks") or []]
    app = [c for c in checks if c["status"] != "na"]
    return checklist_points(part, app) if app else None


def apply_maximum(template: dict, assessment: dict) -> int:
    """New maximum points of a task need no AI: what the checklist gives is worked out anew, also with the teacher's
    ticks; points they typed stay, only capped (#237). Returns how many tasks changed."""
    basis, n = assessment.get("basis"), 0
    for b in template["blocks"] if basis else []:
        for p in b["parts"] if b["kind"] == "parts" else []:
            r, was = (assessment.get("parts") or {}).get(p["id"]), basis.get(p["id"] + "#max")
            if not r or was == p.get("max"):
                continue
            new = rescore(p, r)
            if points_typed(p | {"max": was or p["max"]}, r):
                new["points"] = r["points"] if r.get("points") is None else min(r["points"], p["max"])
            assessment["parts"][p["id"]] = new
            basis[p["id"] + "#max"] = p.get("max")
            n += 1
    return n


def follow_errors(template: dict, transcript: str, errors: list[dict], assessment: dict) -> None:
    """The teacher removed a language error: count anew, and the deduction too while it is still the proposal – the
    teacher's own stays (#237)."""
    assessment["error_stats"] = error_stats(transcript, errors)
    if assessment.get("deduction_ai") is not None and assessment.get("deduction") == assessment["deduction_ai"]:
        d = suggest_deduction(assessment["error_stats"], template.get("language", {}).get("max_deduction", 2))
        assessment.update(deduction_ai=d, deduction=d)


def basis(template: dict) -> dict:
    """Fingerprints of the criteria an assessment depends on: one for everything that concerns all parts
    (teacher's sentence, language, photos, criteria list, feedback language …) and one per part (task,
    expectations, criteria tags) plus its max points separately – so a change of points needs no AI."""
    import hashlib

    def h(x):
        return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    lang = template.get("language", {})
    out = {"_g": h([template.get("teacher_focus", ""), template.get("strictness"), template.get("tone"), lang.get("mark_errors", True), lang.get("influence"),
                    template.get("image_analysis", True), template.get("criteria") or [], template.get("feedback_lang"),
                    template.get("address")])}
    for b in template["blocks"]:
        if b["kind"] == "parts":
            for p in b["parts"]:  # a grid criterion depends on the task of the whole text and its levels (#44)
                out[p["id"]] = h([p.get("task", ""), " ".join((p.get("expectations") or "").split()), p.get("criteria") or []]
                                 + ([True] if p.get("thorough") else [])  # unmarked: same fingerprint as before (#163)
                                 + ([b.get("task", ""), p.get("levels")] if b.get("grid") else []))
                out[p["id"] + "#max"] = p.get("max")
    return out


def stale_parts(template: dict, assessment: dict) -> dict:
    """Compared with the criteria now: {'all': bool, 'parts': [ids needing the AI], 'points': [ids – max changed only]}.
    Assessments from before this check existed (no basis) count as up to date."""
    old = assessment.get("basis")
    if not old:
        return {"all": False, "parts": [], "points": []}
    new = basis(template)
    if old.get("_g") != new["_g"]:
        return {"all": True, "parts": [], "points": []}
    ids = [k for k in new if k != "_g" and not k.endswith("#max")]
    parts = [k for k in ids if old.get(k) != new[k]]
    points = [k for k in ids if k not in parts and old.get(k + "#max") != new[k + "#max"]]
    return {"all": False, "parts": parts, "points": points}


def rescore(part: dict, r: dict) -> dict:
    """New max points, same checklist: recompute the points without the AI."""
    checks = [c for c in r.get("checks") or [] if c["status"] != "na"]
    if not checks:  # marked freely, without a checklist: the points stay, capped at the new maximum (#40)
        capped = lambda v: None if v is None else min(v, part["max"])  # noqa: E731
        return dict(r, points=capped(r.get("points")), ai_points=capped(r.get("ai_points")))
    ai = [c for c in (dict(c, status=c.get("ai_status") or c["status"]) for c in r["checks"]) if c["status"] != "na"]
    return dict(r, points=checklist_points(part, checks), ai_points=checklist_points(part, ai) if ai else None)


# --------------------------------------------------------------------------- pictures and diagrams in the material

def describe_figure(model: str, image_b64: str, lang: str, **kw) -> str:
    """A picture from the task material or marking scheme (diagram, chart, map, photo, table, worksheet) in words –
    precise enough to check pupils' answers against it."""
    prompt = ("This picture comes from a teacher's task material or marking scheme. Make it usable for checking pupils' "
              "answers by someone who cannot see it. Copy every printed or handwritten text EXACTLY. For each diagram, "
              "chart, climate chart, map, table or photo: say what it is, its title, axes with units and scale, ALL "
              "readable values (e.g. temperature and precipitation for each month), legend, labels, places, and the key "
              f"facts it shows. Do not interpret beyond what is visible. Write in {LANG_NAME.get(lang, 'German')}, compact.")
    text, _ = ollama.chat(model, [{"role": "user", "content": prompt, "images": [image_b64]}],
                          options={"temperature": 0.1, "num_predict": 1500}, **kw)
    return " ".join(text.split())


# --------------------------------------------------------------------------- quickcheck: tasks from the pupils' sheets

TASKS_SCHEMA = {"type": "object", "properties": {"title": {"type": "string"}, "parts": {"type": "array", "items": {
    "type": "object", "properties": {"id": {"type": "string"}, "title": {"type": "string"}, "task": {"type": "string"},
                                     "max": {"type": "number"}}, "required": ["id", "title", "task"]}}},
    "required": ["title", "parts"]}


def infer_tasks(model: str, answers: list[str], image_b64: str | None, material: str, teacher_focus: str,
                lang: str, **kw) -> dict:
    """No tasks given (quickcheck): work out the test's structure from several pupils' answers and one photo of
    a sheet – the numbered tasks, their wording if printed, max points if printed (else a fair proposal)."""
    sample = "\n\n".join(f"--- PUPIL {i + 1} ---\n{t[:2500]}" for i, t in enumerate(answers[:3]))
    prompt = ("These are several pupils' answers to the SAME written test (and a photo of one sheet). Work out the "
              "structure of the test: the tasks as numbered on the sheet (ids A1, A2, … in that order), a short title "
              f"each (in {LANG_NAME.get(lang, 'German')}), the task wording if it is printed or obvious, and the maximum "
              "points if printed – otherwise propose points that reflect the demand (whole numbers). Also propose a short "
              "title for the whole test. Do not invent tasks the pupils did not answer.\n"
              + (f"The teacher says: {teacher_focus}\n" if teacher_focus else "")
              + (f"\nTASK MATERIAL:\n{material[:3000]}\n" if material.strip() else "") + "\n" + sample)
    msg = {"role": "user", "content": prompt}
    if image_b64:
        msg["images"] = [image_b64]
    res = ollama.chat_json(model, [msg], TASKS_SCHEMA, salvage=True, **kw)
    parts = [subjects.new_part(p.get("id") or f"A{i + 1}", (p.get("title") or "").strip(), max(1, round(float(p.get("max") or 10))),
                               (p.get("task") or "").strip())
             for i, p in enumerate(res.get("parts") or []) if (p.get("title") or p.get("task"))]
    return {"title": (res.get("title") or "").strip(), "parts": parts}


# --------------------------------------------------------------------------- reading errors fixed from the context

FIX_SCHEMA = {"type": "object", "properties": {"fixes": {"type": "array", "items": {"type": "object", "properties": {
    "wrong": {"type": "string"}, "right": {"type": "string"}, "why": {"type": "string"}},
    "required": ["wrong", "right", "why"]}}}, "required": ["fixes"]}


_PROTECTED = {"nicht", "kein", "keine", "keinen", "keinem", "keiner", "keines", "nichts", "nie", "niemals", "ja", "nein",
              "alle", "alles", "immer", "mehr", "weniger", "viel", "wenig", "hoch", "niedrig", "warm", "kalt", "nass",
              "trocken", "not", "no", "yes", "never", "all", "none", "more", "less", "always"}


def _same_words(wrong: str, right: str) -> bool:
    """Every word of the fix must still look like the word that was read ("Catanla"→"Catania", not "keine"→"alle",
    not "Ja"→"Nein"): a reading repair, never a change of what the pupil says. A rule, not left to the AI."""
    w, r = wrong.split(), right.split()
    if len(w) != len(r):
        return False
    for a, b in zip(w, r):
        x, y = a.lower().strip(".,;:!?()\"'„“"), b.lower().strip(".,;:!?()\"'„“")
        if x == y:
            continue
        if x in _PROTECTED or y in _PROTECTED or any(ch.isdigit() for ch in x + y):
            return False  # negations, yes/no, quantifiers and numbers carry the statement – never touched
        if difflib.SequenceMatcher(None, x, y).ratio() < 0.55:
            return False
    return True


def _looks_misread(wrong: str, right: str) -> bool:
    """A reading machine swaps letter shapes (l/i, g/q, rn/m, u/n) – it does not drop or double letters the way
    pupils do. So when the pupil's spelling counts, only same-length swaps (word by word) are accepted."""
    w, r = wrong.split(), right.split()
    return len(w) == len(r) and all(len(a) == len(b) or {a.count("rn") - b.count("rn"), b.count("m") - a.count("m")} == {1}
                                    for a, b in zip(w, r))


def context_fixes(model: str, text: str, image_b64: str | None, context: str, keep_pupil_errors: bool,
                  lang: str, **kw) -> list[dict]:
    """The reading machine sometimes misreads handwriting ("Catanla" for "Catania", "Niederschiag").
    With the task, the expected answer, the material and general knowledge the AI finds such misreadings
    and gives the word that is really written. If the pupil's own spelling counts, only clear misreadings
    are changed – the pupil's mistakes stay. Returns [{wrong, right, why}], each 'wrong' found in the text."""
    rule = ("The pupil's OWN mistakes must stay: only change a word if the photo clearly shows different letters "
            "than the transcription (a reading error), never correct the pupil's spelling or grammar. Missing, "
            "doubled or wrong-order letters (e.g. 'Somer') are typical PUPIL errors – keep them."
            if keep_pupil_errors else
            "Spelling is not assessed in this task: besides reading errors you may also restore the word the pupil "
            "obviously MEANT (e.g. a misspelt place name or technical term from the material) – but never add content, "
            "never change numbers or statements, never improve style.")
    prompt = (
        "Below is a machine transcription of a pupil's handwritten page (photo attached). The reading machine "
        "sometimes misreads handwriting. Use the CONTEXT (task, expected answer, task material, curriculum) and "
        "general subject knowledge – as far as the material supports it – to find words that were most likely "
        "MISREAD, and give the right reading.\n" + rule + "\n"
        "For each fix: wrong = the exact words as they appear in the transcription (1–4 words), right = the "
        f"replacement, why = a very short reason in {LANG_NAME.get(lang, 'German')} (e.g. 'Ortsname im Material'). "
        "Return an empty list if nothing is clearly misread. Do not touch names of pupils or teachers. NEVER change "
        "what the pupil states – a wrong answer stays wrong (e.g. 'keine' must not become 'alle', 'Ja' not 'Nein'); "
        "you only repair how a word was READ.\n\n"
        f"--- TRANSCRIPTION ---\n{text[:6000]}"
    )
    msg = {"role": "user", "content": prompt}
    if image_b64 and keep_pupil_errors:
        msg["images"] = [image_b64]
    res = ollama.chat_json(model, [{"role": "system", "content": f"CONTEXT of this assignment:\n{context[:7000]}"}, msg],
                           FIX_SCHEMA, salvage=True, options={"temperature": 0.1}, **kw)
    out, seen = [], set()
    for f in res.get("fixes", []):
        wrong, right = (f.get("wrong") or "").strip(), (f.get("right") or "").strip()
        if not wrong or not right or wrong == right or wrong in seen or wrong not in text:
            continue
        if len(right) > 3 * len(wrong) + 10 or any(ch.isdigit() for ch in wrong + right) and wrong.strip("0123456789.,") == right.strip("0123456789.,"):
            continue  # no added content, no changed numbers
        if not _same_words(wrong, right):
            ollama.notice("nt_fix_refused", wrong=wrong, right=right)
            continue  # only spelling-level repairs – never a different word, never a changed statement
        if keep_pupil_errors and not _looks_misread(wrong, right):
            ollama.notice("nt_fix_pupil", wrong=wrong, right=right)
            continue  # missing/doubled letters are the pupil's own mistakes – they stay when language counts
        seen.add(wrong)
        out.append({"wrong": wrong, "right": right, "why": (f.get("why") or "").strip(), "applied": True})
    return out[:30]


# --------------------------------------------------------------------------- draft marking scheme from the curriculum

SCHEME_SCHEMA = {"type": "object", "properties": {"parts": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "max": {"type": "number"},
    "expectations": {"type": "array", "items": {"type": "object", "properties": {
        "text": {"type": "string"}, "afb": {"type": "string", "enum": ["I", "II", "III"]},
        "ref": {"type": "integer"}}, "required": ["text", "afb"]}}},
    "required": ["id", "expectations"]}}}, "required": ["parts"]}


def _scheme_schema(criteria: list[dict]) -> dict:
    if not criteria:
        return SCHEME_SCHEMA
    import copy
    sch = copy.deepcopy(SCHEME_SCHEMA)
    item = sch["properties"]["parts"]["items"]["properties"]["expectations"]["items"]
    del item["properties"]["afb"]
    item["properties"]["crit"] = {"type": "string", "enum": [c["id"] for c in criteria]}
    item["required"] = ["text", "crit"]
    return sch


def draft_scheme(model: str, parts: list[dict], competences: list[dict], material: str, subject_focus: str,
                 year: str, lang: str, criteria: list[dict] | None = None, **kw) -> list[dict]:
    """A DRAFT Erwartungshorizont for each part, based on the task, the curriculum competences and the
    material. Curriculum references only by number from the given list (checked by the caller).
    With assessment criteria (European Schools AO1–AO4) each expectation is tagged with its criterion
    instead of an Anforderungsbereich, and each part gets the criteria it assesses."""
    tasks = "\n".join(f"{p['id']} ({p.get('max') or '?'} BE): {p.get('task') or '(no task text)'}" for p in parts)
    comps = "\n".join(f"{i}: {c.get('context') or (c.get('code', '') + ' ' + c['title']).strip()} – „{c['quote'][:160]}“"
                      for i, c in enumerate(competences[:40])) or "(no curriculum uploaded)"
    if criteria:
        levels = ("Each expectation: text (concise, in " + LANG_NAME.get(lang, 'German') + ", checkable in a pupil's "
                  "answer), crit = the assessment criterion it belongs to, one of:\n"
                  + "\n".join(f"  {c['id']} = {c['name']['en']} ({c['covers']['en']})" for c in criteria)
                  + "\n(knowing/naming/describing = 1, working with documents/explaining causes/applying = 2, "
                  "comparing/linking/judging/discussing = 3, structure and terminology = 4 – use 4 rarely)")
        who = "an experienced teacher at a European School writing the expected answer (marking scheme) for a written test"
    else:
        levels = ("Each expectation: text (concise, in " + LANG_NAME.get(lang, 'German') + ", checkable in a pupil's "
                  "answer), afb (I, II or III)")
        who = "an experienced teacher in Germany writing the expected answer (Erwartungshorizont) for a written test"
    prompt = (
        f"You are {who}.\n"
        f"Year group: {year or 'unknown'}. Subject focus: {subject_focus}\n\nTASKS:\n{tasks}\n\n"
        f"CURRICULUM COMPETENCES (numbered; refer to them only by number):\n{comps}\n"
        + (f"\nTASK MATERIAL (what the pupils work with):\n{material[:7000]}\n" if material.strip() else "")
        + "\nFor EACH task write 4–8 concrete expectations – what a good answer contains: content points from the "
        "material/topic (use the curriculum topic's contents where the task asks for them) and methodical requirements "
        "fitting the operator and the skills taught with the topic"
        + ("" if criteria else " (e.g. nennen/beschreiben = AFB I, erklären/analysieren = AFB II, "
           "beurteilen/bewerten/erörtern = AFB III)") + ". " + levels + ", ref = number of the "
        "curriculum competence it serves (omit if none fits – never invent). If a task has no points given, propose "
        "max points so that all tasks together are 100 BE, weighted by demand. Return the task ids unchanged."
    )
    res = ollama.chat_json(model, [{"role": "user", "content": prompt}], _scheme_schema(criteria or []),
                           options={"temperature": 0.3}, **kw)
    crit_code = {c["id"]: c["code"].get(lang) or c["code"]["en"] for c in criteria or []}
    out = []
    for p in res.get("parts", []):
        exps = []
        for e in p.get("expectations", []):
            ref = e.get("ref")
            c = competences[ref] if isinstance(ref, int) and 0 <= ref < min(len(competences), 40) else None  # only those shown
            short = c and (c["code"] or (c["title"] if len(c["title"]) <= 40 else c["title"][:40].rsplit(" ", 1)[0] + " …"))
            page = "S." if lang == "de" else "p."
            level = crit_code.get(e.get("crit"), "") if criteria else f"AFB {e.get('afb', 'II')}"
            tag = f" ({level}" + (f"; {short}, {page} {c['page']}" if c else "") + ")"
            exps.append("• " + e["text"].strip().rstrip(".") + tag)
        # the task counts for the criteria most of its expectations serve – not for every passing mention
        counts: dict[str, int] = {}
        for e in p.get("expectations", []):
            if e.get("crit") in crit_code:
                counts[e["crit"]] = counts.get(e["crit"], 0) + 1
        top = max(counts.values(), default=0)
        crits = sorted(c for c, n in counts.items() if n >= max(2, top / 2)) or \
            sorted(c for c, n in counts.items() if n == top)[:1]
        out.append({"id": p.get("id"), "max": p.get("max"), "expectations": "\n".join(exps), "criteria": crits,
                    "refs": sorted({e.get("ref") for e in p.get("expectations", []) if isinstance(e.get("ref"), int) and 0 <= e["ref"] < min(len(competences), 40)})})
    return out
