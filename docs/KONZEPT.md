# PenPal – Konzept

Stand: 2026-11-26 · Gebaut von [Name] zusammen mit Claude (Anthropic) · Lizenz EUPL-1.2

## Ziel

Lehrkräfte fotografieren handschriftliche Arbeiten, PenPal macht daraus Text und
bereitet die Bewertung vor – **komplett auf dem eigenen Computer**, ohne Cloud.
Die Lehrkraft entscheidet immer selbst; die KI macht nur Vorschläge.

## Grundsätze

1. **Alles lokal.** Internet nur bei der Einrichtung (Ollama + Modell). Keine
   Telemetrie. `OLLAMA_NO_CLOUD=1`.
2. **Jederzeit sichtbar, was passiert** – in Alltagssprache, mit Fortschritt und
   Restzeit, ohne stumme Wartezeiten. Fehler in Klartext mit Lösungsvorschlag.
3. **Wenige Klicks, trotzdem übersichtlich.** Eine Übersicht pro Aufgabe zeigt
   den Stand aller Schüler:innen auf einen Blick.
4. **Die Lehrkraft entscheidet.** KI-Werte sind als „Vorschlag“ markiert und
   werden erst durch Bestätigung gültig (DSGVO Art. 22; EU-KI-VO: nur
   vorbereitende Aufgabe).
5. **Nichts erfinden.** Lehrplanbezüge nur aus dem hochgeladenen Lehrplan, mit
   Fundstelle; jedes Zitat wird automatisch im Dokument gegengeprüft. Belege
   aus Schülertexten werden ebenfalls gegengeprüft.
6. **Sprache wählbar** (Start: Englisch, dazu Deutsch).
7. **Ehrlich zur Technik:** Die KI „verbessert“ beim Abschreiben manchmal
   Fehler. Darum Schritt „Texte prüfen“ (Foto und Text nebeneinander) und bei
   der Sprachbewertung zusätzlich das Originalfoto an die KI.
8. **Die Bewertung geht von der Lehrkraft aus** – nie von der KI. Die Lehrkraft
   legt zuerst selbst fest, worauf es ankommt (Pflicht-Vorgaben); die KI wendet
   nur diese Vorgaben an und macht Vorschläge. Ohne eigene Angaben der
   Lehrkraft keine KI-Bewertung.
9. **Die KI sieht nur, was sie braucht.** Das Modell bekommt nie freien Zugriff
   auf die Festplatte, sondern nur die Inhalte, die PenPal ihm für den
   jeweiligen Schritt übergibt. Auch der Chat-Assistent darf nur PenPal-Daten
   lesen und nur Einstellungen ändern – niemals Programmcode.
10. **Die KI nimmt Fleißarbeit ab** und darf nicht mehr Eingabezeit kosten, als
   sie spart: Eindeutiges erledigen feste Regeln sofort (z. B. Klassenname →
   Fach/Stufe/Skala), die KI arbeitet im Hintergrund und liefert Vorschläge,
   die mit einem Klick übernommen oder korrigiert werden. Keine KI pro Tastendruck.
11. **Fokus aktuell: Europäische Schulen** (S1–S7, A–FX / 0–10, Lehrpläne von
   eursc.eu mit Bewertungskriterien, Unterrichtssprache je Sektion bzw. L2).

## Festlegungen

Begründete Grundsatz-Entscheidungen stehen als ADR in `docs/adr/` (eine Datei je Entscheidung). Weitere Festlegungen
der Lehrkraft (bis 2026-11-07, früher in `STATUS.md`):

- Erwartungshorizont **entweder** als Datei einlesen **oder** selbst eintragen; der gelesene Text bleibt bearbeitbar.
- Die KI schreibt originalgetreu ab, Fehler werden dokumentiert; ihr Einfluss auf die Note wird je Aufgabe festgelegt
  (nur kommentieren / Abzug bis X / bewerteter Bereich).
