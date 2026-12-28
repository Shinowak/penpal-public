"""What the assistant knows about PenPal (#231): the five sections of an assignment with their functions, and what is
missing before the next one. Names in „…“ are the window's own labels – tests/test_app_help.py checks that they exist and
that no section and no main function is left out."""
from . import library

# the sections by the window's id, in the words of the window
SECTIONS = {
    "de": {"setup": "Arbeit & Kriterien", "subs": "Abgaben", "texts": "Texte prüfen", "assess": "Bewerten", "export": "Ausgeben & Drucken"},
    "en": {"setup": "Assignment & criteria", "subs": "Submissions", "texts": "Check texts", "assess": "Assess", "export": "Output & print"},
}

HELP = {
    "de": {
        "setup": """„Deine Vorgaben“ rechts: worauf es ankommt, „Strenge“ und „Ton“. Aufgaben mit Aufgabenstellung und Höchstpunkten; der Erwartungshorizont wird aus einer Datei eingelesen, selbst eingetragen oder
von der KI entworfen. Ohne Höchstpunkte schlägt die KI keine Punkte vor. Aufgabenmaterial (Quellen, Daten) dient der Faktenprüfung und
gibt keine Punkte. Lehrplanbezug: Die KI schlägt vor, die Lehrkraft prüft. Je Aufgabe lässt sich gründliches Nachdenken einschalten.
Sprachen an Europäischen Schulen: „Amtliches Raster“ wählt eines der Raster mit Punkten aus dem Lehrplan; es lässt sich ändern.
Schalter für Sprachfehler und für Zeichnungen, die am Foto bewertet werden. „Schnellkorrektur“ (neue Arbeit): Dateien und ein Satz
Vorgaben genügen, der Rest wird vorbereitet.""",
        "subs": """Fotos, Scan-PDFs oder getippte Dateien hinzufügen, mehrere auf einmal. Die Seiten werden gelesen und den Schüler:innen zugeordnet (Name
auf der Seite, sonst Handschrift und Reihenfolge); unsichere Seiten bleiben offen und werden von Hand zugeordnet. Gelöschte Seiten
liegen 30 Tage im „Papierkorb“ der Arbeit. „Alle Fotos“ in der Seitenleiste sammelt Fotos, die noch zu keiner Arbeit gehören.""",
        "texts": """Den gelesenen Text Zeile für Zeile mit dem Foto vergleichen, korrigieren und als geprüft markieren. „Zeile neu lesen“, „Diese Seite neu
lesen“ und „Ganze Klasse neu lesen“ lesen noch einmal; geprüfte und selbst getippte Texte bleiben. Korrekturen aus dem Zusammenhang
sind markiert und lassen sich einzeln zurücknehmen. Rechtschreibfehler in
Handschrift verbessert die KI beim Lesen oft noch von selbst: Rechtschreibung lässt sich deshalb nicht zuverlässig prüfen, zur Bewertung der
Sprache taugt PenPal noch nicht. Bei handschriftlichen Abgaben markiert die KI keine Sprachfehler und schlägt weder Abzug noch
Sprachnote vor; die Lehrkraft beurteilt Sprache am Foto und trägt sie ein. Getippte Texte sind nicht betroffen. Aus bestätigten Zeilen lernt der „Handschrift-Turbo“.""",
        "assess": """Ohne „Deine Vorgaben“ (Abschnitt „Arbeit & Kriterien“) wird nicht bewertet; „ändern“ in der Zeile oben führt dorthin. „Deine erste Einschätzung“ (Note oder Stichworte) kommt vor dem
Bewertungsvorschlag, danach steht dort, wo beide abweichen. Die KI schlägt je Aufgabe Häkchen, Punkte und Begründung nach dem
Erwartungshorizont vor; alles ist änderbar, was die Lehrkraft geändert hat, bleibt beim neuen Bewerten. Erst das Bestätigen macht eine
Note gültig. „Nachdenken“ stellt ein, wie lange die KI überlegt. „Nach Aufgabe“ zeigt eine Aufgabe für alle untereinander. „Anonym“
verbirgt die Namen beim Bewerten. „Einheitlichkeit prüfen“ vergleicht die Urteile aller Abgaben samt Begründung. „Zweite Meinung“
(Einstellungen, KI-Modell; zunächst aus): Ein anderes Modell hakt nach dem Bewerten dieselben Erwartungen ab und ändert nichts; wo es
anders urteilt, wählt die Lehrkraft „Übernehmen“ oder „Beibehalten“. „Ganze Klasse neu
bewerten“ und „Deine Textbausteine“ helfen bei vielen Arbeiten. Jede Abgabe hat ihr eigenes Gespräch mit dem Assistenten.""",
        "export": """Auswählen, dann „Ausgeben“ unten rechts: „Klassen-PDF“ (Übersicht mit Statistik, dann alle Bögen), „Rückmeldebogen je Schüler:in“ (Word, auf Wunsch auch PDF), „Text mit
Korrekturzeichen“ (Word) und „Übersichtstabelle“ (Excel). Geht nur mit sichtbaren Namen. Nicht bestätigte Bewertungen werden vorher
genannt.""",
        "": """Schloss oben: Namen verborgen (Pseudonyme wie S-07) oder nach der PIN sichtbar. Die KI erhält nie Namen.
„Gelerntes“: Aus Korrekturen entstehen Vorschläge für Regeln (mindestens zwei Belege), die Lehrkraft nimmt sie an, ändert oder löscht sie.
Lehrplan der Klasse: „Aktuellen Lehrplan holen“ oder eine Datei hochladen.
„Live ansehen“ zeigt, was die KI gerade erhält und schreibt. Der Schalter in der Mitte der oberen Leiste schaltet die KI ein und aus.
„Rückgängig“ (Strg+Z) nimmt Änderungen zurück; frühere Stände der Klasse lassen sich zurückholen. Alles läuft auf diesem Computer.""",
    },
    "en": {
        "setup": """“Your guidance” on the right: what matters, “Strictness” and “Tone”. Tasks with their wording and maximum points; the marking scheme is read from a file, typed in or drafted by the AI. Without maximum
points the AI proposes none. Task material (sources, data) serves to check facts and gives no points. Curriculum reference: the AI
proposes, the teacher checks. Thorough thinking can be switched on per task.
Languages at European Schools: “Official grid” chooses one of the grids with points from the syllabus; it can be changed.
Switches for language errors and for drawings assessed from
the photo. “Quick marking” (new assignment): files and one sentence of guidance are enough, the rest is prepared.""",
        "subs": """Add photos, scan PDFs or typed files, several at once. The pages are read and matched to the pupils (name on the page, else handwriting
and order); uncertain pages stay open and are assigned by hand. Deleted pages stay in the assignment's “Bin” for 30 days. “All photos” in
the side bar collects photos that belong to no assignment yet.""",
        "texts": """Compare the text that was read with the photo line by line, correct it and mark it as checked. “Read line again”, “Read this page again”
and “Read the whole class again” read once more; checked and typed texts stay. Corrections from the context are marked and can be taken
back one by one. While reading handwriting the AI often still corrects spelling mistakes by itself: spelling cannot be
checked reliably, PenPal is not yet suited to assessing language. In handwritten work the AI marks no language errors and proposes neither
a deduction nor a language grade; the teacher judges language from the photo and enters it. Typed texts are not affected. The “Handschrift-Turbo” learns from confirmed lines.""",
        "assess": """Nothing is assessed without “Your guidance” (section “Assignment & criteria”); “change” in the line at the top leads there. “Your first impression” (grade or notes) comes before the proposal; afterwards the
differences are shown. The AI proposes ticks, points and a reason per task from the marking scheme; everything can be changed, and what
the teacher changed stays when assessing again. Only confirming makes a grade valid. “Thinking” sets how long the AI reflects. “By task”
shows one task for all pupils. “Anonymous” hides the names while marking. “Check consistency” compares the judgements of all submissions
with their reasons. “Second opinion” (settings, AI model; off at first): another model ticks off the same expectations after the assessment
and changes nothing; where it judges differently, the teacher chooses “Apply” or “Keep”. “Assess the whole class again” and “Your phrases” help with many works. Each submission has its own conversation with
the assistant.""",
        "export": """Choose, then “Output” at the bottom right: “Class PDF” (overview with statistics, then all sheets), “Feedback sheet per pupil” (Word, PDF as well if wanted), “Text with correction
marks” (Word) and “Overview table” (Excel). Needs visible names. Assessments that are not confirmed are named beforehand.""",
        "": """Lock at the top: names hidden (pseudonyms like S-07) or, after the PIN, visible. The AI never gets names.
“Learned”: corrections lead to suggestions for rules (at least two pieces of evidence); the teacher accepts, changes or deletes them.
Curriculum of the class: “Fetch current curriculum” or upload a file.
“Watch live” shows what the AI is given and writes. The switch in the middle of the top bar turns the AI on and off.
“Undo” (Ctrl+Z) takes changes back; earlier states of the class can be restored. Everything runs on this computer.""",
    },
}


