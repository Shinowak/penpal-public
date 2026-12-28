"""Feedback from testers: notes while testing (operation, workflow, errors, other) and one report to send by mail.

Everything stays on this computer until the tester sends the report themselves. The report never contains pupils'
names: every name from every class list is replaced before anything is written (notes, log, screenshots stay
as the tester chose them – a hint asks to take screenshots in private mode)."""
from __future__ import annotations

import io
import json
import platform
import re
import sys
import time
from pathlib import Path

from . import APP_NAME, VERSION, config, library, privacy, vault

KINDS = ("ui", "ux", "bug", "other")
# Where testers' reports go (#17, the teacher's choice): a mail the tester writes and sends themselves.
FEEDBACK_MAIL = "shinoodle1@pm.me"


def mail_link(report_name: str, lang: str = "de") -> str:
    """A mailto link to the feedback address: subject with the version, a short text that names the report to attach.
    Opens the tester's own mail program – nothing is sent without them."""
    from urllib.parse import quote
    de = lang == "de"
    subject = f"PenPal {VERSION} – " + ("Rückmeldung aus dem Test" if de else "feedback from testing")
    body = (f"Hallo,\n\nanbei meine Rückmeldung aus dem Test von PenPal {VERSION}.\n"
            f"Bitte den Bericht „{report_name}“ aus dem geöffneten Ordner anhängen.\n\n" if de else
            f"Hello,\n\nhere is my feedback from testing PenPal {VERSION}.\n"
            f"Please attach the report “{report_name}” from the folder that was opened.\n\n")
    return f"mailto:{FEEDBACK_MAIL}?subject={quote(subject)}&body={quote(body)}"


def _file() -> Path:
    d = library.root() / "rueckmeldungen"
    d.mkdir(exist_ok=True)
    return d / "notizen.json"


def notes() -> list[dict]:
    """Through the vault like all PenPal data: still readable after encryption was switched on (#34)."""
    f = _file()
    if not f.exists():
        return []
    try:
        return json.loads(vault.read_text(f))
    except ValueError as e:  # never start an empty list over the tester's notes
        raise OSError(f"tester notes not readable: {f}") from e


def _save(rows: list[dict]) -> None:
    tmp = _file().with_suffix(".tmp")
    vault.write_text(tmp, json.dumps(rows, ensure_ascii=False, indent=1))
    tmp.replace(_file())


def add(note: dict) -> list[dict]:
    rows = notes()
    rows.append({"id": library.new_id(), "at": time.strftime("%Y-%m-%d %H:%M"),
                 "kind": note.get("kind") if note.get("kind") in KINDS else "other",
                 "where": (note.get("where") or "").strip()[:200], "text": (note.get("text") or "").strip()[:5000],
                 "severity": max(1, min(3, int(note.get("severity") or 2))), "image": note.get("image") or None,
                 # names on a picture cannot be hidden like in the text: only the tester can confirm there are none
                 "image_ok": bool(note.get("image") and note.get("image_ok"))})
    _save(rows)
    return rows


def delete(note_id: str) -> list[dict]:
    rows = [r for r in notes() if r["id"] != note_id]
    _save(rows)
    return rows


def _hide_names(text: str) -> str:
    """Every pupil name of every class → '▇▇▇' (also in log lines and notes)."""
    parts = sorted({p for c in library.list_classes() for p in privacy._name_parts(library.get_class(c["id"]))}, key=len, reverse=True)
    from .documents import clean  # the log can hold control characters, Word cannot
    return privacy.mask_shown(clean(text), parts)   # also inside file names in the log ("Lena_Schmidt.jpg")


# Files and folders of the teacher's in the log: their names may hold a pupil's, also of a class deleted since, which no
# list knows any more (#239). Where such a name ends cannot be told (spaces, brackets, apostrophes, no ending), so the
# line is hidden from the path up to the next ': ' – and from the one before it where the path has no clear beginning.
_CODE = re.compile(r"""\s*File "[^"]*\.py", line \d+""")                    # PenPal's own code in a crash report
_HARMLESS = re.compile(r"https?://\S+|(?<![\w/.])\d+/\d+(?![\w/.])")       # addresses, '3/4 pages'
_BEGINS = re.compile(r"""(?:^|(?<=[\s'"(\[=,]))(?:[A-Za-z]:)?[/\\~]""")
_SLASH_OR_ENDING = re.compile(r"[/\\]|\.(?!py\b)[A-Za-z]\w{1,9}(?![\w(])")
_NAMED = re.compile(r"(\b(?:no preview for|cannot open|unreadable) ).*")   # PenPal's messages about one file
_NAMED_LIST = re.compile(r"(\bnot converted: ).*")


