"""The AI as a chat partner – one conversation per submission, in its session, and one for the assignment (ADR 0017).

Context the model ALWAYS has: PenPal's ground rules, the teacher's learned rules, the subject profile
(focus, assessment criteria), the class and the assignment (tasks, points, expectations, curriculum
reference, where the work stands).

Things it can LOOK UP when needed – through a fixed list of tools that PenPal itself executes (the model
never touches files): search the curriculum, read the task material, look at one pupil's work, read the
help. Since 12 Nov 2026 it may also CHANGE an assessment when the teacher asks or corrects it (points, comment,
assess again) and note what it learned from the correction as a rule suggestion under "Learned" – every change is
listed in the chat and can be undone. Settings and the program code stay out of reach.
"""

import json
import re
import time

from collections.abc import Callable
from dataclasses import dataclass

from . import apphelp, assess, config, documents, edits, grading, learning, library, ollama, opinion, privacy, proposals, scales, session, subjects

MAX_TURNS = 16          # earlier turns stay saved, but only the last ones go into the context
MAX_TOOL_ROUNDS = 4
PHOTOS_AT_ONCE = 4      # pages in one request to the model that sees
MATERIAL_CAP = 20_000   # characters of task material per look-up (≈ 6 000 tokens of the small context, 16 384)
CHAR_BUDGET = ollama.CTX_SMALL * 3 - 8000  # all text of one request (≈ 3 characters a token), room left for the answer