- Bewertung: Kriterien + Notenvorschlag, die Lehrkraft bestätigt (Grundsatz 4).
- Notenskalen: alle deutschen, Prozent, Europäische Schulen. Fächer zuerst Geschichte, Geografie, Englisch (L2);
  dazu Humanwissenschaften (Europäische Schulen S1–S3) mit Unterrichtssprache je Klasse und Bewertungskriterien
  BK1–BK4 (engl. AO1–AO4) – Lehrpläne der Europäischen Schulen in der Unterrichtssprache (Rückfall Englisch).
- Fotos sind ein eigener Bereich (Fotos einsammeln, Alle Fotos, Dokumentansicht Original | Beide | Transkript).
- Datenschutz-Hinweis allgemein (kein Bundesland); Lizenz EUPL-1.2.

## Weiterentwicklung

Geplante Funktionen, offene Fragen und Fehler stehen als **GitHub-Issues** (Label `enhancement` für neue Funktionen).
Umgesetzt aus der früheren Liste „Geplant“: eigene Bewertungsvorgaben zuerst (Pflicht-Vorgaben je Aufgabe und erste
Einschätzung je Schüler:in, 2026-11-06), Chat-Assistent je Klassenarbeit (nur lesend), Aufgaben aus der Klausur
einlesen, Lehrplan geordnet nach Art, Jahrgang, Fachstrang und Thema (2026-11-07).

## Aufbau

```
Klassen ─┬─ Schülerliste (Namen einfügen)
         ├─ Fach, Jahrgang, Notenskala (pro Klasse)
         ├─ Lehrplan-Dokumente (hochgeladen, Pflicht für Lehrplanbezug)
         └─ Aufgaben ─┬─ Aufgabenstellung, Teilaufgaben (A1, A2 … mit BE/Gewichtung)
                      ├─ Erwartungshorizont / Bewertungsraster (hochgeladen oder getippt)
                      ├─ gewählte Kompetenzen aus dem Lehrplan (Häkchen)
                      └─ Abgaben (je Schüler:in: Fotos → Text → Bewertung)
```

Speicherort: ein Bibliotheksordner (Standard `Dokumente/PenPal`), lesbare
Ordner + JSON-Dateien, damit Lehrkräfte ihre Daten sehen, sichern und löschen können. Einstellungen im
Konfigurationsordner (`~/.config/penpal`, Windows `%APPDATA%\PenPal`). Daten der Lehrkraft liegen nie im Projekt.

Code: `penpal/` (Python – die erste Zeile jeder Datei sagt, wofür sie da ist), `web/` (Oberfläche ohne Framework,
`i18n*.js` = alle Texte Deutsch/Englisch), `packaging/` (Installer), `tools/` (Prüf- und Bauwerkzeuge).

## Arbeitsablauf je Aufgabe (4 Reiter)

1. **Abgaben** – alle Fotos auf einmal ablegen. PenPal liest Namen auf dem Blatt,
   ordnet Seiten Schüler:innen zu, fasst mehrseitige Abgaben zusammen.
   Lehrkraft bestätigt/korrigiert per Drag & Drop.
2. **Texte prüfen** – Foto und Text nebeneinander, direkt editierbar,
   „geprüft“-Haken.
3. **Bewerten** – pro Kriterium Vorschlag (BE/Stufe) mit Zitat-Belegen und
   Kurzbegründung; Sprachfehler mit Korrekturzeichen; Gesamteinschätzung,
   Stärken, Entwicklungsbedarf. Lehrkraft übernimmt/ändert mit einem Klick.
4. **Export** – Word-Rückmeldung je Schüler:in, Excel-Übersicht, Text mit
   Randzeichen.

## Rückmeldebogen (nach Vorlagen der Lehrkraft)

Zwei reale Muster wurden ausgewertet:

**Geschichte (Jg. 11, Klausur):** Kopf (Fach · Jg. · Thema · Name · Datum) →
Lehrplan-/Kompetenzbezug (z. B. KCGO) → Ergebnis-Tabelle je Teilaufgabe
(`22 / 30 BE = 73 % → 10 NP`, Gewichtung A1 30 % / A2 70 %, Gesamt) →
Begründung je Aufgabe (✓/✗-Punkte, BE, Quote, NP) → Gesamteinschätzung in
Du-Form → Stärken | Entwicklungsbedarf → Sprachliche Qualität (Grammatik |
Fachsprache/Ausdruck | Rechtschreibung/äußere Form) → optional Notenschlüssel.

