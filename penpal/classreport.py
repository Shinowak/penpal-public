"""Class report as ONE PDF: an overview of the whole class first (key figures and charts – how the class did, which
tasks and expectations were hard, which language errors came up most), then every pupil's feedback sheet.

For the teacher (subject meeting, own analysis of the test), not for the pupils: the overview names no pupil.
Charts are drawn with Pillow (no extra library): bars in the class colour, proposals in grey.
Needs LibreOffice for the PDF – without it the overview stays a Word file and the caller says so.
"""

import io
import tempfile
from datetime import date
from pathlib import Path

from docx.enum.text import WD_BREAK
from docx.shared import Cm, Pt
from PIL import Image, ImageDraw, ImageFont

from . import export, grading
from .photos import FONT

T = {
    "de": {"title": "Klassenübersicht", "figures": "Kennzahlen", "assessed": "bewertet", "confirmed": "davon bestätigt",
           "avg": "Durchschnitt", "median": "Median", "passed": "bestanden", "below": "unter der Bestehensgrenze",
           "pct": "Ø Prozent", "dist": "Notenspiegel", "dist_note": "farbig: bestätigt · grau: Vorschlag, noch nicht bestätigt",
           "points_all": "Punkte: alle {n} Abgaben",
           "parts": "Aufgaben – erreicht im Durchschnitt", "criteria": "Kriterien – erreicht im Durchschnitt",
           "lang": "Sprache – häufigste Fehlerarten", "per100": "Ø {x} Fehler je 100 Wörter ({n} Texte)",
           "weak": "Oft nicht oder nur teilweise erfüllte Erwartungen", "weak_note": "Anteil der Arbeiten, in denen die Erwartung fehlte (teilweise = halb gezählt)",
           "sheets": "Rückmeldebögen", "none": "Noch keine Bewertung – die Übersicht füllt sich, sobald Arbeiten bewertet sind.",
           "foot": "Vorbereitet mit PenPal; die Noten setzt die Lehrkraft. Diese Übersicht nennt keine Namen.",
           "done": "Das haben KI und PenPal für dich erledigt", "done_note": "gezählt aus dieser Arbeit, nicht geschätzt",
           "d_read": "Seiten gelesen", "d_lines": "{l} Zeilen · {w} Wörter abgeschrieben", "d_sorted": "Seiten selbst zugeordnet",
           "d_of": "von {n}", "d_assessed": "Arbeiten bewertet", "d_checks": "Erwartungen geprüft", "d_errors": "Sprachfehler markiert",
           "d_comments": "Kommentare entworfen", "d_fair": "Fairness-Hinweise",
           "acc": "Genauigkeit – gemessen an deinen Korrekturen",
           "acc_note": "Was du unverändert übernommen hast – so genau ist PenPal derzeit bei dieser Art Arbeit, das ist bei der nächsten zu erwarten. In Klammern: Anzahl.",
           "r_ai": "Lesen: Handschrift (KI)", "r_turbo": "Lesen: Handschrift-Turbo", "r_apple": "Lesen: Texterkennung (Apple)",
           "r_os": "Lesen: Texterkennung des Computers", "r_detail": "Zeichen richtig", "lines_changed": "{c} % der Zeilen von dir geändert",
           "m_expectations": "Erwartungen richtig eingeschätzt", "m_points": "Punkte übernommen", "m_errors": "Sprachfehler zutreffend",
           "m_comments": "Kommentare unverändert", "m_grade": "Notenvorschlag übernommen", "acc_none": "Noch nichts zu messen – dafür braucht es geprüfte Texte und bestätigte Bewertungen.",
           "learn": "Gelernt aus dieser Arbeit", "learn_obs": "{n} Unterschiede zwischen Vorschlag und deiner Entscheidung notiert, {u} davon schon in Regeln eingeflossen.",
           "a_reading": "Lesen", "a_errors": "Sprachfehler", "a_marking": "Bewerten", "a_feedback": "Rückmeldung",
           "learn_rules": "Regeln aus dieser Arbeit:", "learn_active": "PenPal arbeitet in diesem Fach jetzt mit {n} Regeln.", "learn_new": "neu, wartet auf deine Freigabe",
           "turbo": "Handschrift-Turbo (Kraken)", "turbo_acc": "Liest derzeit {a} % der Zeichen richtig, trainiert mit {n} Zeilen.",
           "turbo_none": "Noch nicht trainiert – das geschieht von selbst, sobald genug geprüfte Zeilen da sind.", "turbo_here": "Diese Arbeit liefert {n} geprüfte Zeilen zum Trainieren.",
           "turbo_party": "Im letzten Training dazu {n} von party gelesene, noch nicht bestätigte Zeilen – gemessen wird nur an bestätigten.",
           "turbo_hist": "Verlauf: Zeichen richtig nach jedem Training"},
    "en": {"title": "Class overview", "figures": "Key figures", "assessed": "assessed", "confirmed": "of these confirmed",
           "avg": "Average", "median": "Median", "passed": "passed", "below": "below the pass mark",
           "pct": "Avg. percent", "dist": "Grade distribution", "dist_note": "coloured: confirmed · grey: proposal, not yet confirmed",
           "points_all": "Points: all {n} submissions",
           "parts": "Tasks – achieved on average", "criteria": "Criteria – achieved on average",
           "lang": "Language – most frequent kinds of error", "per100": "avg. {x} errors per 100 words ({n} texts)",
           "weak": "Expectations often missed or only partly met", "weak_note": "share of the papers where the expectation was missing (partly = counted half)",
           "sheets": "Feedback sheets", "none": "No assessment yet – the overview fills as soon as work is assessed.",
           "foot": "Prepared with PenPal; the grades are set by the teacher. This overview names no pupil.",
           "done": "What the AI and PenPal did for you", "done_note": "counted from this assignment, not estimated",
           "d_read": "pages read", "d_lines": "{l} lines · {w} words transcribed", "d_sorted": "pages sorted by PenPal",
           "d_of": "of {n}", "d_assessed": "papers assessed", "d_checks": "expectations checked", "d_errors": "language errors marked",
           "d_comments": "comments drafted", "d_fair": "fairness notes",
           "acc": "Accuracy – measured against your corrections",
           "acc_note": "What you kept unchanged – how accurate PenPal currently is with this kind of work, what to expect next time. In brackets: count.",
           "r_ai": "Reading: handwriting (AI)", "r_turbo": "Reading: Handschrift-Turbo", "r_apple": "Reading: text recognition (Apple)",
           "r_os": "Reading: the computer's text recognition", "r_detail": "characters right", "lines_changed": "{c} % of lines changed by you",
           "m_expectations": "expectations judged right", "m_points": "points kept", "m_errors": "language errors correct",
           "m_comments": "comments unchanged", "m_grade": "grade proposal kept", "acc_none": "Nothing to measure yet – that needs checked texts and confirmed assessments.",
           "learn": "Learnt from this assignment", "learn_obs": "{n} differences between proposal and your decision noted, {u} already turned into rules.",
           "a_reading": "reading", "a_errors": "language errors", "a_marking": "marking", "a_feedback": "feedback",
           "learn_rules": "Rules from this assignment:", "learn_active": "PenPal now works with {n} rules in this subject.", "learn_new": "new, waiting for your approval",
           "turbo": "Handschrift-Turbo (Kraken)", "turbo_acc": "Currently reads {a} % of characters right, trained on {n} lines.",
           "turbo_none": "Not trained yet – it trains by itself once there are enough checked lines.", "turbo_here": "This assignment gives {n} checked lines for training.",
           "turbo_party": "In the last training also {n} lines read by party, not confirmed yet – measured on confirmed lines only.",
           "turbo_hist": "History: characters right after each training"},
}

