"""Word feedback sheets, margin-marked texts and the Excel overview.

Layout follows the teacher's own sheets (history exam / English mediation):
header → curriculum reference → result → reasoning per part → overall
assessment → strengths | development → language → grading key.
Monochrome with grey shading, like the app.
"""

import logging
import re
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_UNDERLINE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from . import assess, grading, privacy, subjects, vault
from .documents import clean, quote_patterns  # clean: every text from the library on its way into Word and Excel

GREY = "EDEDED"
DARK = RGBColor(0x1A, 0x1A, 0x1A)
MUTED = RGBColor(0x6B, 0x6B, 0x6B)
# The feedback sheet carries the class colour: headings in the colour (a bit darker, so it stays readable when
# printed), table heads in a light tint of it. Without a class colour: black and grey as before.
_tone = {"fill": GREY, "head": DARK}


def _set_tone(color: str | None) -> None:
    c = (color or "").lstrip("#")
    if len(c) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in c):
        _tone.update(fill=GREY, head=DARK)
        return
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    tint = lambda v: round(v + (255 - v) * 0.82)
    dark = lambda v: round(v * 0.72)
    _tone.update(fill=f"{tint(r):02X}{tint(g):02X}{tint(b):02X}", head=RGBColor(dark(r), dark(g), dark(b)))

L = {
    "de": {"sheet": "Rückmeldebogen", "name": "Name", "date": "Datum", "curr": "Lehrplan-/Kompetenzbezug",
           "result": "Ergebnis", "total": "Gesamt", "reason": "Erwartungshorizont / Begründung",
           "task": "Aufg.", "assess": "Bewertung", "pts": "BE", "quota": "Quote / Note",
           "overall": "Gesamteinschätzung", "strengths": "Stärken", "dev": "Entwicklungsbedarf",
           "stars_wish": "Zwei Sterne und ein Wunsch", "wish": "Mein Wunsch", "goal": "Dein Ziel für die nächste Arbeit",
           "practice": "So kannst du üben", "question": "Zum Weiterdenken", "self_check": "Vor der nächsten Abgabe prüfen",
           "traffic": "Ampel je Aufgabe", "teacher_note": "Notiz der Lehrkraft", "parents": "Kenntnis genommen (Erziehungsberechtigte)",
           "sign": "Datum, Unterschrift",
           "best_sentence": "Dein bester Satz", "improve": "So geht's noch besser", "before": "vorher", "after": "nachher",
           "model_answer": "Beispiel für eine starke Antwort", "terms": "Fachbegriffe", "terms_used": "richtig verwendet",
           "terms_missing": "gefehlt oder falsch", "rule": "Eine Regel zum Lernen", "criteria_kids": "Die Kriterien – was du gezeigt hast",
           "target_lang": "Feedback in der Fremdsprache", "next_grade": "Bis zur nächsten Note",
           "next_grade_txt": "Mit {p} BE mehr wäre es {g} gewesen.", "smileys": "So war es", "checklist": "Erwartungshorizont zum Abhaken",
           "self_assess": "Meine Einschätzung (vor der Rückgabe ausfüllen)", "correction": "Berichtigung",
           "correction_txt": "Bitte berichtige: {t}", "link": "Material zum Üben",
           "lang": "Sprachliche Qualität", "key": "Notenschlüssel", "content": "Inhaltliche Leistung",
           "comment": "Kommentar", "final": "Endnote", "suggest": "Bewertungsvorschlag – noch nicht bestätigt",
           "footer": "Vorbereitet mit PenPal (KI auf diesem Computer); geprüft und bewertet von der Lehrkraft.",
           "marked": "Text mit Korrekturzeichen", "line": "Z.", "marks": "Randzeichen", "legend": "Korrekturen", "page": "S.", "unplaced": "Stelle im Text nicht gefunden",
           "pupil": "Schüler:in", "confirmed": "bestätigt", "yes": "ja", "no": "nein", "of": "von",
           "weights": "Gewichtung", "deduct": "nach Abzug Sprache", "originals": "Originalseiten mit Anmerkungen",
           "stats": "Fehler", "per100": "pro 100 Wörter",
           "criteria": "Bewertungskriterien (Lehrplan)", "crit": "Kriterium", "tasks": "Aufgaben",
           "descr": "Leistungsbeschreibung laut Lehrplan", "source": "Quelle"},
    "en": {"sheet": "Test feedback", "name": "Name", "date": "Date", "curr": "Curriculum reference",
           "result": "Result", "total": "Overall", "reason": "Expectations / reasoning",
           "task": "Task", "assess": "Assessment", "pts": "BE", "quota": "Ratio / grade",
           "overall": "Overall assessment", "strengths": "Strengths", "dev": "Next steps",
           "stars_wish": "Two stars and a wish", "wish": "My wish", "goal": "Your goal for the next test",
           "practice": "How to practise", "question": "To think about", "self_check": "Check before you hand in next time",
           "traffic": "Traffic light per task", "teacher_note": "Teacher's note", "parents": "Seen by parent/guardian",
           "sign": "Date, signature",
           "best_sentence": "Your best sentence", "improve": "Even better like this", "before": "before", "after": "after",
           "model_answer": "Example of a strong answer", "terms": "Technical terms", "terms_used": "used correctly",
           "terms_missing": "missing or wrong", "rule": "One rule to learn", "criteria_kids": "The criteria – what you showed",
           "target_lang": "Feedback in the other language", "next_grade": "To the next grade",
           "next_grade_txt": "{p} more points would have been {g}.", "smileys": "How it went", "checklist": "Marking scheme to tick off",
           "self_assess": "My own view (fill in before getting it back)", "correction": "Correction",
           "correction_txt": "Please correct: {t}", "link": "Practice material",
           "lang": "Language", "key": "Grading key", "content": "Content",
           "comment": "Comment", "final": "Final grade", "suggest": "Proposal – not yet confirmed",
           "footer": "Prepared with PenPal (AI on this computer); checked and graded by the teacher.",
           "marked": "Text with correction marks", "line": "l.", "marks": "Marks", "legend": "Corrections", "page": "p.", "unplaced": "place in the text not found",
           "pupil": "Pupil", "confirmed": "confirmed", "yes": "yes", "no": "no", "of": "of",
           "weights": "Weighting", "deduct": "after language deduction", "originals": "Original pages with annotations",
           "stats": "errors", "per100": "per 100 words",
           "criteria": "Assessment criteria (syllabus)", "crit": "Criterion", "tasks": "Tasks",
           "descr": "Attainment descriptor (syllabus)", "source": "Source"},
}