def text(lang: str) -> str:
    """The whole help, section by section."""
    lang = lang if lang in HELP else "en"
    names = SECTIONS[lang]
    return "\n".join([f"{n} {names[k]}: {HELP[lang][k]}" for n, k in enumerate(names, 1)] + [HELP[lang][""]]).replace("\n", " \n")


def missing(a: dict) -> list[tuple[str, str]]:
    """[(section, what is missing there)], in the order of the sections – [] when everything is confirmed. Counted by
    library.progress, as in the window."""
    p, tpl, out = library.progress(a), a["template"], []
    blocks = [b for b in tpl.get("blocks") or [] if b["kind"] == "parts"]
    filled = lambda x: (x.get("task") or x.get("expectations") or "").strip()  # noqa: E731
    tasks = [x for b in blocks for x in ([b | {"id": "the task of the whole text", "max": 1}] if b.get("grid") else b["parts"])]
    if not any(filled(x) for x in tasks):
        out.append(("setup", "no tasks or marking scheme yet"))
    elif bare := [x["id"] for x in tasks if not filled(x)]:
        out.append(("setup", "no task wording or expectations for " + ", ".join(bare)))
    if no_max := [x["id"] for x in tasks if filled(x) and not x.get("max")]:
        out.append(("setup", "no maximum points for " + ", ".join(no_max)))
    if not a.get("pages") and not p["texts"]:
        return [*out, ("subs", "no photos or files yet")]
    if p["unsorted"]:
        out.append(("subs", f"{p['unsorted']} page(s) without a pupil"))
    if waiting := sum(1 for x in a["pages"] if x.get("status") == "new"):
        out.append(("subs", f"{waiting} page(s) not read yet"))
    if p["texts"] > p["checked"]:
        out.append(("texts", f"{p['texts'] - p['checked']} text(s) not checked"))
    if not (tpl.get("teacher_focus") or "").strip():
        out.append(("assess", "the teacher's guidance is missing (nothing is assessed without it)"))
    if p["texts"] > p["assessed"]:
        out.append(("assess", f"{p['texts'] - p['assessed']} work(s) not assessed"))
    if p["assessed"] > p["confirmed"]:
        out.append(("assess", f"{p['assessed'] - p['confirmed']} proposal(s) not confirmed"))
    return out


def state(a: dict, lang: str) -> str:
    """For the assistant: what is missing per section and what comes next."""
    names, gaps = SECTIONS.get(lang, SECTIONS["en"]), missing(a)
    if not gaps:
        return f"MISSING: nothing – everything is confirmed. NEXT STEP: '{names['export']}'."
    return ("MISSING: " + "; ".join(f"'{names[k]}': {what}" for k, what in gaps)
            + f". NEXT STEP: '{names[gaps[0][0]]}' – {gaps[0][1]}.")