INK, MUTED, GRID, PROP = (26, 26, 26), (107, 107, 107), (225, 225, 225), (200, 200, 200)
S = 2  # drawn at twice the size: sharp in print


def _rgb(color: str | None) -> tuple[int, int, int]:
    c = (color or "").lstrip("#")
    try:
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if len(c) == 6 else INK
    except ValueError:
        return INK


def _font(size: int, bold: bool = False):
    try:
        f = ImageFont.truetype(str(FONT), size * S)
        if bold:
            try:
                f.set_variation_by_axes([700])
            except Exception:  # noqa: BLE001 – a static font: regular weight
                pass
        return f
    except OSError:
        return ImageFont.load_default()


def _png(img: Image.Image) -> io.BytesIO:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


def _fit(d: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    if d.textlength(text, font=font) <= width:
        return text
    while text and d.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def columns(rows: list[tuple[str, int, int]], color) -> Image.Image:
    """Grade distribution: one column per grade, confirmed (class colour) and proposed (grey) stacked."""
    w, h, pad, base = 760 * S, 230 * S, 34 * S, 30 * S
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f, fb = _font(11), _font(11, True)
    top = max([c + p for _, c, p in rows] + [1])
    n = max(len(rows), 1)
    slot = (w - 2 * pad) / n
    bw = min(slot * 0.62, 46 * S)
    ch = h - base - 22 * S
    d.line([(pad, h - base), (w - pad, h - base)], fill=GRID, width=S)
    for i, (label, conf, prop) in enumerate(rows):
        x = pad + slot * i + (slot - bw) / 2
        y0 = h - base
        for k, col in ((conf, color), (prop, PROP)):
            if k:
                y1 = y0 - k / top * ch
                d.rectangle([x, y1, x + bw, y0], fill=col)
                y0 = y1
        if conf + prop:
            num = str(conf + prop)
            d.text((x + bw / 2 - d.textlength(num, font=fb) / 2, y0 - 16 * S), num, font=fb, fill=INK)
        lab = _fit(d, str(label), f, int(slot))
        d.text((x + bw / 2 - d.textlength(lab, font=f) / 2, h - base + 7 * S), lab, font=f, fill=MUTED)
    return img


def bars(rows: list[tuple[str, float, str]], color, label_w: int = 300) -> Image.Image:
    """Horizontal bars: label · bar (0–100 %) · value."""
    row_h, w = 26 * S, 760 * S
    img = Image.new("RGB", (w, row_h * max(len(rows), 1) + 6 * S), "white")
    d = ImageDraw.Draw(img)
    f, fb = _font(11), _font(11, True)
    lw, vw = label_w * S, 70 * S
    track = w - lw - vw - 12 * S
    for i, (label, pct, value) in enumerate(rows):
        y = i * row_h + 4 * S
        d.text((4 * S, y + 4 * S), _fit(d, label, f, lw - 14 * S), font=f, fill=INK)
        x0 = lw
        d.rounded_rectangle([x0, y + 4 * S, x0 + track, y + row_h - 8 * S], radius=3 * S, fill=(242, 242, 242))
        if pct > 0:
            d.rounded_rectangle([x0, y + 4 * S, x0 + max(track * min(pct, 100) / 100, 4 * S), y + row_h - 8 * S], radius=3 * S, fill=color)
        d.text((x0 + track + 10 * S, y + 4 * S), value, font=fb, fill=INK)
    return img


def line(points: list[tuple[str, float]], color, lang: str) -> Image.Image:
    """A small line chart (0–100 %): how a value developed, e.g. the Turbo's accuracy after each training."""
    w, h, pad, base = 760 * S, 170 * S, 40 * S, 26 * S
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f, fb = _font(10), _font(10, True)
    lo = max(0, min(v for _, v in points) - 10) if points else 0
    ys = lambda v: h - base - (v - lo) / max(100 - lo, 1) * (h - base - 20 * S)
    for g in (lo, (lo + 100) / 2, 100):
        d.line([(pad, ys(g)), (w - pad, ys(g))], fill=GRID, width=S)
        d.text((0, ys(g) - 7 * S), f"{round(g)} %", font=f, fill=MUTED)
    n = max(len(points) - 1, 1)
    xy = [(pad + 20 * S + (w - 2 * pad - 40 * S) * i / n, ys(v)) for i, (_, v) in enumerate(points)]
    if len(xy) > 1:
        d.line(xy, fill=color, width=3 * S, joint="curve")
    for (x, y), (lab, v) in zip(xy, points):
        d.ellipse([x - 5 * S, y - 5 * S, x + 5 * S, y + 5 * S], fill=color)
        v = grading.num_text(v, lang)
        d.text((x - d.textlength(v, font=fb) / 2, y - 20 * S), v, font=fb, fill=INK)
        d.text((x - d.textlength(lab, font=f) / 2, h - base + 6 * S), lab, font=f, fill=MUTED)
    return img


def overview_doc(path: Path, cls: dict, a: dict, scale: dict, lang: str) -> Path:
    """The overview pages as a Word file (charts as pictures), ending with a page break."""
    t = T.get(lang, T["en"])
    tpl = a["template"]
    ov = grading.class_overview(tpl, a["submissions"], cls["students"], scale, grading.suggestion_on(a), lang)
    without = " · ".join(x for x in (
        grading.without_grade_text(ov["without_grade"], lang) if ov["without_grade"] else None,
        ov["not_assessed_text"]) if x) or None
    color = _rgb(cls.get("color"))
    export._set_tone(cls.get("color"))
    doc = export._new_doc()
    head = doc.add_paragraph()
    r = head.add_run(export.clean(f"{t['title']} · {cls['name']} · {a['title']}"))
    r.bold, r.font.size, r.font.color.rgb = True, Pt(15), export._tone["head"]
    sub = doc.add_paragraph()
    r = sub.add_run(export.clean(f"{a.get('date') or date.today().isoformat()} · {scale['name'].get(lang) or scale['name'].get('en', '')}"))
    r.font.size, r.font.color.rgb = Pt(9), export.MUTED

    def chart(title, img, note=None):  # heading, note and chart stay on one page
        export._heading(doc, title)
        doc.paragraphs[-1].paragraph_format.keep_with_next = True
        if note:
            np_ = doc.add_paragraph()
            np_.paragraph_format.keep_with_next = True
            rr = np_.add_run(note)
            rr.font.size, rr.font.color.rgb = Pt(8.5), export.MUTED
        doc.add_picture(_png(img), width=Cm(17))

    if not ov["n"]:  # no grade yet – the task points below still count every work (#73)
        doc.add_paragraph(" · ".join(x for x in (ov["no_grade_text"], without) if x) or t["none"])  # every part weighted 0: the reason (#64)
    else:
        figures = [(t["assessed"], f"{ov['n']}", f"{t['confirmed']} {ov['confirmed']}"),
                   (t["avg"] + (f" ({ov['average_note']})" if ov["average_note"] else ""), ov["average_text"] or "–", f"{t['median']} {ov['median_text'] or '–'}"),
                   (t["passed"], f"{ov['passed']}", f"{ov['below_pass']} {t['below']}"),
                   (t["pct"], f"{ov['percent_avg']} %" if ov.get("percent_avg") is not None else "–", "")]
        tb = export._table(doc, 2, len(figures), [4.3] * len(figures))
        for i, (lab, big, small) in enumerate(figures):
            export._cell(tb.cell(0, i), lab, bold=True, size=8.5)
            export._shade(tb.cell(0, i))
            c = tb.cell(1, i)
            export._cell(c, big, bold=True, size=18)
            if small:
                rr = c.add_paragraph().add_run(small)
                rr.font.size, rr.font.color.rgb = Pt(8.5), export.MUTED
        if ov.get("figures_note"):  # the other figures hold proposals as well (#125)
            rr = doc.add_paragraph().add_run(ov["figures_note"])
            rr.font.size, rr.font.color.rgb = Pt(8.5), export.MUTED
        rows = [(d["text"], d["confirmed"], d["proposed"]) for _, d in ov["distribution"]]
        chart(t["dist"], columns(rows, color), " · ".join(x for x in (t["dist_note"], ov["no_grade_text"], without) if x))
    if ov.get("part_stats"):
        part_bars = [(p["id"] if p["title"] in ("", p["id"]) else f"{p['id']} {p['title']}", p["percent"], f"{p['percent']} %")
                     for p in ov["part_stats"]]
        chart(t["parts"], bars(part_bars, color), t["points_all"].format(n=ov["points_n"]) if without else None)
    crit = ov.get("criteria") or {}
    if crit:
        from . import subjects
        defs = tpl.get("criteria") or subjects.criteria_for(cls["subject"])
        pick = lambda d: (d or {}).get(lang) or (d or {}).get("en") or ""
        names = {c["id"]: " · ".join(x for x in (pick(c.get("code")), pick(c.get("name"))) if x) or c["id"] for c in defs}
        chart(t["criteria"], bars([(names.get(k, k), v["percent"], f"{v['percent']} %") for k, v in crit.items()], color))
    lg = ov.get("language")
    if lg and lg.get("marks"):
        top = max(k for _, k in lg["marks"])
        from . import subjects
        known = {}
        for m in [*subjects.MARKS_EN, *subjects.MARKS_DE, *subjects.marks_for(cls["subject"])]:
            known[m["code"]] = m.get(lang) or m.get("en") or ""
        chart(t["lang"], bars([(f"{m} · {known[m]}" if known.get(m) else m, k / top * 100, str(k)) for m, k in lg["marks"]], color, 220),
              t["per100"].format(x=grading.num_text(lg["per100"], lang), n=lg["n"]))
    if ov.get("weak"):
        chart(t["weak"], bars([(f"{w['part']}: {w['expectation']}", w["rate"], f"{w['rate']} %") for w in ov["weak"]], color, 420),
              t["weak_note"])
    _penpal_part(doc, t, cls, a, scale, color, ov, lang)
    foot = doc.add_paragraph()
    rr = foot.add_run(t["foot"])
    rr.font.size, rr.font.color.rgb = Pt(8), export.MUTED
    foot.add_run().add_break(WD_BREAK.PAGE)
    doc.save(path)
    return path


def merge_pdfs(parts: list[Path], dest: Path) -> Path:
    import pypdfium2 as pdfium
    out = pdfium.PdfDocument.new()
    for p in parts:
        src = pdfium.PdfDocument(str(p))
        try:
            out.import_pages(src)
        finally:
            src.close()
    out.save(str(dest))
    out.close()
    return dest


def class_pdf(dest: Path, cls: dict, a: dict, scale: dict, lang: str, sheets: list[Path],
              stop=lambda: False) -> tuple[Path | None, list[Path]]:
    """Overview + the given feedback sheets (Word files, in class-list order) → one PDF at dest, and the sheets that
    are not in it (not converted). (None, all of them) without LibreOffice – the overview is then a Word file next to dest."""
    with tempfile.TemporaryDirectory(prefix="penpal-class-") as tmp:
        tmp = Path(tmp)
        ov = overview_doc(tmp / "0-overview.docx", cls, a, scale, lang)
        copies = [ov]
        for i, s in enumerate(sheets, 1):  # numbered copies: names with the same stem cannot collide
            c = tmp / f"{i}.docx"
            c.write_bytes(s.read_bytes())
            copies.append(c)
        pdfs = export.to_pdfs(copies, tmp, timeout=export.pdf_timeout(len(copies)), stop=stop)
        if ov not in pdfs:
            (dest.with_suffix(".docx")).write_bytes(ov.read_bytes())
            return None, sheets
        missing = [s for s, c in zip(sheets, copies[1:]) if c not in pdfs]
        return merge_pdfs([pdfs[c] for c in copies if c in pdfs], dest), missing


def _penpal_part(doc, t, cls, a, scale, color, ov, lang: str) -> None:
    """What PenPal did, how accurate it was here, what it learnt, how the Turbo developed."""
    import time as _t
    from . import quality

    def head(title, note=None):
        export._heading(doc, title).paragraph_format.keep_with_next = True
        if note:
            np_ = doc.add_paragraph()
            np_.paragraph_format.keep_with_next = True
            rr = np_.add_run(note)
            rr.font.size, rr.font.color.rgb = Pt(8.5), export.MUTED

    def small(text, muted=False):
        rr = doc.add_paragraph().add_run(text)
        rr.font.size = Pt(9.5)
        if muted:
            rr.font.color.rgb = export.MUTED

    # 1) the work done – counted
    w = quality.work_done(a)
    cells = [(w["pages_read"], t["d_read"], t["d_lines"].format(l=w["lines"], w=w["words"])),
             (w["auto_sorted"], t["d_sorted"], t["d_of"].format(n=w["pages"])),
             (w["assessed"], t["d_assessed"], ""), (w["checks"], t["d_checks"], ""),
             (w["errors"], t["d_errors"], ""), (w["comments"], t["d_comments"], "")]
    cells.append((w["fairness"], t["d_fair"], ""))
    cells = [c for c in cells if c[0]]  # nothing done of a kind: not listed
    head(t["done"], t["done_note"])
    cols = min(4, max(len(cells), 1))
    rows = (len(cells) + cols - 1) // cols
    tb = export._table(doc, rows, cols, [17.2 / cols] * cols)
    for i, (num, lab, sub) in enumerate(cells):
        c = tb.cell(i // cols, i % cols)
        export._cell(c, str(num), bold=True, size=16)
        rr = c.add_paragraph().add_run(lab)
        rr.font.size = Pt(8.5)
        if sub:
            rr = c.add_paragraph().add_run(sub)
            rr.font.size, rr.font.color.rgb = Pt(8), export.MUTED

    # 2) accuracy – measured against the teacher's final version
    rd = quality.reading(a)

    mk = quality.marking(a, lambda ass: grading.checklist_grade(a["template"], ass, scale))
    rows = [(t["r_" + k] + f" ({v['lines']})", v["accuracy"], f"{grading.num_text(v['accuracy'], lang)} %") for k, v in rd.items()]
    rows += [(t["m_" + k] + f" ({v['n']})", v["pct"], f"{v['pct']} %") for k, v in mk.items()]
    head(t["acc"], t["acc_note"])
    if rows:
        doc.add_picture(_png(bars(rows, color, 330)), width=Cm(17))
        for k, v in rd.items():
            if v.get("changed") is not None:
                small(f"{t['r_' + k]}: {t['lines_changed'].format(c=v['changed'])}", True)
    else:
        small(t["acc_none"], True)

    # 3) learnt
    ln = quality.learned(a, cls["subject"])
    head(t["learn"])
    small(t["learn_obs"].format(n=ln["observations"], u=ln["used"]))
    if ln["areas"]:
        top = max(ln["areas"].values())
        doc.add_picture(_png(bars([(t.get("a_" + k, k), v / top * 100, str(v)) for k, v in sorted(ln["areas"].items(), key=lambda kv: -kv[1])],
                                  color, 160)), width=Cm(17))
    if ln["rules_here"]:
        small(t["learn_rules"])
        for r in ln["rules_here"][:8]:
            par = doc.add_paragraph(style="List Bullet")
            rr = par.add_run(f"[{t.get('a_' + r['area'], r['area'])}] {export.clean(r['text'])}" + ("" if r["active"] else f" ({t['learn_new']})"))
            rr.font.size = Pt(9)
    small(t["learn_active"].format(n=ln["rules_active"]), True)

    # 4) the Turbo (Kraken)
    tu = quality.turbo(a)
    head(t["turbo"])
    small((t["turbo_acc"].format(a=grading.num_text(tu['accuracy'], lang), n=tu["trained_lines"]) if tu["accuracy"] else t["turbo_none"]))
    small(t["turbo_here"].format(n=tu["lines_here"]), True)
    if tu["party_lines"]:
        small(t["turbo_party"].format(n=tu["party_lines"]), True)
    if len(tu["history"]) >= 2:
        head(t["turbo_hist"])
        doc.add_picture(_png(line([(_t.strftime("%d.%m.", _t.localtime(h["at"])), h["accuracy"]) for h in tu["history"]], color, lang)), width=Cm(17))