**Englisch (E-Phase, Mediation):** Kopf → Inhaltliche Leistung je Assignment
(Aufgabe, Erwartungshorizont, Kommentar; BE) → Result: Content 40 % (BE →
NP), Language 60 % (Vocabulary | Grammar | Structure; Bandbreite & Korrektheit
· Textaufbau & Angemessenheit) → Final grade NP → NP-Leiste 15 … 00.

→ Der Bogen ist eine **Vorlage pro Aufgabe**: Teilaufgaben, Gewichtungen,
Sprach-Teilbereiche und Abschnitte sind konfigurierbar; beide Muster werden
als Startvorlagen mitgeliefert.

## Fächer (Start)

Fachprofile legen Startvorlage, Sprach-Teilbereiche und Korrekturzeichen fest;
weitere Fächer = neues Profil, kein Umbau.

| Fach | Vorlage | Sprach-Teilbereiche | Korrekturzeichen |
|---|---|---|---|
| Geschichte | Klausurbogen (s. o.) | Grammatik · Fachsprache/Ausdruck · Rechtschreibung/äußere Form | R, Gr, Z, A, Sb, W, Bz, Fs |
| Geografie | wie Geschichte + Material-/Raumbezug | wie Geschichte | wie Geschichte |
| Englisch (L2) | Mediation-Bogen (Content 40 % / Language 60 %) | Vocabulary · Grammar · Structure | sp, gr, voc, wo, t, prep, art, exp, p, ^ |
| Humanwissenschaften (Europäische Schulen S1–S3) | wie Geschichte + **Profil nach den 4 Bewertungskriterien** (BK1 Wissen und Verstehen, BK2 Analyse und Anwendung, BK3 Diskussion und Auswertung, BK4 Kommunikation …) mit offiziellen Leistungsdeskriptoren A–FX | wie Geschichte | je nach Unterrichtssprache der Klasse (Deutsch → R, Gr …; Englisch → sp, gr …) |

## Notenskalen

Jede Skala ist eine Definition (Stufen + Prozent-Schwellen bzw. Beschreibungen),
Vorlagen anpassbar, eigene möglich.

- **Rechenskalen:** Prozent · Noten 1–6 · mit Tendenz 1+…6 · Dezimal 1,0–6,0 ·
  Zwischennoten · 0–15 NP (Vorlage: Notenschlüssel Hessen gymnasiale Oberstufe,
  95/90/85/80/75/70/65/60/55/50/45/40/33/27/20 %) · IHK 100 Punkte ·
  Hochschule 1,0–5,0 · Europäische Schulen (Buchstaben A–FX für S1–S3,
  Zahlen 0–10 für S4–S7; Details nach offiziellem Dokument 2017-05-D-29).
- **Beschreibungsskalen:** Kompetenzstufen / verbale Beurteilung.

## Modelle

Abhängig von der Hardware (automatische Erkennung + Korrektur durch Nutzer).
Reihenfolge nach eigenen Tests an echten Seiten (siehe `model-tests.md`).

## Recht (keine Rechtsberatung)

Wo PenPal sich an die Rechtslage hält – Grundlage für die Aufklärung im Installer
(dort in Alltagssprache, je Punkt ein Satz „Was verlangt das Gesetz?“ und „Was macht
PenPal?“) und für die Unterlagen, die Schule/Datenschutzbeauftragte brauchen.
Stand: ✓ umgesetzt · ◐ teilweise · ○ geplant · **S** = Aufgabe der Schule (PenPal liefert Infos/Vorlagen).
Alle Fundstellen und Fristen vor Umsetzung des Installers noch einmal prüfen (lassen).

### Datenschutz-Grundverordnung (DSGVO)