TOOLS = [
    {"type": "function", "function": {
        "name": "search_curriculum",
        "description": "Search the class's curriculum (syllabus) for competences, topics, assessment criteria. Returns entries with the exact quote and page.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "words to look for"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "read_task_material",
        "description": "Read the task material the pupils worked with (sources, data, texts) and the uploaded marking-scheme file.",
        "parameters": {"type": "object", "properties": {"which": {"type": "string", "description": "file name or 'all'"}}, "required": []}}},
    {"type": "function", "function": {
        "name": "pupil_work",
        "description": "Look at one pupil's work in this assignment: transcribed text, points per part, comments, language errors, status.",
        "parameters": {"type": "object", "properties": {"pupil": {"type": "string", "description": "name or pseudonym (e.g. S-07)"}}, "required": ["pupil"]}}},
    {"type": "function", "function": {
        "name": "overview",
        "description": "Class overview for this assignment: grade distribution, average per part and criterion, expectations most often missed. "
                       "without_grade: works whose grade is held back until the teacher confirms them – not in the grade figures. "
                       "parts (average per task) count all points_n works, also those without a grade. "
                       "steps: of all submissions, how many the AI has assessed (ai) and the teacher has confirmed or graded "
                       "(teacher) – the window shows them as 'KI 2 ✓ · Lehrkraft 1 ✓'; confirmed counts only the confirmed "
                       "grades among those in the grade figures.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "look_at_photo",
        "description": "Hand a question about the ORIGINAL photo of a pupil's work to the vision model (it can see the pages; "
                       "you cannot). Use it for what the transcribed text cannot show: handwriting that may be misread, "
                       "drawings, diagrams, labels, crossings-out, layout. Returns the vision model's answer.",
        "parameters": {"type": "object", "properties": {
            "pupil": {"type": "string", "description": "name or pseudonym (e.g. S-07)"},
            "question": {"type": "string", "description": "what to look at, as a precise question"},
            "page": {"type": "integer", "description": "page number of this pupil's work (1 = first); leave out for all pages"}},
            "required": ["pupil", "question"]}}},
    {"type": "function", "function": {
        "name": "change_points",
        "description": "Propose new points for one task of one pupil (the teacher asked for it or corrected you). The teacher applies it with one click. Give the reason.",
        "parameters": {"type": "object", "properties": {
            "pupil": {"type": "string"}, "task": {"type": "string", "description": "task id, e.g. A3"},
            "points": {"type": "number"}, "reason": {"type": "string"}}, "required": ["pupil", "task", "points", "reason"]}}},
    {"type": "function", "function": {
        "name": "change_comment",
        "description": "Propose a new comment for one task of one pupil (the teacher applies it with one click).",
        "parameters": {"type": "object", "properties": {
            "pupil": {"type": "string"}, "task": {"type": "string"}, "comment": {"type": "string"}}, "required": ["pupil", "task", "comment"]}}},
    {"type": "function", "function": {
        "name": "assess_again",
        "description": "Propose to assess one pupil's work again (all tasks, or the listed ones), e.g. after the teacher explained "
                       "what counts. Runs in the background once the teacher applies it. All tasks: the teacher's own edits stay; "
                       "listed tasks are assessed anew, also where the teacher changed them.",
        "parameters": {"type": "object", "properties": {
            "pupil": {"type": "string"}, "tasks": {"type": "array", "items": {"type": "string"}}}, "required": ["pupil"]}}},
    {"type": "function", "function": {
        "name": "remember_rule",
        "description": "Write down a general rule that follows from the teacher's correction, as a suggestion under 'Learned' "
                       "(the teacher accepts it there). No pupil names.",
        "parameters": {"type": "object", "properties": {
            "rule": {"type": "string"}, "area": {"type": "string", "enum": ["reading", "marking", "feedback"]}},
            "required": ["rule", "area"]}}},
    {"type": "function", "function": {
        "name": "app_help",
        "description": "How PenPal works today: every section and function with its name in the window, privacy, learned rules, curricula. Read it before explaining where something is.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
]


# --------------------------------------------------------------------------- what the model always knows

def _pupils(cls: dict, private: bool) -> list[tuple[str, str, str]]:
    """(student id, name – only to recognise a pupil, never shown to the model, pseudonym). The model knows the
    pupils by pseudonym only, also with names visible (#34): the teacher's words are translated on the way."""
    ps = privacy.pseudonyms(cls)
    return [(s["id"], s["name"], privacy.label(ps.get(s["id"], 0))) for s in cls["students"]]


def _scale(cls: dict, a: dict) -> dict:
    return scales.for_class(cls, config.load().get("custom_scales"), a)  # the teacher's own scales too


@dataclass
class Live:
    """The present state, asked again whenever the assistant needs it (#195): while it answers, the teacher and the jobs
    go on working. load() → (assignment, class); jobs() → what runs and waits; busy(sid) → is this work being assessed?"""
    load: Callable
    jobs: Callable
    busy: Callable


STATUS = {"open": "not decided yet", "applied": "applied by the teacher", "discarded": "discarded by the teacher",
          "undone": "applied, then undone by the teacher"}


def _short(x) -> str:
    return "–" if x is None else f"{x:g}"  # 4.0 → 4


def _since(a: dict, cls: dict, sid: str = "") -> list[str]:
    """What became of the assistant's latest proposals, and what PenPal finished since its last answer."""
    said = [m for m in session.conversation(a, sid) if m.get("role") == "assistant" and not m.get("error")]
    if not said:
        return []
    knew = said[-1].get("read_at") or said[-1].get("at") or 0  # the state that answer was based on
    ps = privacy.pseudonyms(cls)
    out = ["What you said in earlier answers may be out of date: the state here and in the tools counts. Look a value up "
           "again before you name it."]
    props = [c for m in said for c in m.get("changes") or [] if c.get("kind") in ("points", "comment", "assess", *proposals.KINDS)][-8:]
    for c in props:
        what = f"{c['task']} points {_short(c.get('before'))} → {_short(c.get('after'))}" if c["kind"] == "points" else \
            f"{c['task']} new comment" if c["kind"] == "comment" else " ".join(["assess again", *(c.get("tasks") or [])]) if c["kind"] == "assess" else \
            f"{c['kind'].replace('_', ' ')}" + (f" „{c['before']}“ → „{c['after']}“" if c["kind"] == "text" else "")
        out.append(f"YOUR PROPOSAL {privacy.label(ps.get(c['sid'], 0)) if c['sid'] else 'for the class'} {what}: {STATUS[c.get('status') or 'applied']}")  # none: from before, applied at once
    for e in [e for e in a.get("ai_log") or [] if e["at"] > knew][-10:]:
        p = ", ".join(f"{k}={v}" for k, v in (e.get("p") or {}).items())
        out.append(f"FINISHED SINCE YOUR LAST ANSWER: {e['key'].split('_', 1)[-1].replace('_', ' ')}" + (f" ({p})" if p else ""))
    return out


APPLY = ("Apply", "Übernehmen")  # the button on a card, as the window names it (en, de)


def context(a: dict, cls: dict, lang: str, private: bool, tab: str = "", now: list[str] | None = None, sid: str = "") -> str:
    subj = subjects.SUBJECTS[cls["subject"]]
    tpl = a["template"]
    scale = _scale(cls, a) or {}
    parts = library.parts(tpl)
    crit = {c["id"]: c for c in tpl.get("criteria") or []}
    rules = "".join(learning.rules_text(area, cls["subject"]) for area in learning.AREAS).strip()
    lines = [
        "You are PenPal's assistant for ONE assignment of a teacher. Answer in "
        + ("German" if lang == "de" else "English") + ", short and practical"
        + (". Say 'du' to the teacher, never 'Sie', and 'die Lehrkraft', never 'der Lehrer'" if lang == "de" else "") + ". Describe what happens and what the teacher can do; "
        "do not speak of PenPal as a person.",
        "Ground rules: the teacher decides every mark – you only explain, suggest and look things up. Never invent "
        "curriculum content, quotes or pupils' answers: if you need them, use a tool; if you cannot find something, "
        "say so. Judge strictly by the marking scheme; every judgement needs its reason, taken from the pupil's words. Asked "
        "what is next or what is missing, answer from MISSING and NEXT STEP below. Asked where something is or how it works, answer only from HOW "
        "PENPAL WORKS below; what is not there you do not know – say so, never guess a button or a menu. "
        "When the teacher asks for a change or corrects your view of a pupil's work, propose it with the tools "
        "(change_points, change_comment, assess_again, and for the other steps read_page_again, read_class_again, give_page, "
        "correct_text, assess_class, check_consistency): each proposal appears as a card with old → new value and your "
        f"reason, and takes effect only when the teacher clicks '{APPLY[lang == 'de']}' on it – so never say it is changed already. If the correction shows a general rule (e.g. 'a definition without an example is only partly "
        "right'), also call remember_rule. Confirming, deleting, output and settings are the teacher's – never offer to do them: "
        "say in which section or menu they do it. "
        "All data stays on this computer. Pupils are known to you only by pseudonym (S-07); always refer to them so.",
        "",
        f"SUBJECT: {subj['name'].get(lang) or subj['name']['en']}. Focus: {tpl.get('focus', {}).get(lang) or subj['template']['focus'].get(lang, '')}"
        + assess.guidance(tpl),  # the teacher's own standard, strictness, tone – as in the assessment (#54)
    ]
    if crit:
        lines.append("Assessment criteria of the syllabus: " + "; ".join(
            f"{c['code'].get(lang) or c['code']['en']} {c['name'].get(lang) or c['name']['en']} ({c['covers'].get(lang) or c['covers']['en']})" for c in crit.values()))
        levels = subjects.descriptors_text(cls["subject"], list(crit.values()), lang)
        if levels:
            lines.append(f"OFFICIAL ATTAINMENT DESCRIPTORS (A best … FX). {assess.SHEET_WINS}:\n" + levels)
    lines += [
        f"CLASS: {cls['name']}, year {cls.get('year') or '?'}, pupils write in {subjects.text_language(cls)}, "
        f"grading scale: {(scale.get('name') or {}).get(lang) or (scale.get('name') or {}).get('en', cls['scale_id'])}, "
        f"{len(cls['students'])} pupils.",
        f"ASSIGNMENT: {a['title']} ({a.get('date') or 'no date'}). Language errors: "
        + ("not marked" if tpl.get("language", {}).get("mark_errors") is False else tpl.get("language", {}).get("influence", "comment"))
        + ". Drawings/diagrams assessed from photos: " + ("no" if tpl.get("image_analysis") is False else "for every part" if tpl.get("image_analysis") == "all"
                                                              else "only for parts where something is drawn or filled in") + ".",
        "TASKS:",
    ]
    for p in parts:
        cs = ", ".join((crit[c]["code"].get(lang) or crit[c]["code"]["en"]) for c in p.get("criteria") or [] if c in crit)
        lines.append(f"- {p['id']} {p.get('title', '')} ({p.get('max') or '?'} BE{', ' + cs if cs else ''}): {p.get('task') or '(no task wording)'}")
        if (p.get("expectations") or "").strip():
            lines.append("  Expectations (marking scheme): " + " ".join(p["expectations"].split()))  # whole (#54)
    refs = a.get("curriculum_refs") or []
    if refs:
        lines.append("CURRICULUM REFERENCE (checked by the teacher):")
        lines += [f"{assess.curriculum_line(r)} ({r.get('doc')}, p. {r.get('page')})" + (f": „{q}“" if (q := _quote(r, cls)) else "")
                  for r in refs[:10]]
    docs = [d.get("name") for d in a.get("content_docs", [])] + [m.get("name") for m in a.get("materials", [])]
    if docs:
        lines.append("FILES (read with read_task_material): " + "; ".join(x for x in docs if x))
    prog = library.progress(a)
    lines.append(f"STATE: {prog.get('photos', 0)} with photos, {prog.get('checked', 0)} texts checked, "
                 f"{sum(1 for s in a['submissions'].values() if s.get('assessment'))} assessed, {prog.get('confirmed', 0)} confirmed."
                 + (f" The teacher has the section '{apphelp.SECTIONS.get(lang, apphelp.SECTIONS['en']).get(tab, tab)}' open." if tab else ""))
    lines.append(apphelp.state(a, lang))
    lines.append("HOW PENPAL WORKS (sections and their functions):\n" + apphelp.text(lang))  # given, not looked up: asked for a place, the AI guessed (#279)
    if now is not None:
        lines.append("RIGHT NOW: " + ("; ".join(now) if now else "nothing is running or waiting."))
    if sid:
        lbl = privacy.label(privacy.pseudonyms(cls).get(sid, 0))
        lines += [f"OPEN SUBMISSION: {lbl}. This conversation is about {lbl} only; 'the pupil', 'this work' mean {lbl}. Look the work up with "
                  "pupil_work. What was said about other pupils is in their own conversations, which you do not know.",
                  f"WHAT HAPPENED TO {lbl} SO FAR (oldest first):", session.told(a, sid) or "- nothing recorded yet"]
    else:
        lines.append("This conversation is about the whole assignment. Each submission has a conversation of its own, open in 'Assess'.")
    lines += _since(a, cls, sid)
    lines.append("PUPILS (use pupil_work to look one up): " + ", ".join(p for _, _, p in _pupils(cls, private)))
    if rules:
        lines += ["", "THE TEACHER'S LEARNED RULES (apply them):", rules]
    return "\n".join(lines)


def _quote(ref: dict, cls: dict) -> str:
    """The curriculum's own words for a reference – stored with it, or found in the class's curriculum."""
    if ref.get("quote"):
        return ref["quote"]
    for cu in cls.get("curricula") or []:
        if ref.get("doc") not in (None, cu.get("title")):
            continue
        for it in cu.get("items") or []:
            same_code = not ref.get("code") or it.get("code") == ref["code"]
            if it.get("title") == ref.get("title") and same_code:
                return it.get("quote", "")
    return ""


WHAT = {"points": "points", "comment": "comment", "ticks": "ticks of the checklist", "lists": "text under ✓/✗"}


def _pupil_work(a: dict, cls: dict, sid: str, lbl: str, lang: str) -> str:
    """One pupil's work as the teacher sees it in step 4 (#54): text, each expectation with its tick, who judged,
    points of the maximum, criteria levels, grade, the teacher's first judgement, the language errors themselves."""
    sub = a["submissions"].get(sid) or {}
    if not sub.get("transcript"):
        return f"{lbl}: no text read yet."
    tpl = a["template"]
    ass = sub.get("assessment") or {}
    out = [f"{lbl} – status: {'confirmed by the teacher' if sub.get('confirmed') else 'proposal' if ass else 'not assessed'}, "
           f"text {'checked' if sub.get('transcript_status') == 'checked' else 'not yet checked'}.",
           "TEXT:", sub["transcript"]]
    first = sub.get("teacher_first") or {}
    if first.get("grade") or first.get("note"):
        out.append(f"THE TEACHER'S FIRST JUDGEMENT (before PenPal's proposal): grade {first.get('grade') or '–'}"
                   + (f"; note: {first['note']}" if first.get("note") else ""))
    scale = _scale(cls, a) or {}
    # the chat knows as much as the window shows (ADR 0015): a withheld grade is not sent, nor a criterion level
    res = grading.shown_result(a, sub, scale, "en") if ass else {}
    shown, hide = res.get("shown"), bool(res.get("withheld"))
    mine = edits.of(sub)  # what the teacher changed, exactly (#190)
    if ass:
        out.append("TASKS:")
        for p in library.parts(tpl):
            r = (ass.get("parts") or {}).get(p["id"])
            if not r:
                out.append(f"- {p['id']}: not assessed yet")
                continue
            by = r.get("judged_by") or ("checklist of the marking scheme" if r.get("checks") else r.get("mode") or "AI")
            pts = "no points yet" if r.get("points") is None else f"{r['points']} of {p.get('max') or '?'} BE"
            what = (mine.get("parts") or {}).get(p["id"])
            edited = f" (changed by the teacher: {', '.join(WHAT[w] for w in what)})" if what else ""
            out.append(f"- {p['id']}: {pts}{edited}; judged by: {by}")
            second = {o["i"]: o for o in ((opinion.view(a).get(sid) or {}).get("open") or {}).get(p["id"], [])}
            for i, c in enumerate(r.get("checks") or []):
                out.append(f"    [{c.get('status')}] {c.get('expectation')}"
                           + (f" – „{c['quote']}“" if c.get("quote") else "") + (f" ({c['note']})" if c.get("note") else "")
                           + (f" – SECOND OPINION of another model, open: [{o['status']}] {o['note']}" if (o := second.get(i)) else ""))
            if r.get("comment"):
                out.append(f"    comment: {r['comment']}")
        crit = {c["id"]: c for c in tpl.get("criteria") or []}
        for cid, cr in (res.get("criteria") or {}).items():
            c = crit.get(cid) or {}
            name = " ".join(x for x in ((c.get("code") or {}).get(lang) or (c.get("code") or {}).get("en", cid),
                                        (c.get("name") or {}).get(lang) or (c.get("name") or {}).get("en", "")) if x)
            out.append(f"{name}: {cr.get('points')} of {cr.get('max')}" + (f", level {grading.grade_text(cr['grade'], scale, 'en') if (cr.get('grade') or {}).get('label') else cr['band']}"
                          if cr.get("band") else "")  # from S4 the number, never a letter (#111)
                       + ("" if cr.get("complete", True) else " – provisional, not every task assessed"))
        for lid, ls in (ass.get("language_scores") or {}).items():
            given = grading.language_given(ls, scale) is not None  # one of another scale does not count (#236)
            out.append(f"LANGUAGE {lid}: {grading.language_text(ls, scale, 'en') if given else 'not given'}" + (" (changed by the teacher)" if lid in mine.get("language", []) else "") + (f" – {ls['comment']}" if ls.get("comment") else ""))
    if hide:
        out.append(f"GRADE: no grade yet – shown only after the teacher confirms this work (grade suggestion off); "
                   f"do not name or estimate a grade. Points: {shown['short']}")
    elif shown:
        out.append(f"GRADE: {shown['short']}" + (" (set by the teacher)" if shown["state"] == "teacher" else ""))
    errs = sub.get("errors")
    if errs is not None:
        out.append(f"LANGUAGE ERRORS ({len(errs)}" + (f"; {mine['errors']} more removed by the teacher as not an error" if mine.get("errors") else "") + "):")
        out += [f"- [{e.get('mark', '')}] „{e.get('quote', '')}“ → {e.get('correction', '')}"
                + (f" ({e['note']})" if e.get("note") else "") for e in errs]
    names = {"strengths": "strengths", "development": "next steps", "language": "language texts"}
    also = (["deduction for language"] if mine.get("deduction") else []) + [names[k] for k in mine.get("feedback", []) if k in names]
    if also:
        out.append("ALSO CHANGED BY THE TEACHER: " + ", ".join(also))
    if ass and (ass.get("feedback") or {}).get("overall"):
        out.append(f"OVERALL FEEDBACK{' (changed by the teacher)' if 'overall' in mine.get('feedback', []) else ''}: {ass['feedback']['overall']}")
    return "\n".join(out)


# --------------------------------------------------------------------------- tools (executed by PenPal)

def _look(args: dict, a: dict, cls: dict, private: bool, vision: str | None, cancel=None) -> str:
    """The assistant hands a question about the photo to the vision model (the assessing model): the pupil's pages
    go to it with the question, its answer comes back as the tool result (and passes the privacy mask there)."""
    if not vision:
        return "No model that can see photos is set up."
    from . import photos
    found = find_pupil(args, cls, private)
    if isinstance(found, str):
        return found
    hit = found[0]
    from .pageorder import key
    pages = sorted((p for p in a["pages"] if p.get("student_id") == hit), key=key)
    if args.get("page"):
        pages = pages[int(args["page"]) - 1:int(args["page"])]
    if not pages:
        return "No photo of this pupil's work (or no such page)."
    heads = []  # pages whose head was covered for lack of line positions (#61) – said in the answer
    seen = []
    for n in range(0, len(pages), PHOTOS_AT_ONCE):  # every page, a few at a time (#243)
        some = pages[n:n + PHOTOS_AT_ONCE]
        imgs = [photos.for_ai(a["id"], p["id"], privacy._name_parts(cls), 1536, first=n + i == 0, covered=heads)
                for i, p in enumerate(some)]
        which = f"pages {n + 1}–{n + len(some)} of {len(pages)}" if len(pages) > PHOTOS_AT_ONCE else ""
        q = (f"These are photos of one pupil's handwritten work ({which or f'{len(imgs)} page(s)'}). Answer the teacher's assistant "
             f"precisely and briefly, from what you SEE on the photos; say so if something is unreadable. Do not mention "
             f"the pupil's name. Question: {args.get('question', '')}")
        text, _ = ollama.chat(vision, [{"role": "user", "content": q, "images": imgs}], options={"temperature": 0.1}, cancel=cancel)
        seen.append((f"P{which[1:]}: " if which else "") + (text.strip() or "The vision model gave no answer."))
    note = (f" [Note for the teacher: on {len(heads)} page(s) the head of the photo was covered – no line positions, "
            f"so no name could be read.]") if heads else ""
    return "\n".join(seen) + note


TOOLS += proposals.TOOLS
WRITE_TOOLS = ("change_points", "change_comment", "assess_again", "remember_rule")


def find_pupil(args: dict, cls: dict, private: bool) -> tuple[str, str] | str:
    """(student id, label) – or the reason why not, for the model. Pseudonym or full name exactly, else every word
    given must be a whole word of the name, and only one pupil may fit: 'Anna' never finds 'Johanna' (#53).
    Words are compared as the name recogniser finds names (#68): 'Mueller' finds 'Anna Müller', 'Weber' finds
    'Weber, Tom', 'Bauers' finds 'Anna Bauer', 'Lena' fits 'Anna-Lena' too (then the teacher is asked)."""
    who = documents.normalise(args.get("pupil", ""))
    if not who:
        return "No pupil given."
    ps = _pupils(cls, private)
    exact = [(sid, lbl) for sid, lbl, pseudo in ps if who in (documents.normalise(lbl), documents.normalise(pseudo))]
    if len(exact) == 1:
        return exact[0]
    if not privacy.words_of(who):  # only punctuation
        return "No pupil given."
    hits = exact or [(sid, lbl) for sid, lbl, _ in ps if privacy.name_fits(who, lbl)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        return "No pupil with that name/pseudonym in this class."
    pseudo = {sid: p for sid, _, p in ps}
    return "Several pupils fit – ask the teacher which one: " + ", ".join(pseudo[sid] for sid, _ in hits)


def _sid(args: dict, cls: dict, private: bool) -> tuple[str, str] | None:
    hit = find_pupil(args, cls, private)
    return hit if isinstance(hit, tuple) else None


def _tool(name: str, args: dict, a: dict, cls: dict, lang: str, private: bool, vision: str | None = None,
          cancel=None, act=None, busy=None) -> str:
    if name in proposals.NAMES:
        return act(name, lambda who: find_pupil({"pupil": who}, cls, private), args) if act else "Changing is not available here."
    if name in WRITE_TOOLS:
        if not act:
            return "Changing is not available here."
        if name == "remember_rule":
            return act("remember_rule", None, args)
        hit = find_pupil(args, cls, private)
        if isinstance(hit, str):
            return hit
        return act(name, hit[0], args)
    if name == "look_at_photo":
        return _look(args, a, cls, private, vision, cancel)
    if name == "app_help":
        return apphelp.text(lang)
    if name == "search_curriculum":
        q = documents.normalise(args.get("query", ""))
        words = [w for w in q.split() if len(w) > 2]
        items = [it | {"doc": cu["title"]} for cu in cls["curricula"] for it in cu["items"]]
        scored = []
        for it in items:
            hay = documents.normalise(f"{it.get('code', '')} {it['title']} {it.get('quote', '')}")
            s = sum(hay.count(w) for w in words)
            if s:
                scored.append((s, it))
        scored.sort(key=lambda x: (-x[0], x[1].get("page", 0)))
        if not items:
            return "This class has no curriculum yet."
        if not scored:
            return f"Nothing found for '{args.get('query')}'. {len(items)} entries exist – try other words."
        return "\n".join(f"- {it.get('code', '')} {it['title']} – „{it.get('quote', '')}“ ({it['doc']}, p. {it.get('page')})"
                         for _, it in scored[:12])
    if name == "read_task_material":
        text = library.material_text(a, args.get("which") or "all", with_scheme=True)
        if not text:
            return "No task material or marking-scheme file uploaded."
        if len(text) > MATERIAL_CAP:  # never a silent cut (#54)
            text = (text[:MATERIAL_CAP] + f"\n[Cut here: {MATERIAL_CAP} of {len(text)} characters shown. Ask for one file "
                    "by its name to read it, and tell the teacher that not everything was read.]")
        return text
    if name == "pupil_work":
        hit = find_pupil(args, cls, private)
        if isinstance(hit, str):
            return hit
        note = "NOTE: this work is being assessed again at this moment – its values may change; say so.\n" if busy and busy(hit[0]) else ""
        return note + _pupil_work(a, cls, *hit, lang)
    if name == "overview":
        ov = grading.class_overview(a["template"], a["submissions"], cls["students"], _scale(cls, a),
                                    grading.suggestion_on(a))  # the numbers of the window (#73)
        ov = {k: ov.get(k) for k in ("n", "confirmed", "without_grade", "points_n", "steps", "distribution", "average_text", "median_text", "no_grade_text",
                                     "below_pass", "parts", "criteria", "weak")}
        return json.dumps(ov, ensure_ascii=False)  # whole – a cut would break the JSON mid-way (#54)
    return "Unknown tool."


# --------------------------------------------------------------------------- one turn

def answer(model: str, a: dict, cls: dict, text: str, lang: str, private: bool, tab: str = "",
           on_delta=None, on_tool=None, cancel=None, vision: str | None = None, act=None, live: Live | None = None,
           sid: str = "") -> dict:
    """Run one chat turn. Streams the answer through on_delta(str); reports look-ups through on_tool(name, args).
    Returns the assistant message to store. live: the state is read anew for the answer and for every look-up.
    sid: the open submission – its conversation and session are sent, no other's (ADR 0017)."""
    read_at = time.time()
    if live:
        a, cls = live.load()
    history = [m for m in session.conversation(a, sid) if m.get("role") in ("user", "assistant")]
    if history and history[-1]["role"] == "user" and history[-1]["content"] == text:
        history = history[:-1]  # the question was already saved by the caller – send it once
    history = history[-MAX_TURNS:]
    # the one privacy boundary: all text that reaches the model passes here – names become pseudonyms, always (#34)
    mask = lambda s: privacy.to_pseudonyms(s or "", cls)  # noqa: E731
    messages = [{"role": "system", "content": mask(context(a, cls, lang, private, tab, live.jobs() if live else None, sid))}]  # the teacher's own texts too
    messages += [{"role": m["role"], "content": mask(m["content"])} for m in history]
    messages.append({"role": "user", "content": mask(text)})
    used, trimmed, n_hist = [], {"turns": 0, "cut": False}, len(history)
    said = ""  # all of the answer, also what was written before a look-up – stored as it was shown (#243)

    for left in range(MAX_TOOL_ROUNDS, -1, -1):
        if not left:  # the last request has no tools: an answer, not one more look-up
            messages.append({"role": "user", "content": "[PenPal: no more look-ups or proposals in this answer. Answer the "
                             "teacher's question now with what you have, and say what you could not look up.]"})
        n_hist = _fit(messages, n_hist, trimmed)
        content, calls = "", []
        for kind, val in ollama.stream_chat(model, messages, tools=TOOLS if left else None, cancel=cancel):
            if kind == "text":
                if not content and said.strip():
                    val = "\n" + val  # a line of its own after the look-up
                content += val
                said += val
                if on_delta:
                    on_delta(val)
            else:
                calls = val
        if not calls or not left:
            break
        messages.append({"role": "assistant", "content": content, "tool_calls": calls})
        for c in calls:
            fn = c.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            if on_tool:
                on_tool(fn.get("name", ""), args)
            used.append({"name": fn.get("name"), "args": args})
            if live:
                a, cls = live.load()
            try:
                result = _tool(fn.get("name", ""), args, a, cls, lang, private, vision or model, cancel, act,
                               live.busy if live else None)
            except (ValueError, TypeError, KeyError, IndexError) as e:  # a malformed argument from the model: it may
                result = f"Invalid arguments ({e!r}). Use plain numbers, e.g. points 8.5, page 2."  # try again
            messages.append({"role": "tool", "tool_name": fn.get("name", ""), "content": mask(result)})
    reply = {"role": "assistant", "content": said.strip(), "tools": used, "at": time.time(), "read_at": read_at}
    return reply | ({"trimmed": trimmed} if trimmed["turns"] or trimmed["cut"] else {}) | ({} if left else {"limited": True})  # the teacher is told


def _fit(messages: list[dict], n_hist: int, trimmed: dict) -> int:
    """Keep one request within the model's memory (#54): the oldest turns go first (they stay saved), then the
    longest look-ups are cut with a note to say so. The ground rules and the teacher's question always go.
    Returns how many history messages are left; counts what was left out in `trimmed` for the teacher."""
    size = lambda: sum(len(m.get("content") or "") for m in messages)  # noqa: E731
    while size() > CHAR_BUDGET and n_hist:
        del messages[1]
        n_hist -= 1
        trimmed["turns"] += 1
    note = "\n[Cut here to fit the model's memory – tell the teacher that not everything was read.]"
    for m in sorted((m for m in messages if m.get("role") == "tool"), key=lambda m: -len(m["content"])):
        over = size() - CHAR_BUDGET
        if over <= 0:
            break
        m["content"] = m["content"][:max(0, len(m["content"]) - over - len(note))] + note
        trimmed["cut"] = True
    return n_hist


def clean_for_storage(text: str) -> str:
    return re.sub(r"\s+\n", "\n", text or "").strip()