def _hide_files(text: str) -> str:
    out, code = [], False
    for line in text.split("\n"):
        if _CODE.match(line) or code and line.startswith("    "):  # a place in the code and the code line below it
            code = True
            out.append(line)
            continue
        code = False
        out.append(": ".join(_hide_file(x) for x in _NAMED_LIST.sub(r"\1" + privacy.MASK, line).split(": ")))
    return "\n".join(out)


def _hide_file(part: str) -> str:
    if named := _NAMED.search(part):
        return part[:named.end(1)] + privacy.MASK
    if not _SLASH_OR_ENDING.search(_HARMLESS.sub("", part)):
        return part
    begins, first = _BEGINS.search(part), re.search(r"[/\\]", part)
    # a folder without a beginning ('Test Lena (ab12)/assignment.json') or a bare file name: all of it
    clear = begins and first and first.start() < begins.end()
    return (part[:begins.start()] if clear else "") + privacy.MASK


def _log_tail(max_lines: int = 400) -> str:
    try:
        lines = config.log_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-max_lines:])


def _for_word(img: str) -> io.BytesIO:
    """The picture as PNG: Word takes no WebP, which the picker offers."""
    from PIL import Image
    out = io.BytesIO()
    with Image.open(io.BytesIO(vault.read_bytes(img))) as im:
        im.convert("RGB").save(out, "PNG")
    out.seek(0)
    return out


def report(dest_dir: Path, lang: str = "de", hardware: dict | None = None, models: dict | None = None) -> Path:
    """One Word document: computer and models, all notes (grouped by kind, most serious first), the end of the
    program log – names hidden throughout; pictures only where the tester confirmed they show no names. Returns the file."""
    import docx
    from docx.shared import Pt
    de = lang == "de"
    T = {"title": "PenPal – Rückmeldung aus dem Test" if de else "PenPal – feedback from testing",
         "system": "Rechner und Einstellungen" if de else "Computer and settings",
         "notes": "Notizen" if de else "Notes", "log": "Programmprotokoll (Ende, Namen unkenntlich)" if de else "Program log (end, names hidden)",
         "none": "Keine Notizen." if de else "No notes.",
         "img_out": "Bild nicht eingefügt (nicht bestätigt, dass keine Namen darauf stehen)" if de
                    else "Picture left out (not confirmed to show no names)",
         "img_bad": "Bild nicht eingefügt (nicht lesbar)" if de else "Picture left out (cannot be read)",
         "kind": {"ui": "Bedienung" if de else "Operation", "ux": "Ablauf" if de else "Workflow",
                  "bug": "Fehler" if de else "Error", "other": "Sonstiges" if de else "Other"},
         "sev": {1: "egal" if de else "minor", 2: "stört" if de else "annoying", 3: "hält mich auf" if de else "blocks me"}}
    d = docx.Document()
    d.add_heading(T["title"], level=1)
    d.add_paragraph(time.strftime("%Y-%m-%d %H:%M"))
    d.add_heading(T["system"], level=2)
    hw = hardware or {}
    info = [f"{APP_NAME} {VERSION}", f"{platform.system()} {platform.release()} ({platform.machine()}), Python {sys.version.split()[0]}",
            f"RAM {hw.get('ram_gb', '?')} GB · {hw.get('gpu') or hw.get('accel', '?')} · VRAM {hw.get('vram_gb', '?')} GB"]
    info += [f"{k}: {v}" for k, v in (models or {}).items() if v]
    for line in info:
        d.add_paragraph(line, style="List Bullet")
    d.add_heading(T["notes"], level=2)
    rows = sorted(notes(), key=lambda r: (KINDS.index(r["kind"]), -r["severity"], r["at"]))
    if not rows:
        d.add_paragraph(T["none"])
    for r in rows:
        p = d.add_paragraph()
        p.add_run(f"{T['kind'][r['kind']]} · {T['sev'][r['severity']]} · {r['at']}").bold = True
        if r.get("where"):
            p.add_run(f" · {_hide_names(r['where'])}")
        d.add_paragraph(_hide_names(r["text"]))
        img = r.get("image")
        if img and not r.get("image_ok"):  # the report leaves the school: never a picture that may show names
            d.add_paragraph().add_run(T["img_out"]).italic = True  # without its file name – that may be a pupil's
        elif img:
            try:
                d.add_picture(_for_word(img), width=docx.shared.Cm(15))
            except Exception:  # noqa: BLE001 – missing or no picture: the reader of the report is told
                d.add_paragraph().add_run(T["img_bad"]).italic = True
    d.add_heading(T["log"], level=2)
    para = d.add_paragraph(_hide_names(_hide_files(_log_tail())))
    for run in para.runs:
        run.font.size = Pt(7)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = library.unique_path(dest_dir / f"PenPal-Rueckmeldung-{time.strftime('%Y-%m-%d')}.docx")
    d.save(out)
    return out