| Vorschrift | Verlangt | So setzt PenPal es um | Stand |
|---|---|---|---|
| Art. 5 Abs. 1 c – Datenminimierung | nur nötige Daten verarbeiten | KI bekommt je Schritt nur den nötigen Text/das Foto, nie Dateizugriff; KI-Feedback ohne Namen; Pseudonyme (S-07), anonymes Bewerten; Namen auf Fotos abgedeckt | ✓ (Chat-Assistent: ○, nur feste Werkzeuge) |
| Art. 5 Abs. 1 e – Speicherbegrenzung | nicht länger speichern als nötig | Löschdatum je Klasse, „nur Fotos löschen“, Klasse löschen | ✓ |
| Art. 5 Abs. 1 f, Art. 32 – Sicherheit | Schutz vor unbefugtem Zugriff | alles lokal, keine Cloud, keine Telemetrie (`OLLAMA_NO_CLOUD`); PIN + Privat/Öffentlich; Export/Backup nur privat. Verschlüsselung der Ablage: noch nicht – bis dahin Hinweis auf Geräteverschlüsselung (BitLocker/FileVault/LUKS) | ◐ |
| Art. 22 – automatisierte Einzelentscheidung | keine Entscheidung allein durch Automatik | Note gilt erst nach Bestätigung durch die Lehrkraft; KI-Werte als „Vorschlag“ markiert; geplant: Bewertungsvorgaben der Lehrkraft zuerst | ✓ / ○ |
| Art. 25 – Datenschutz durch Technik und Voreinstellungen | datenschutzfreundliche Standards | privater Modus (Standard mit PIN) verbirgt Namen; Export nur im öffentlichen Modus; Lernregeln ohne Schülernamen | ✓ |
| Art. 15–17, 20 – Auskunft, Berichtigung, Löschung, Übertragbarkeit | Rechte der Schüler:innen/Eltern erfüllbar | Texte/Bewertungen änderbar, Klassen-Backup und Löschung vorhanden; Auskunft/Löschung **je Schüler:in** als ein Klick | ◐ / ○ |
| Art. 28, Art. 44 ff. – Auftragsverarbeitung, Drittland | Verträge bei Dienstleistern, keine ungeschützte Übermittlung | entfällt: keine Daten verlassen den Rechner (nur Downloads von Programm, Modell, Lehrplan – ohne Schülerdaten) | ✓ |
| Art. 13/14 – Informationspflichten | Betroffene informieren | **S**; PenPal liefert ein Muster-Infoblatt für Schüler:innen/Eltern | ○ |
| Art. 30 – Verzeichnis von Verarbeitungstätigkeiten | Verarbeitung dokumentieren | **S**; PenPal liefert die Beschreibung (Zweck, Daten, Speicherort, Löschung, Technik) als Vorlage | ○ |
| Art. 35 – Datenschutz-Folgenabschätzung | bei hohem Risiko (KI + Daten Minderjähriger: wahrscheinlich) | **S**; PenPal liefert die technischen Angaben dafür | ○ |
| Verantwortlichkeit / private Endgeräte | Schule ist Verantwortliche; Nutzung privater Geräte nur mit Genehmigung | **S**; Installer weist darauf hin (Landesrecht bzw. Regeln der Europäischen Schule / ihres Datenschutzbeauftragten) | ○ |

Europäische Schulen: eigene, an der DSGVO ausgerichtete Datenschutzregeln und eigener
Datenschutzbeauftragter – genaue Rechtsgrundlage vor dem Installer recherchieren und dort nennen.

### EU-KI-Verordnung (VO (EU) 2024/1689)

