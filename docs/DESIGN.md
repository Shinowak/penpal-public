# PenPal – Gestaltungsregeln (UX und UI)

Stand: 2026-11-06. Grundlage sind die **10 Usability-Heuristiken von Jakob Nielsen** in der Fassung des Artikels
„10 Prinzipien für Usability und UI-Design“ (ux-ui-design.de; Original: nngroup.com/articles/ten-usability-heuristics).
Dazu kommen die Vorgaben der Lehrkraft (unten, „Leitgedanken“). Diese Regeln gelten für **jede** neue Funktion und
jede Änderung an der Oberfläche. Bei Konflikten gilt die Reihenfolge der Leitgedanken.

UX und UI gehören zusammen: Ein Ablauf ist erst fertig, wenn er auch **so aussieht**, wie er funktioniert – und eine
Gestaltung ist erst gut, wenn sie den Ablauf trägt.

---

## Leitgedanken der Lehrkraft

1. **Man sieht jederzeit, was passiert, was zu tun ist und wohin die Reise geht.**
   Das Ziel – gute Rückmeldung und faire Korrekturvorschläge für die Schüler:innen – bleibt immer vor Augen.
   Jeder Bildschirm beantwortet drei Fragen: *Wo bin ich? Was macht PenPal gerade? Was ist mein nächster Schritt –
   und wofür?*
2. **Sprache der Lehrkräfte.** Begriffe, die im Schulalltag geläufig sind (Klasse, Arbeit, Aufgabe, Erwartungshorizont,
   Rückmeldebogen, Korrekturzeichen, Notenspiegel, Bewertungskriterien) – keine Technik- oder Anglizismen
   (Token, Prompt, Export, Quickcheck, Batch …), wo es ein Schulwort gibt.
3. **Bilder statt Text, wo sie schneller verstanden werden.** Symbole, Vorschaubilder, Fortschrittsanzeigen,
   Farbmarken. Text nur, wo er nötig ist – Erklärungen auf Abruf (Erklärmodus, ⓘ).
4. **Vertraute Standards: Microsoft und Apple.** Die Arbeit mit Dokumenten orientiert sich an Microsoft Office
   (Word): Befehlsleiste oben, Dokument in der Mitte, Seitenbereich für Kommentare und Korrekturen, Speichern ist
   automatisch, Drucken/Exportieren wie gewohnt. Symbole, Abstände und Bedienelemente folgen den Standards von
   Microsoft (Fluent) bzw. Apple (Human Interface Guidelines, SF Symbols).
   **Designvarianten (umgesetzt 06.11.):** Einstellungen → „Design“: *Wie mein Computer* (Standard) · *PenPal* ·
   *Windows* (Fluent 2: Segoe UI, eckiger, unterstrichene Auswahl, Fluent-Blau) · *Mac* (San Francisco, runder,
   graue Umschalter mit weißem Feld, Apple-Blau) – gleiche Abläufe, gleiche Begriffe, nur andere Optik. Deshalb: Farben, Abstände, Radien, Schriften und Symbole nur über
   Design-Variablen (CSS-Variablen, ein Symbolsatz), nie fest im Code.

---

## Die 10 Regeln – und was sie für PenPal heißen

### 1. Sichtbarkeit des Zustands und Feedback
*Nutzer:innen erkennen, was das System gerade macht und dass es auf sie reagiert – in angemessener Zeit
(Faustregel: Reaktion innerhalb von 400 ms).*

- Jeder Klick zeigt sofort eine Reaktion (gedrückter Zustand, Häkchen, „gespeichert“) – auch wenn die eigentliche
  Arbeit länger dauert. Speichern-Zustand im Element selbst zeigen (wie im Artikel: Aktion, Vorgang und Status im
  Knopf), nicht nur als Toast.
- Lange Arbeit der KI: Statusleiste mit **echtem** Fortschritt (Seite 3 von 25, Restzeit), in Alltagssprache, was sie
  gerade tut; ein Klick führt zu „Was macht die KI?“. Keine Kreisel ohne Aussage.