# --------------------------------------------------------------------------- docx helpers

def _shade(cell, fill=None):
    fill = fill or _tone["fill"]
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _borders(table, color="BFBFBF"):
    tbl = table._tbl
    tblPr = tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:color"), color)
        b.append(e)
    tblPr.append(b)


def _cell(cell, text="", bold=False, size=10, color=None, align=None):
    cell.text = ""
    p = cell.paragraphs[0]
    for i, line in enumerate(clean(str(text)).split("\n")):
        if i:
            p = cell.add_paragraph()
        r = p.add_run(line)
        r.bold = bold
        r.font.size = Pt(size)
        if color:
            r.font.color.rgb = color
        if align:
            p.alignment = align
        p.paragraph_format.space_after = Pt(1)
    return cell


def _table(doc, rows, cols, widths=None):
    t = doc.add_table(rows=rows, cols=cols)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _borders(t)
    if widths:  # cell widths for Word, the column grid for LibreOffice (else it shares the width out evenly)
        t.autofit = False
        for i, w in enumerate(widths):
            t.columns[i].width = Cm(w)
        for row in t.rows:
            for cell, w in zip(row.cells, widths):
                cell.width = Cm(w)
    return t


def _heading(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run(clean(text))
    r.bold = True
    r.font.size = Pt(11.5)
    r.font.color.rgb = _tone["head"]
    return p


def _new_doc():
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.top_margin, sec.bottom_margin = Cm(1.5), Cm(1.5)
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    return doc


def _bullets(pos, neg=()):
    return "\n".join([f"✓ {s}" for s in pos] + [s if s.startswith(assess.HALF) else f"✗ {s}" for s in neg])


# --------------------------------------------------------------------------- feedback sheet

# Fields of the feedback sheet – the teacher chooses which ones, in which order, full or half width
# the blocks a sheet had from the start – switched on by default; all further ones wait on the shelf until chosen
DEFAULT_FIELDS = ["header", "curriculum", "result", "criteria", "reasoning", "overall", "strengths_dev", "language", "key"]
SHEET_FIELDS = ["header", "curriculum", "result", "criteria", "reasoning", "overall", "strengths_dev", "language", "key",
                # further building blocks to choose or swap in (feedback_blocks.CATALOG) – off until the teacher picks them
                "stars_wish", "goal", "practice", "question", "self_check", "best_sentence", "improve", "model_answer", "terms",
                "rule", "criteria_kids", "target_lang", "traffic", "next_grade", "smileys", "checklist", "teacher_note",
                "self_assess", "correction", "link", "parents"]


def sheet_layout(tpl: dict) -> list[dict]:
    """[{id, on, w: 'full'|'half'}] – the teacher's own layout, else derived from the template's sections."""
    if tpl.get("sheet"):
        known = {f["id"] for f in tpl["sheet"]}
        return tpl["sheet"] + [{"id": f, "on": False, "w": "full"} for f in SHEET_FIELDS if f not in known]
    secs = ["key" if x == "key_strip" else x for x in tpl.get("sections") or DEFAULT_FIELDS]
    secs = ["header"] + [x for x in secs if x in SHEET_FIELDS and x != "header"]
    if "result" in secs and "reasoning" not in secs:
        secs.insert(secs.index("result") + 1, "reasoning")  # the reasoning table was always part of the sheet
    for x in ("overall", "strengths_dev", "language"):
        if x not in secs:
            secs.append(x)
    lay = [{"id": x, "on": True, "w": "full"} for x in dict.fromkeys(secs)]
    return lay + [{"id": f, "on": False, "w": "full"} for f in SHEET_FIELDS if f not in secs]


def _tw(widths, full):
    return widths if full else None  # in a half-width box the table takes the box's width


def feedback_doc(path: Path, cls: dict, a: dict, student: dict, sub: dict, scale: dict, lang: str) -> Path:
    t = L[lang]
    _set_tone(cls.get("color"))
    tpl = a["template"]
    ass = sub.get("assessment") or {}
    # the result as the window shows it (ADR 0015): every grade written by the core; while the grade is withheld it
    # holds nothing that would reveal it – no grade line, task, block or criterion grade, band, marked step or
    # 'points to the next grade' – so the sheet only shows what is there
    res = grading.shown_result(a, sub, scale, lang)
    arrow = lambda x: f" → {x['long']}" if x.get("grade") else ""
    subj = subjects.SUBJECTS[cls["subject"]]["name"].get(lang)
    fb = ass.get("feedback") or {}
    doc = _new_doc()

    def header(d, full):
        h = _table(d, 1, 2, _tw([12.4, 5.0], full))
        _cell(h.cell(0, 0), f"{t['sheet']} · {subj} | {cls.get('year', '')} | {a['title']}", bold=True, size=11)
        _cell(h.cell(0, 1), f"{t['name']}: {student['name']}\n{t['date']}: {a.get('date') or date.today().isoformat()}")
        _shade(h.cell(0, 0))
        _shade(h.cell(0, 1))

    def curriculum(d, full):  # only from the curriculum, with page
        refs = a.get("curriculum_refs") or []
        if not refs:
            return
        c = _table(d, 1, 1)
        _cell(c.cell(0, 0), f"{t['curr']}: " + "; ".join(
            f"{r.get('code', '')} {r['title']} ({r.get('doc', '')}, {t['page']} {r['page']})".strip() for r in refs), size=9)

    def result(d, full):
        _heading(d, t["result"])
        cols = []
        for b in tpl["blocks"]:
            if b["kind"] == "parts":
                total_max = sum(p["max"] for p in b["parts"]) or 1
                for p in b["parts"]:
                    r = res["parts"].get(p["id"])
                    name = p["title"] if p.get("levels") else p["id"]  # a grid criterion by its name (#44)
                    head = f"{name} ({round(p['max'] / total_max * 100)} %)" if len(tpl["blocks"]) == 1 else name
                    val = f"{grading.num_text(r['points'], lang)} / {grading.num_text(p['max'], lang)} {p.get('unit', 'BE')} = {r['percent']} %{arrow(r)}" if r else "–"
                    cols.append((head, val))
                if len(tpl["blocks"]) > 1 and b["id"] in res["blocks"]:
                    br = res["blocks"][b["id"]]
                    cols.append((f"{b['name'][lang]} ({b['weight']} %)",
                                 f"{grading.num_text(br['points'], lang)} / {grading.num_text(br['max'], lang)} BE = {br['percent']} %{arrow(br)}"))
            elif b["kind"] == "grades" and b["id"] in res["blocks"]:
                br = res["blocks"][b["id"]]
                scores = ass.get("language_scores") or {}
                detail = ", ".join(f"{p['title']} {grading.language_text(scores.get(p['id']), scale, lang)}" for p in b["parts"])
                cols.append((f"{b['name'][lang]} ({b['weight']} %)", f"{detail}\n→ {br['long']}" if br.get("grade") else detail))
        if res["sheet_result"]:
            deduct = f"\n({t['deduct']} −{grading.num_text(res['deduction']['points'], lang)})" if res["deduction"] else ""
            cols.append((t["total"] if len(tpl["blocks"]) == 1 else t["final"], res["sheet_result"] + deduct))
        if not cols:
            return
        rt = _table(d, 2, len(cols))
        for i, (head, val) in enumerate(cols):
            _cell(rt.cell(0, i), head, bold=True)
            _shade(rt.cell(0, i))
            _cell(rt.cell(1, i), val, bold=(i == len(cols) - 1))

    def criteria(d, full):  # European Schools: AO1–AO4 with the official descriptor
        crit_defs = tpl.get("criteria") or subjects.criteria_for(cls["subject"])
        if not (res.get("criteria") and crit_defs):
            return
        _heading(d, t["criteria"])
        rows = [c for c in crit_defs if c["id"] in res["criteria"]]
        if not full:  # half width: criterion with result | descriptor
            ct = _table(d, 1 + len(rows), 2)
            for i, head in enumerate((t["crit"], t["descr"])):
                _cell(ct.cell(0, i), head, bold=True)
                _shade(ct.cell(0, i))
            for row, c in enumerate(rows, 1):
                r = res["criteria"][c["id"]]
                _cell(ct.cell(row, 0), f"{c['code'].get(lang) or c['code']['en']} {c['name'].get(lang) or c['name']['en']}\n"
                                       f"{r['percent']} %{arrow(r)}", bold=True, size=9)
                _cell(ct.cell(row, 1), subjects.descriptor_of(c, cls["subject"], r["band"], lang) if r.get("band") else "–", size=8)
            return
        ct = _table(d, 1 + len(rows), 4, _tw([4.4, 1.8, 2.6, 8.6], full))
        for i, head in enumerate((t["crit"], t["tasks"], t["result"], t["descr"])):
            _cell(ct.cell(0, i), head, bold=True)
            _shade(ct.cell(0, i))
        for row, c in enumerate(rows, 1):
            r = res["criteria"][c["id"]]
            _cell(ct.cell(row, 0), f"{c['code'].get(lang) or c['code']['en']} {c['name'].get(lang) or c['name']['en']}", bold=True)
            _cell(ct.cell(row, 1), ", ".join(r["parts"]), size=9)
            _cell(ct.cell(row, 2), f"{r['percent']} %" + (f"\n{r['long']}" if r.get("grade") else ""), bold=True)
            _cell(ct.cell(row, 3), subjects.descriptor_of(c, cls["subject"], r["band"], lang) if r.get("band") else "–", size=8.5)
        own = next((c.get("source") for c in rows if c.get("source")), None)  # read from the class's syllabus (#110)
        src = {"title": own["title"] + (f", {t['page']} {own['page']}" if own.get("page") else "")} if own \
            else subjects.descriptor_source(cls["subject"], lang)
        if src:
            r = d.add_paragraph().add_run(clean(f"{t['source']}: {src['title']}"))
            r.italic, r.font.size, r.font.color.rgb = True, Pt(8), MUTED

    def reasoning(d, full):
        content = next((b for b in tpl["blocks"] if b["kind"] == "parts"), None)
        if not content:
            return
        _heading(d, t["reason"])
        tb = _table(d, 1 + len(content["parts"]), 4, _tw([1.4, 11.6, 2.0, 2.4], full))
        for i, head in enumerate((t["task"], t["assess"], t["pts"], t["quota"])):
            _cell(tb.cell(0, i), head, bold=True)
            _shade(tb.cell(0, i))
        for row, p in enumerate(content["parts"], 1):
            r = (ass.get("parts") or {}).get(p["id"], {})
            rr = res["parts"].get(p["id"])
            body = _bullets(r.get("positives", []), r.get("negatives", []))
            if r.get("comment"):
                body += ("\n\n" if body else "") + f"{t['comment']}: {r['comment']}"
            _cell(tb.cell(row, 0), p["title"] if p.get("levels") else p["id"].lstrip("A") if lang == "de" else p["id"], bold=True)
            _cell(tb.cell(row, 1), body or "–", size=9.5)
            _cell(tb.cell(row, 2), f"{grading.num_text(r['points'], lang)} / {grading.num_text(p['max'], lang)}" if r.get("points") is not None else "–")
            _cell(tb.cell(row, 3), f"{rr['percent']} %" + (f"\n{rr['long']}" if rr.get("grade") else "") if rr else "–")

    def overall(d, full):
        if fb.get("overall"):
            _heading(d, t["overall"])
            _cell(_table(d, 1, 1).cell(0, 0), fb["overall"])

    def strengths_dev(d, full):
        if not (fb.get("strengths") or fb.get("development")):
            return
        sd = _table(d, 2, 2)
        _cell(sd.cell(0, 0), t["strengths"], bold=True)
        _cell(sd.cell(0, 1), t["dev"], bold=True)
        _shade(sd.cell(0, 0))
        _shade(sd.cell(0, 1))
        _cell(sd.cell(1, 0), _bullets(fb.get("strengths", [])), size=9.5)
        _cell(sd.cell(1, 1), "\n".join(f"✗ {s}" for s in fb.get("development", [])), size=9.5)

    def language(d, full):
        lang_cfg = tpl.get("language", {})
        if lang_cfg.get("mode") == "comment" and lang_cfg.get("categories") and lang_cfg.get("mark_errors", True) and any((fb.get("language") or {}).values()):
            _heading(d, t["lang"])
            cats = lang_cfg["categories"]
            lt = _table(d, 2, len(cats))
            for i, c in enumerate(cats):
                _cell(lt.cell(0, i), c.get(lang) or c["en"], bold=True)
                _shade(lt.cell(0, i))
                _cell(lt.cell(1, i), (fb.get("language") or {}).get(c["id"], "–"), size=9.5)
        scored = next((b for b in tpl["blocks"] if b["kind"] == "grades"), None)
        if scored and ass.get("language_scores"):
            _heading(d, f"{t['lang']} ({scored['weight']} %)")
            lt = _table(d, 2, len(scored["parts"]))
            for i, p in enumerate(scored["parts"]):
                sc = ass["language_scores"].get(p["id"], {})
                _cell(lt.cell(0, i), f"{p['title']}: {grading.language_text(sc, scale, lang)}", bold=True)
                _shade(lt.cell(0, i))
                _cell(lt.cell(1, i), sc.get("comment", ""), size=9.5)

    def key(d, full):  # grading key (as a strip with the grade marked when narrow or asked for)
        if scale["kind"] != "percent":
            return
        steps = scale["steps"]
        if "key_strip" in (tpl.get("sections") or []) or not full:
            labels = [x[0] for x in steps]
            ks = _table(d, 1, len(labels))
            mark = res["mark"]
            for i, lab in enumerate(labels):
                _cell(ks.cell(0, i), lab, bold=(lab == mark), size=8, align=WD_ALIGN_PARAGRAPH.CENTER)
                if lab == mark:
                    _shade(ks.cell(0, i), "BFBFBF")
            return
        _heading(d, f"{t['key']} – {scale['name'][lang]}")
        kt = _table(d, 2, len(steps))
        gap = 1 if all(float(m).is_integer() for _, m in steps) else 0.1  # up to the next step, no gap between (#236)
        num = lambda x: grading.num_text(round(x, 1), lang)
        for i, (label, minimum) in enumerate(steps):
            upper = 100 if i == 0 else steps[i - 1][1] - gap
            _cell(kt.cell(0, i), label, bold=True, size=8, align=WD_ALIGN_PARAGRAPH.CENTER)
            _shade(kt.cell(0, i))
            _cell(kt.cell(1, i), f"{num(minimum)}–{num(upper)}", size=7, align=WD_ALIGN_PARAGRAPH.CENTER)

    # ---- further building blocks (feedback_blocks): chosen or swapped in by the teacher
    def stars_wish(d, full):
        x = fb.get("stars_wish") or {}
        if not (x.get("stars") or x.get("wish")):
            return
        _heading(d, t["stars_wish"])
        tb = _table(d, 1, 2)
        _cell(tb.cell(0, 0), "\n".join(f"★ {s}" for s in x.get("stars", [])), size=9.5)
        _cell(tb.cell(0, 1), f"{t['wish']}: {x.get('wish', '')}", size=9.5)

    def text_block(key, bullet=None):
        def draw(d, full):
            v = fb.get(key)
            if not v:
                return
            _heading(d, t[key])
            _cell(_table(d, 1, 1).cell(0, 0), "\n".join(f"{bullet} {x}" for x in v) if isinstance(v, list) else v, size=9.5)
        return draw

    def traffic(d, full):
        from .feedback_blocks import traffic as lights
        rows = lights([p for b in tpl["blocks"] if b["kind"] == "parts" for p in b["parts"]], res.get("parts") or {})
        if not rows:
            return
        _heading(d, t["traffic"])
        tb = _table(d, 2, len(rows))
        for i, (pid, light, pct) in enumerate(rows):
            _cell(tb.cell(0, i), pid, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
            _shade(tb.cell(0, i))
            _cell(tb.cell(1, i), f"{light} {pct} %", align=WD_ALIGN_PARAGRAPH.CENTER)

    def teacher_note(d, full):
        _heading(d, t["teacher_note"])
        c = _table(d, 1, 1).cell(0, 0)
        _cell(c, fb.get("teacher_note") or "\n\n\n", size=9.5)  # empty: room to write by hand on the print

    def parents(d, full):
        _heading(d, t["parents"])
        _cell(_table(d, 1, 1).cell(0, 0), "\n" + t["sign"] + ": " + "_" * 40, size=9)

    all_parts = [p for b in tpl["blocks"] if b["kind"] == "parts" for p in b["parts"]]
    pres = res.get("parts") or {}

    def pair_block(key, a_key, b_key, a_lab, b_lab):
        def draw(d, full):
            x = fb.get(key) or {}
            if not (x.get(a_key) or x.get(b_key)):
                return
            _heading(d, t[key])
            tb = _table(d, 2, 2)
            for i, (lab, k) in enumerate(((a_lab, a_key), (b_lab, b_key))):
                _cell(tb.cell(0, i), lab, bold=True)
                _shade(tb.cell(0, i))
                v = x.get(k)
                _cell(tb.cell(1, i), "\n".join(f"• {y}" for y in v) if isinstance(v, list) else (v or ""), size=9.5)
        return draw

    def best_sentence(d, full):
        x = fb.get("best_sentence") or {}
        if x.get("quote"):
            _heading(d, t["best_sentence"])
            _cell(_table(d, 1, 1).cell(0, 0), f"„{x['quote']}“\n{x.get('why', '')}", size=9.5)

    def model_answer(d, full):
        x = fb.get("model_answer") or {}
        if x.get("answer"):
            _heading(d, f"{t['model_answer']} ({x.get('task', '')})")
            _cell(_table(d, 1, 1).cell(0, 0), x["answer"], size=9.5)

    def rule(d, full):
        x = fb.get("rule") or {}
        if x.get("rule"):
            _heading(d, t["rule"])
            _cell(_table(d, 1, 1).cell(0, 0), f"{x['rule']}\n{x.get('example', '')}", size=9.5)

    def next_grade(d, full):
        x = res["next_grade"]  # None while the grade is withheld
        if x:
            _heading(d, t["next_grade"])
            _cell(_table(d, 1, 1).cell(0, 0), t["next_grade_txt"].format(p=x["points_text"], g=x["text"]))

    def smileys(d, full):
        from .feedback_blocks import smiley
        crit_defs = tpl.get("criteria") or subjects.criteria_for(cls["subject"])
        loc = lambda x: (x.get(lang) or x.get("en") or "") if isinstance(x, dict) else (x or "")
        rows = ([(loc(c.get("code")) or loc(c.get("name")) or c["id"], res["criteria"][c["id"]]["percent"])
                 for c in crit_defs if c["id"] in (res.get("criteria") or {})]
                or [(p["id"], pres[p["id"]]["percent"]) for p in all_parts if pres.get(p["id"])])
        if not rows:
            return
        _heading(d, t["smileys"])
        tb = _table(d, 2, len(rows))
        for i, (lab, pct) in enumerate(rows):
            _cell(tb.cell(0, i), str(lab), bold=True, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            _shade(tb.cell(0, i))
            _cell(tb.cell(1, i), smiley(pct), size=16, align=WD_ALIGN_PARAGRAPH.CENTER)

    def checklist(d, full):
        mark = {"full": "✓", "partial": "½", "missing": "✗", "na": "–"}
        lines = [f"{p['id']}  {mark.get(c.get('status'), '✗')} {c.get('expectation', '')}"
                 for p in all_parts for c in ((ass.get("parts") or {}).get(p["id"]) or {}).get("checks") or []]
        if lines:
            _heading(d, t["checklist"])
            _cell(_table(d, 1, 1).cell(0, 0), "\n".join(lines), size=9)

    def self_assess(d, full):
        rows = [p["id"] for p in all_parts] or ["–"]
        _heading(d, t["self_assess"])
        tb = _table(d, len(rows) + 1, 4)
        for j, lab in enumerate(("", "😊", "🙂", "😐")):
            _cell(tb.cell(0, j), lab, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
            _shade(tb.cell(0, j))
        for i, pid in enumerate(rows, 1):
            _cell(tb.cell(i, 0), pid, bold=True)
            for j in (1, 2, 3):
                _cell(tb.cell(i, j), "☐", align=WD_ALIGN_PARAGRAPH.CENTER)

    def correction(d, full):
        weak = [p["id"] for p in all_parts if (pres.get(p["id"]) or {}).get("percent", 100) < 50]
        _heading(d, t["correction"])
        _cell(_table(d, 1, 1).cell(0, 0), (t["correction_txt"].format(t=", ".join(weak)) if weak else "") + "\n\n\n\n", size=9.5)

    def link(d, full):
        url = (tpl.get("practice_link") or "").strip()
        if not url:
            return
        _heading(d, t["link"])
        tb = _table(d, 1, 2)
        _cell(tb.cell(0, 0), url, size=9.5)
        try:
            import io as _io
            import qrcode
            buf = _io.BytesIO()
            qrcode.make(url, box_size=4, border=1).save(buf, format="PNG")
            buf.seek(0)
            tb.cell(0, 1).paragraphs[0].add_run().add_picture(buf, width=Cm(2.6))
        except Exception:  # noqa: BLE001 – the link as text is enough
            pass

    render = {"header": header, "curriculum": curriculum, "result": result, "criteria": criteria, "reasoning": reasoning,
              "overall": overall, "strengths_dev": strengths_dev, "language": language, "key": key,
              "stars_wish": stars_wish, "goal": text_block("goal"), "practice": text_block("practice", "→"),
              "question": text_block("question"), "self_check": text_block("self_check", "☐"), "traffic": traffic,
              "teacher_note": teacher_note, "parents": parents,
              "best_sentence": best_sentence, "improve": pair_block("improve", "before", "after", t["before"], t["after"]),
              "model_answer": model_answer, "terms": pair_block("terms", "used", "missing", t["terms_used"], t["terms_missing"]),
              "rule": rule, "criteria_kids": text_block("criteria_kids", "•"), "target_lang": text_block("target_lang"),
              "next_grade": next_grade, "smileys": smileys, "checklist": checklist, "self_assess": self_assess,
              "correction": correction, "link": link}
    fields = [f for f in sheet_layout(tpl) if f.get("on") and f["id"] in render]
    i = 0
    while i < len(fields):  # two half-width fields in a row stand side by side
        f = fields[i]
        if f.get("w") == "half" and i + 1 < len(fields) and fields[i + 1].get("w") == "half":
            row = doc.add_table(rows=1, cols=2)
            for k in (0, 1):
                render[fields[i + k]["id"]](row.cell(0, k), False)
            doc.add_paragraph()
            i += 2
            continue
        render[f["id"]](doc, f.get("w") != "half")
        doc.add_paragraph().paragraph_format.space_after = Pt(0)
        i += 1

    if not grading.teacher_confirmed(sub):  # a draft says so on every sheet, whichever fields are on (#32, #105)
        r = doc.add_paragraph().add_run(t["suggest"])
        r.italic, r.font.size, r.font.color.rgb = True, Pt(8.5), MUTED
    r = doc.add_paragraph().add_run(t["footer"])
    r.font.size, r.font.color.rgb = Pt(7.5), MUTED
    doc.save(path)
    return path


def office() -> str | None:
    """LibreOffice's program, if installed."""
    import shutil
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        for cand in (r"C:\Program Files\LibreOffice\program\soffice.exe", "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
            if Path(cand).exists():
                exe = cand
    return exe


# Sheets per LibreOffice run (#250): a start takes about 0.8 s, each sheet less than 0.1 s – and between two runs Stop
# is heeded.
PDF_GROUP = 7


def pdf_timeout(n: int) -> int:
    return 120 + 20 * n


def to_pdfs(files: list[Path], outdir: Path, timeout: int = 300, stop=lambda: False) -> dict[Path, Path]:
    """Word files → PDFs in outdir, all in one LibreOffice run, laid out as Word shows them (page breaks, fonts,
    tables). A file can take the whole run down with it: what has no PDF then is tried once more on its own, until
    stop() says so. Returns {Word file: PDF} for the files that worked – empty without LibreOffice."""
    exe = office()
    if not exe or not files:
        return {}
    out = _office_run(exe, files, outdir, timeout)
    for f in files if len(files) > 1 else []:
        if f not in out and not stop():
            out |= _office_run(exe, [f], outdir, pdf_timeout(1))
    return out


def _end_all(p) -> None:
    """End a program with everything it started: LibreOffice's own program only waits for the real one."""
    import os
    import signal
    import subprocess
    import sys
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True)
    else:
        os.killpg(p.pid, signal.SIGKILL)
    p.wait(10)


def _office_run(exe: str, files: list[Path], outdir: Path, timeout: int) -> dict[Path, Path]:
    """One run, with a LibreOffice profile of its own – it also works while the teacher has LibreOffice open."""
    import shutil
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory(prefix="penpal-lo-") as profile:
        made = Path(profile) / "made"  # here first: an older PDF in outdir is never taken for a new one
        made.mkdir()
        try:  # no check of the exit code: one file it cannot convert makes it 1, the others are there all the same
            p = subprocess.Popen([exe, f"-env:UserInstallation={(Path(profile) / 'profile').as_uri()}", "--headless", "--norestore",
                                  "--convert-to", "pdf", "--outdir", str(made), *map(str, files)],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                p.wait(timeout)
            except subprocess.TimeoutExpired:
                _end_all(p)
                raise
        except Exception as e:  # noqa: BLE001 – too slow or not to be started: what is finished counts
            logging.getLogger("penpal").warning("LibreOffice: %s", type(e).__name__)
        out = {}
        for f in files:
            pdf = made / f"{f.stem}.pdf"
            if pdf.exists() and b"%%EOF" in pdf.read_bytes()[-1024:]:  # not one it was still writing
                out[f] = Path(shutil.move(pdf, outdir / pdf.name))
    return out


def to_pdf(docx: Path) -> Path | None:
    """PDF next to the Word file (LibreOffice, if installed). Returns None if not possible."""
    return to_pdfs([docx], docx.parent, pdf_timeout(1)).get(docx)


# --------------------------------------------------------------------------- margin-marked text

def _with_names(e: dict, quote: str, found, names) -> dict:
    """An error with what the pupil wrote in place of the hidden names (▇▇▇) of its quote; in the correction and the note
    too, where it is certain who is meant – else …"""
    here = [n.group(0) for n in names.finditer(found.group(0))] if found and names and privacy.MASK[0] in quote else []

    def fill(x):
        n = len(re.findall("▇+", x or ""))
        who = iter(here if n == len(here) else here[:1] * n if len(set(here)) == 1 else ["…"] * n)
        return re.sub("▇+", lambda _: next(who), x or "")
    return e | {"quote": " ".join(found.group(0).replace("-\n", "").split()) if here else e["quote"],
                "correction": fill(e["correction"]), "note": fill(e.get("note"))}


def marked_text_doc(path: Path, cls: dict, a: dict, student: dict, sub: dict, lang: str,
                    pictures: list | None = None) -> tuple[Path, int]:
    """The text with its errors marked → (file, errors left out: they hold a hidden name that is not in the text)."""
    t = L[lang]
    names = privacy._name_re(privacy._name_parts(cls))
    left_out = 0
    _set_tone(cls.get("color"))
    doc = _new_doc()
    _heading(doc, f"{t['marked']} · {a['title']} · {student['name']}")
    text = clean(sub.get("transcript") or "")
    lines = text.splitlines() or [""]
    errors = sub.get("errors") or []
    # Each reported error belongs to exactly ONE place: the next unused occurrence of its
    # words, in reading order. (So a wrong "das" doesn't also mark a correct "das Brot".)
    starts, pos = [], 0
    for line in lines:
        starts.append(pos)
        pos += len(line) + 1
    cursor, taken, placed, unplaced = {}, [], {i: [] for i in range(len(lines))}, []
    for e in errors:
        q = clean(e["quote"]).strip()
        patterns = quote_patterns(q, names.pattern if names else "")
        free = (m for pat in patterns for m in pat.finditer(text, cursor.get(q.lower(), 0))
                if not any(a < m.end() and m.start() < b for a, b in taken))
        # no free place left: another error on the same words – both stand there
        m = next(free, None) or next((m for pat in patterns for m in pat.finditer(text)), None)
        if not m and privacy.MASK[0] in q:
            left_out += 1  # the AI reads ▇▇▇ for a name: never on the pupil's sheet
            continue
        e = _with_names(e, q, m, names)
        if not m:
            unplaced.append(e)  # counted, so it is listed all the same
            continue
        cursor[q.lower()] = m.end()
        taken.append((m.start(), m.end()))
        first = max(i for i, s in enumerate(starts) if s <= m.start())
        for ln in range(first, len(lines)):  # across a line end: underlined on both lines, its mark on the first
            if starts[ln] < m.end():
                placed[ln].append((max(m.start() - starts[ln], 0), min(m.end() - starts[ln], len(lines[ln])), e if ln == first else None))
    tb = _table(doc, len(lines), 3, [1.0, 13.8, 2.6])
    legend = []
    for i, (line, tr) in enumerate(zip(lines, tb.rows)):  # row by row: tb.cell() goes through the whole table each time
        nr, cell, right = tr.cells
        _cell(nr, str(i + 1), size=8, color=MUTED)
        cell.text = ""
        par = cell.paragraphs[0]
        par.paragraph_format.space_after = Pt(0)
        spans = sorted(placed[i], key=lambda s: s[0])
        pos, marks = 0, []
        for s, s2, e in spans:
            if s > pos:
                par.add_run(line[pos:s]).font.size = Pt(10.5)
            if s2 > pos:  # what another error has underlined already is not written twice
                r = par.add_run(line[max(s, pos):s2])
                r.font.size = Pt(10.5)
                r.underline = WD_UNDERLINE.WAVY
                r.bold = True
                pos = s2
            if e:
                marks.append(e["mark"])
                legend.append((i + 1, e))
        if pos < len(line):
            par.add_run(line[pos:]).font.size = Pt(10.5)
        _cell(right, " ".join(marks), bold=True, size=9)
    st = (sub.get("assessment") or {}).get("error_stats")
    if st:
        p = doc.add_paragraph()
        r = p.add_run(f"{st['total']} {t['stats']} · {grading.num_text(st['per100'], lang)} {t['per100']} · " +
                      " · ".join(f"{m} {n}" for m, n in st.get("by_mark", {}).items()))
        r.font.size, r.font.color.rgb = Pt(9), MUTED
    legend += [("–", e | {"note": " · ".join(x for x in (e.get("note"), t["unplaced"]) if x)}) for e in unplaced]
    if legend:
        _heading(doc, t["legend"])
        lg = _table(doc, len(legend) + 1, 4, [1.2, 1.4, 6.4, 8.4])
        for j, head in enumerate((t["line"], t["marks"], "→", "")):
            _cell(lg.cell(0, j), head, bold=True)
            _shade(lg.cell(0, j))
        for (ln, e), tr in zip(legend, list(lg.rows)[1:]):
            line, mark, change, note = tr.cells
            _cell(line, str(ln))
            _cell(mark, e["mark"], bold=True)
            _cell(change, f"{e['quote']} → {e['correction']}")
            _cell(note, e.get("note", ""), size=9, color=MUTED)
    if pictures:
        _heading(doc, t["originals"])
        for picture in pictures:
            doc.add_picture(picture, width=Cm(17))
    doc.save(path)
    return path, left_out


def page_with_ink(path: Path, ink: list[dict] | None):
    """The page photo with the teacher's pen strokes drawn in (same look as in the app)."""
    import io
    from .photos import draw_ink
    img = vault.open_image(path).convert("RGB")
    img.thumbnail((1700, 1700))
    buf = io.BytesIO()
    draw_ink(img, ink).save(buf, "JPEG", quality=82)
    buf.seek(0)
    return buf


# --------------------------------------------------------------------------- Excel overview

def overview_xlsx(path: Path, cls: dict, a: dict, scale: dict, lang: str) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    t = L[lang]
    tpl = a["template"]
    suggest = grading.suggestion_on(a)
    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\\/?*\[\]:]", "-", clean(a["title"]).replace("\n", " "))[:28].strip("' ") or "PenPal"  # Excel forbids \ / ? * [ ] :
    head = [t["pupil"]]
    content = next((b for b in tpl["blocks"] if b["kind"] == "parts"), None)
    for p in content["parts"] if content else []:
        name = p["title"] if p.get("levels") else p["id"]  # a grid criterion by its name (#44)
        head += [f"{name} ({p.get('unit', 'BE')}/{grading.num_text(p['max'], lang)})", f"{name} %"]
    scored = next((b for b in tpl["blocks"] if b["kind"] == "grades"), None)
    for p in scored["parts"] if scored else []:
        head.append(p["title"])
    used = {cid for p in (content["parts"] if content else []) for cid in p.get("criteria") or []}
    crit_defs = [c for c in tpl.get("criteria") or subjects.criteria_for(cls["subject"]) if c["id"] in used]
    for c in crit_defs:
        code = c["code"].get(lang) or c["code"]["en"]
        head += [f"{code} %", code]
    head += [t["total"] + " %", t["final"], t["confirmed"]]
    ws.append(clean([f"{cls['name']} · {a['title']} · {scale['name'][lang]}"]))
    ws.append(clean(head))
    grey = PatternFill("solid", fgColor=GREY)
    thin = Side(style="thin", color="BFBFBF")
    for c in ws[2]:
        c.font, c.fill = Font(bold=True), grey
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws["A1"].font = Font(bold=True, size=12)
    for s in cls["students"]:
        sub = a["submissions"].get(s["id"]) or {}
        ass = sub.get("assessment") or {}
        res = grading.shown_result(a, sub, scale, lang)  # ADR 0015; a withheld grade stays empty
        row = [s["name"]]
        for p in content["parts"] if content else []:
            r = res["parts"].get(p["id"])
            row += [r["points"] if r else None, (r["percent"] / 100) if r else None]
        for p in scored["parts"] if scored else []:
            row.append(grading.language_given((ass.get("language_scores") or {}).get(p["id"]), scale))
        for c in crit_defs:
            cr = (res.get("criteria") or {}).get(c["id"])
            row += [cr["percent"] / 100 if cr else None, cr["text"] if cr and cr.get("grade") else None]
        pct = (res["final"] or {}).get("percent") if res["final"] else None
        row += [(pct / 100) if pct is not None else None, None if not res["shown"] or res["withheld"] else res["shown"]["short"],
                t["yes"] if grading.teacher_confirmed(sub) else t["no"]]
        ws.append(clean(row))
    for col in ws.iter_cols(min_row=3):
        for c in col:
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
            if isinstance(c.value, float) and ws.cell(2, c.column).value and "%" in str(ws.cell(2, c.column).value):
                c.number_format = "0%"
    ws.column_dimensions["A"].width = 26
    for i in range(2, len(head) + 1):
        ws.column_dimensions[ws.cell(2, i).column_letter].width = 13
    ws.freeze_panes = "B3"
    # second sheet: Notenspiegel (grade distribution) as schools usually need it
    ov = grading.class_overview(tpl, a["submissions"], cls["students"], scale, suggest, lang)
    ns = wb.create_sheet("Notenspiegel" if lang == "de" else "Grade distribution")
    ns.append(clean([f"{cls['name']} · {a['title']}"]))
    ns["A1"].font = Font(bold=True, size=12)
    ns.append(["Note" if lang == "de" else "Grade", "Anzahl" if lang == "de" else "Count",
               t["confirmed"], "Bewertungsvorschlag" if lang == "de" else "Proposal"])
    for c in ns[2]:
        c.font, c.fill = Font(bold=True), grey
    for _, d in ov["distribution"]:
        ns.append([clean(d["text"]), d["confirmed"] + d["proposed"], d["confirmed"], d["proposed"]])
    ns.append([])
    ns.append([f"Ø ({ov['average_note']})" if ov["average_note"] else "Ø",
               ov["average"] if ov["average"] is not None else ov["average_text"]])
    if ov.get("figures_note"):  # median, best/weakest, percent hold proposals too (#125)
        ns.append([ov["figures_note"]])
    ns.append(["unter Bestehensgrenze" if lang == "de" else "below pass mark", ov["below_pass"]])
    if ov["without_grade"]:
        ns.append([grading.without_grade_text(ov["without_grade"], lang)])
    if ov["no_grade_text"]:  # every part weighted 0 (#64)
        ns.append([ov["no_grade_text"]])
    if ov["not_assessed_text"]:  # nobody silently missing (#32)
        ns.append([ov["not_assessed_text"]])
    ns.column_dimensions["A"].width = 26
    wb.save(path)
    return path