| Vorschrift | Verlangt | So setzt PenPal es um | Stand |
|---|---|---|---|
| Art. 6 + Anhang III Nr. 3 – Hochrisiko | KI zur Bewertung von Lernergebnissen ist grundsätzlich Hochrisiko; Ausnahme u. a. für rein vorbereitende Aufgaben (Art. 6 Abs. 3) – gilt aber nicht bei Profiling | PenPal ist als vorbereitendes Werkzeug gebaut (Vorschläge, Lehrkraft entscheidet, Vorgaben der Lehrkraft zuerst). **Offen:** ob das Kriterienprofil je Schüler:in als Profiling gilt → rechtlich prüfen lassen | ◐ |
| Art. 4 – KI-Kompetenz | Nutzende sollen wissen, was die KI kann und nicht kann | Erklär-Karten, (!)-Hilfen, Aufklärung im Installer (Grenzen: Abschreibfehler, Halluzinationen, Schleifen) | ◐ / ○ |
| Art. 14 – menschliche Aufsicht | Mensch kann verstehen, eingreifen, übersteuern | jeder Vorschlag mit Begründung/Beleg (Zitat aus dem Schülertext), alles änderbar, Note selbst festlegbar, Einheitlichkeits-Check | ✓ |
| Art. 50 – Transparenz | KI-Inhalte erkennbar machen | „Vorschlag“-Kennzeichnung, KI-Abzeichen, Fußzeile im Word-Bogen („vorbereitet mit KI, geprüft und bewertet von der Lehrkraft“) | ✓ |
| Art. 26 (falls Hochrisiko) – Pflichten der Betreiber | bestimmungsgemäße Nutzung, Aufsicht, Protokolle | KI-Vorschlag und Entscheidung der Lehrkraft werden gespeichert; Protokoll-Export | ◐ / ○ |
| Fristen | Hochrisiko-Pflichten (Anhang III) gestaffelt, Verschiebung politisch diskutiert | vor Veröffentlichung aktuellen Stand prüfen | ○ |

### Bewertungs- und Schulrecht

| Grundlage | So setzt PenPal es um | Stand |
|---|---|---|
| Notensystem der Europäischen Schulen (Stufen A–FX, 0–10, offizielle Bänder) | offizielle Bänder von eursc.eu; keine erfundene Prozent-Umrechnung (linear, anpassbar, als solche gekennzeichnet) | ✓ |
| Lehrpläne der Europäischen Schulen (Bewertungskriterien, Leistungsdeskriptoren) | nur aus dem offiziellen Dokument, mit Fundstelle; Zitate gegen das PDF geprüft | ✓ |
| Notenschlüssel deutscher Länder (z. B. Hessen) | als Beispielschlüssel, änderbar | ✓ |
| Letztentscheidung der Lehrkraft (pädagogische Verantwortung) | Bestätigungspflicht, Vorgaben der Lehrkraft zuerst | ✓ / ○ |

### Urheberrecht und Lizenzen

| Thema | So setzt PenPal es um | Stand |
|---|---|---|
| Lehrpläne | werden von der offiziellen Seite geladen, nicht mitgeliefert; nur kurze Zitate mit Quelle | ✓ |
| Mitgelieferte Leistungsdeskriptoren (Humanwissenschaften S1–S3, `penpal/data/`) | **prüfen**, ob Weitergabe erlaubt; sonst zur Laufzeit aus dem offiziell geladenen PDF auslesen | ○ |
| Texte der Schüler:innen | nur zur Bewertung verarbeitet, nichts veröffentlicht, nichts zum Training weitergegeben | ✓ |
| PenPal selbst | EUPL-1.2 (Open Source, Quelltext einsehbar) | ✓ |
| Fremde Programme und Modelle | Liste mit Zweck und Lizenz im Installer und unter „Über PenPal“ (`penpal/licences.py`); die Lizenztexte aller Bausteine liegen in jedem Paket (`LICENCES.txt`, beim Bauen gesammelt; fehlt einer oder steht ein Baustein unter der GPL, bricht der Bau ab) | ✓ |
| KI-Modelle, die später geladen werden | Lizenz steht bei der Auswahl; Nutzungsbedingungen vor der Aufnahme in den Katalog prüfen | ○ |

### Haftung und Hinweise

- PenPal gibt keine Rechtsberatung; die Übersicht erklärt die Bauweise.
- Vor Verteilung an Kolleg:innen bzw. schulweitem Einsatz: Datenschutzbeauftragte der
  Schule und Schulleitung einbinden; Hochrisiko-Frage (KI-VO) rechtlich prüfen lassen.