- Fortschritt der ganzen Arbeit sichtbar: Schritte 1–5 mit Zählern; in der Klassenansicht je Arbeit, wie weit sie ist.
- **Zielbild sichtbar:** Wo es passt, zeigt PenPal schon früh, was am Ende herauskommt (z. B. Vorschau des
  Rückmeldebogens), damit klar ist, wofür ein Schritt gut ist.
- Statusmeldungen müssen stimmen (nie „alles bestätigt“, wenn noch nichts bewertet ist).

### 2. Übereinstimmung mit der Welt der Nutzer
*Bekannte mentale Modelle und die Sprache der Anwender verwenden.*

- Schulbegriffe statt Technik (siehe Leitgedanke 2). Pro Schulsystem die dort üblichen Wörter: Europäische Schulen
  (S1–S3 Buchstaben A–FX, ab S4 Noten 0–10 mit Leistungsindikator wie „7,5 – Gut“, nie ein Buchstabe – Art. 59.1, #111; BK1–BK4, „Punkte“), deutsche Länder (BE, NP, Erwartungshorizont).
- Abläufe wie in echt: Stapel einsammeln → durchsehen → korrigieren → Bögen zurückgeben.
  Korrekturzeichen am Rand wie mit dem Rotstift.
- Datum, Zahlen und Noten im deutschen Format (TT.MM.JJJJ, Komma).

### 3. Kontrolle und Freiheit
*Abbrechen, rückgängig machen, zwischen Schritten wechseln; Eingaben bleiben erhalten.*

- Rückgängig/Wiederholen überall dort, wo man etwas verändert (nicht nur in „Texte prüfen“); Strg+Z / ⌘Z.
- Jeder KI-Lauf lässt sich stoppen; bereits Fertiges bleibt.
- Schritte frei wechselbar; nichts geht verloren, wenn man einen Reiter verlässt (Entwürfe bleiben).
- Löschen nie ohne Ausweg: Papierkorb bzw. „Frühere Stände“ deutlich anbieten.

### 4. Konsistenz und Standards
*Gleiches sieht gleich aus und verhält sich gleich; branchenübliche Standards nur mit triftigem Grund verlassen.*

- **Eine** Art Hauptknopf (eine Farbe, eine Position: unten rechts in der Aktionsleiste), Nebenaktionen als
  zurückhaltende Knöpfe, gefährliche Aktionen (Löschen) im Menü „…“ statt als großer Knopf.
- Hilfe-Symbol nach Standard: ⓘ oder ? – nicht „!“ (das bedeutet überall „Warnung“).
- Gleiche Begriffe für Gleiches (nicht „Bearbeiten“ für drei verschiedene Dinge auf einer Seite).
- Standard-Tastenkürzel (Strg/⌘+Z, Strg/⌘+F, Esc schließt, Enter bestätigt).

### 5. Fehler vermeiden
*Das System so gestalten, dass Fehleingaben unwahrscheinlich werden.*

- Auswahl statt Freitext, wo möglich (Notenknöpfe statt Eintippen, Datumsauswahl, Zahlfelder nur mit Ziffern,
  Grenzen sichtbar: „/ 10 BE“).
- Gefährliches räumlich trennen und bestätigen lassen; „Nur Fotos löschen“ nicht neben „Sicherung erstellen“.
- Unmögliche Schritte gar nicht erst anbieten bzw. erklären, was noch fehlt (Knopf zeigt den Grund).
- Die KI schützt vor ihren eigenen Fehlern: Zitate werden geprüft, Lesefehler-Korrekturen dürfen den Inhalt nicht
  ändern, unsichere Zuordnungen bleiben offen.

### 6. Erkennen statt Erinnern
*Wichtige Informationen, Vorgänge und Optionen sichtbar machen – nicht davon ausgehen, dass man sich etwas gemerkt hat.*

- Foto und Text immer nebeneinander; Erwartungshorizont neben der Schülerarbeit beim Bewerten.
- Eigene Vorgaben der Lehrkraft sichtbar, solange bewertet wird.
- Status je Schüler:in als Symbol in der Liste (gelesen, geprüft, bewertet, bestätigt).
- Zuletzt benutzte Dinge anbieten (letzte Klasse, letzte Arbeit, Textbausteine).

### 7. Flexibilität und Effizienz
*Anfänger nicht überfordern, Erfahrenen Abkürzungen bieten.*

- Tastenkürzel für die häufigsten Schritte (nächste:r Schüler:in, bestätigen, Note 1–6/A–FX tippen) und eine
  sichtbare Übersicht der Kürzel (wie in Office: Kürzel im Tooltip).
- Kompaktmodus (Standard) und Erklärmodus.
- Sammelaktionen (alle bestätigen, die keine Unstimmigkeit haben; alle exportieren).

### Abstände (seit 2026-11-06)

Eine Abstandsskala für die ganze Oberfläche (4-px-Raster wie Fluent und Apple), als Variablen `--sp-1 … --sp-6`
in `web/style.css` – keine anderen Werte:

| Stufe | Wert | Wofür |
|---|---|---|
| `--sp-1` | 4 px | Symbol ↔ Text, Beschriftung ↔ ihr Feld |
| `--sp-2` | 8 px | Knöpfe/Chips in einer Gruppe |
| `--sp-3` | 12 px | Felder und Zeilen untereinander |
| `--sp-4` | 16 px | Innenabstand von Karten und Abschnittskästen, Abstand zwischen Karten |
| `--sp-5` | 24 px | Seitenabschnitte |
| `--sp-6` | 32 px | Seitenränder |

Beschriftung und Bedienelement bleiben beim Umbrechen zusammen (eigene Zeile je Paar).

### 8. Ästhetisches und minimalistisches Design
*Jede unnötige Information macht es komplizierter – es geht um Auswahl und Menge, nicht um Stil.*

- Pro Bildschirm eine Hauptaufgabe; Nebensachen einklappen.
- Schwarz-weiß, Farbe nur als Akzent und mit Bedeutung (Privat/Öffentlich, Status); Design „mit Akzentfarbe“ (eigene
  Palette, nicht die Klassenfarben); hell und dunkel.
- **Was etwas verändert, ist als Bedienelement erkennbar – in der Akzentfarbe (Lehrkraft, 2026-12-18, #177).** Punkte,
  Note, Kommentar, Textbausteine, neu bewerten: als Knopf oder Feld in der Akzentfarbe, nie als kleiner grauer Link
  oder nur im Menü „Mehr“. Die Möglichkeiten, Bewertung und Note zu ändern, stehen in der Bewertungsansicht immer
  sichtbar an zentraler Stelle. Graue Links nur für Wege, die nichts verändern (Erklärung, Ansicht wechseln).
- Schrift **Inter** (Geist abgelehnt); Lesbarkeit: optische Größe + cv05/cv08/ss01.
- Hinweise nur, wenn sie für den nächsten Schritt nötig sind; keine doppelten Knöpfe für dieselbe Aktion.

### 9. Fehler erkennen, verstehen, beheben
*Verständliche, gut sichtbare Fehlermeldungen – mit Lösungsvorschlag.*

- Fehlermeldungen in Alltagssprache, am Ort des Problems (am Feld, an der Seite), mit **einem** konkreten Weg zur
  Lösung („Foto unscharf – neu fotografieren oder ‚Scan aufwerten‘“).
- Nie nur „Etwas ist schiefgelaufen“: sagen, was nicht geklappt hat und was bereits gesichert ist.

### 10. Hilfe und Dokumentation
*Schnell zu finden, kurz, im Kontext der Aufgabe.*

- Kurz-Erklärungen direkt am Element (ⓘ / Tooltip, wie in Office mit Beispiel).
- „Sprich mit deinem Assistenten“ beantwortet Fragen zur Bedienung im Kontext der offenen Arbeit.
- Eine kurze Einführung beim ersten Start; jederzeit wieder aufrufbar.

---

## Prüfung der Oberfläche (2026-11-06)

Erste Durchsicht aller Hauptbildschirme gegen diese Regeln: 14 Befunde, alle bis 2026-11-13 umgesetzt (Einzelheiten
in der Git-Geschichte dieser Datei). Neue Befunde werden **GitHub-Issues**, keine Tabellen hier. Heuristiken
ersetzen keine Tests mit echten Nutzer:innen.

## Platz für längere Texte (seit 07.11.)

Deutsch braucht oft 20–40 % mehr Platz als Englisch. Damit keine Felder abgeschnitten werden, nichts seitlich aus dem
Fenster ragt und keine Knöpfe „krumm“ in zwei Zeilen umbrechen, gelten diese Regeln (`web/style.css`, Abschnitt
„room for longer texts“):

- **Raster dürfen schrumpfen** (`min-width: 0` für Rasterkinder). Zweispaltige Seiten werden einspaltig, wenn der
  Hauptbereich schmal ist – geregelt über **Container-Abfragen auf den Hauptbereich**, nicht über die Fenstergröße.
  So greifen sie auch bei geöffnetem Chat.
- **Knöpfe, Umschalter, Reiter, Marken und Tabellenköpfe brechen nie in sich um**; die Zeilen um sie herum brechen um.
  Ausnahme seit 20.12.2026 (#217, #223): Die Wahl, wie lange die KI nachdenkt (`.seg.think`), und die Umschalter in der
  rechten Spalte von Schritt 1 (`.rightcol > .seg`) dürfen ihre Knöpfe in eine zweite Zeile stellen. Jeder Knopf bleibt
  einzeilig; sonst würden sie bei schmalem Fenster abgeschnitten.
- **Kopfzeile:** Bei schmalem Fenster verschwinden zuerst der Untertitel, dann die Texte von „100 % auf diesem
  Computer“ und „Erklärungen“ (Symbol und Tooltip bleiben).
- **Reiter einer Aufgabe:** erst ohne Zähler, dann Kurzbezeichnungen (`tabs_*`), ganz schmal ohne Schrittnummern.
  Ausnahme seit 02.12.2026 (#92): Im einzeiligen Kopf einer Aufgabe (Titel · Reiter · Knöpfe) stehen immer die
  Kurzbezeichnungen mit Zählern, der volle Name als Tooltip – mit vollen Namen blieben dem Titel selbst bei voller
  Seitenbreite (1280 px) nur rund 150 px. Ist der Inhalt schmaler als 1260 px, bekommen die Reiter eine eigene Zeile,
  dann gilt die Reihenfolge oben.
- **Aktionsleiste unten:** Chatfeld schrumpft zuerst, der Hinweis hat höchstens zwei Zeilen (voller Text als Tooltip),
  der Hauptknopf zeigt immer seinen ganzen Text; ganz schmal entfällt der Hinweis.
- **Breite Tabellen** scrollen in ihrem eigenen Bereich (`.tablewrap`), nie die ganze Seite.
- **Chat im kleinen Fenster:** Die Seitenleiste macht Platz, statt die Seite zusammenzudrücken.
- **Einstellungen:** Zahnrad links unten in der Seitenleiste (wie in den meisten Programmen).

**Prüfen nach jeder Oberflächenänderung:** `tools/ui/audit.sh <Ordner mit einer Kopie der Bibliothek>` – geht alle
Ansichten und Dialoge in Deutsch und Englisch bei 1280 und 900 px durch (auch mit offenem Chat) und meldet
abgeschnittenen Text, umgebrochene Knöpfe, überstehende Elemente, seitliches Scrollen und zu schmale Felder.
Stand 2026-11-26: 128 Ansichten, 0 Befunde (#1).
