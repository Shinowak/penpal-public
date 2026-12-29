# Lesemodell-Tests

Welche lokalen Modelle lesen Handschrift gut genug für PenPal – und welche lassen dabei die Fehler der Schüler:innen
stehen? Die Werte stehen auch im Programm (`penpal/catalog.py`, `NOTES`) und erscheinen in der Einrichtung und unter
**Einstellungen → Modell wechseln**.

## Aufbau (Test vom 7. November 2026)

- **Rechner:** AMD Radeon RX 6800 (16 GB Grafikspeicher), Ollama; Testmodelle in einer getrennten Instanz (Port 11435).
- **Leseauftrag:** genau der von PenPal (`penpal/transcribe.py`: Zeilenmodus mit Positionen, „Fehler nicht
  verbessern“, Temperatur 0, Schutz gegen Wiederholungsschleifen; wenn der Zeilenmodus scheitert, einfaches Lesen).
- **25 echte Seiten** (liegen **nicht** im Repository – echte Namen):
  - Humanwissenschaften S3 (Europäische Schule), „Mein Klimadiagramm“: 14 Seiten mit Diagrammen, Tabellen, Fließtext
    (davon ein quer fotografiertes Blatt).
  - Englisch: 3 Seiten Fließtext.
  - Biologie Klasse 7 (deutsches System), Klassenarbeit Zellbiologie/Sexualerziehung: 8 Seiten aus einem Scan
    (Definitionen, Fließtext, Beschriftung einer Abbildung).
- **Vergleichsgrundlage von Hand am Foto erstellt:** 300 inhaltliche Kernpunkte (Orte, Zahlen, Fachbegriffe, Aussagen;
  gedruckter Aufgabentext zählt nicht) und 39 echte Schülerfehler (z. B. „Greichenland“, „troken“, „Gebährmutter“,
  „Stammzele“, „activly“, „Storys“).

## Messgrößen

| Wert | Bedeutung |
|---|---|
| **Inhalt %** | Anteil der Kernpunkte, die richtig gelesen wurden |
| **Fehler erhalten %** | Anteil der Schülerfehler, die stehen bleiben. Eine stille „Verbesserung“ zählt als Lesefehler – sonst bewertet die Lehrkraft Sprache falsch |
| **s/Seite** | Median der Sekunden pro Seite (Modell geladen) |

Kleine Stichprobe: Ein Schülerfehler entspricht etwa 2,5 Prozentpunkten. Unterschiede von wenigen Punkten sagen wenig.

## Ergebnisse

| Modell | Inhalt % | Fehler erhalten % | s/Seite | HW | Englisch | Bio | Einschätzung |
|---|---:|---:|---:|---|---|---|---|
| **Qwen 3.5 · 9B** | **98** | **60** | 37 | 97/44 | 100/82 | 97/43 | bester Leser – vor allem, wenn Sprache bewertet wird |
| Qwen 3.8 · 27B kompakt | 97 | 48 | 39 | 97/50 | 97/53 | 95/29 | bewertet; liest gut |
| olmOCR 2 · 7B | 97 | 40 | 36 | 96/19 | 100/65 | 97/29 | reines Lesemodell, kann nicht bewerten; nur ohne Sprachbewertung |
| Qwen3-VL · 30B (MoE) | 96 | 58 | 52 | 98/50 | 98/71 | 91/43 | gut, aber ~21 GB – auf 16 GB teils auf dem Prozessor |
| Gemma 4 · 12B | 95 | 32 | 26 | 94/25 | 97/53 | 94/0 | schnell; nur ohne Sprachbewertung |
| Qwen 3.5 · 4B | 94 | 45 | 29 | 93/38 | 95/59 | 93/29 | klein, solide |
| Ministral 3 · 8B | 91 | 28 | 16 | 88/19 | 98/47 | 91/0 | am schnellsten, liest ungenauer |
| Gemma 4 · E4B | 89 | 38 | 17 | 89/31 | 97/53 | 84/14 | sehr klein, ungenauer |
| MiniCPM-V · 8B | 69 | 28 | 24 | 65/12 | 97/35 | 55/43 | schafft den Zeilenauftrag oft nicht – **nicht im Katalog** (auch: keine offene Lizenz) |

HW/Englisch/Bio = Inhalt/Fehler erhalten je Bereich.

Aus dem **ersten Test** (5 Arbeitsblätter + 3 englische Texte, andere Zählweise, nur grob vergleichbar) stammen die
Werte der kleinen Qwen3-VL-Modelle, die sich fast immer in Wiederholungen verfangen: 8B 7 % · 4B 24 % · 2B 0 % Inhalt.
`catalog.recommend()` schlägt kein Modell unter 50 % Inhalt vor und ein reines Lesemodell (`read_only`) nie zum Bewerten.

## Beobachtungen

- Alle Modelle verbessern beim Abschreiben still Schülerfehler, auch mit ausdrücklichem Verbot – am wenigsten das
  Qwen 3.5 9B (60 % bleiben stehen). Darum bleibt der Reiter **Texte prüfen** wichtig.
- Englische Fehler bleiben öfter stehen als deutsche; Gemma 4 12B und Ministral haben in Biologie **jeden** Fehler verbessert.
- Das Qwen 3.8 27B ist mit 39 s/Seite schneller als im ersten Test (51 s) – ein eigenes Lesemodell spart dadurch weniger Zeit.
- Fürs **Bewerten** siehe den Bewertungstest unten: das 9B urteilt großzügiger und weniger einheitlich als das 27B.

## Bewertungstest (7. November 2026)

**Frage:** Bewertet das kleinere Qwen 3.5 9B so gut wie das Qwen 3.8 27B?

- **Material:** Bio-Klassenarbeit Klasse 7 (deutsches System), 21 Schüler:innen, Aufgaben 3 (5 Definitionen, 10 P.),
  4 (Zuordnung, 9 P.), 7 („Kondome schützen doppelt“, 2 P.), 8 (zwei Verhütungsmittel, 2 P.) – mit dem Erwartungshorizont
  der Lehrkraft. Beide Modelle bewerten **dieselben** vom 9B gelesenen Texte mit PenPals Checkliste
  (erfüllt / teilweise / fehlt).
- **Vergleich:** von Hand am Foto bewertete Referenz für 10 Schüler:innen (180 Einzelurteile); für alle 21 die
  Übereinstimmung der beiden Modelle.

| | Qwen 3.8 27B | Qwen 3.5 9B |
|---|---:|---:|
| gleiches Urteil wie die Referenz | **84 %** | 70 % |
| höchstens eine Stufe daneben | 98 % | 98 % |
| mittlere Abweichung pro Arbeit (23 P.) | 1,3 P. (strenger) | 1,9 P. |
| Definitionen (A3): Abweichung / Richtung | 0,6 P. / −0,4 | 1,7 P. / **+1,1 (zu großzügig)** |
| Zeit pro Aufgabe (Median) | 12 s | 9 s |

- Das **27B** stimmt bei den Definitionen fast genau mit der Referenz überein und urteilt einheitlich. Bei Aufgabe 7
  verlangt es – wörtlich nach Erwartungshorizont – auch die Begründung („da keine Spermien …“) und gibt sonst nur
  „teilweise“ (Referenz: großzügiger). Solche Ermessensfragen steuert die Lehrkraft über ihre Vorgaben (Strenge).
- Das **9B** gibt teils Punkte für leere Antworten („Begriff wurde nicht definiert“ – trotzdem „teilweise“), schwankt
  zwischen gleichen Antworten und liest Tabellen ohne Spaltenköpfe schlechter zu.
- Pro Arbeit liegen die Gesamtpunkte der beiden Modelle bis zu 4,5 Punkte auseinander.

**Sicherung seit dem Test:** Zitiert ein Modell als „Beleg“ nur den abgefragten Begriff bzw. die gedruckte Überschrift
(„Mitose:“ über einer leeren Antwort), gilt die Erwartung als nicht erfüllt, und PenPal vermerkt das im KI-Protokoll
(`assess._only_heading`). Eine pauschale Regel „keine Punkte ohne Beleg“ wäre falsch: In 7 von 8 Fällen ohne Beleg war
die Gutschrift laut Referenz berechtigt. Im Nachtest korrigiert die Sicherung 3 Urteile des 9B, beim 27B keins.

**Folgerung:** Das 27B bleibt das Bewertungsmodell; das 9B ist der beste **Leser**. Auf Rechnern, auf denen nur das 9B
läuft (12 GB), bewertet es – dann sind die Vorschläge besonders sorgfältig zu prüfen (Hinweis im Katalog).

## Bewertungstest Q3 gegen Q4 (12./13. November 2026)

Gleiches Modell (Qwen3.8 27B), zwei Quantisierungen: Q3 (`qwen3.8:27b-ud-q3_k_xl`, Standard) und Q4
(`qwen3.8:latest` = q4_K_M, 17 GB). Bio-Klassenarbeit, 10 Schüler:innen × 8 Teilaufgaben, gleiche geprüfte
Transkripte; Maßstab sind die von der Lehrkraft bestätigten Punkte. 79 Teile von beiden bewertet.

| Quantisierung | Punkte gleich | ±1 BE | Ø Abweichung | Tendenz | s pro Teil |
|---|---|---|---|---|---|
| **Q3** | **35 %** | **67 %** | **1,33 BE** | −0,92 | **16** |
| Q4 | 25 % | 57 % | 1,69 BE | −1,18 | 29 |

Q4 ist auf der RX 6800 (16 GB) nicht ganz im Grafikspeicher, daher fast doppelt so langsam, und brach einzelne
Antworten ab (unvollständige Antwort, nicht lesbares JSON). Ergebnis: **Q3 bleibt**. Beide liegen eher unter den
Punkten der Lehrkraft (streng); die bestätigten Punkte begannen als Q3-Vorschläge, was Q3 leicht begünstigt.

## Wie PenPal Modelle vorschlägt (`catalog.plan`)

Kein fester Standard – der Vorschlag hängt immer von der Hardware ab, kommt mit Begründung und lässt sich in
Einstellungen → Modell wechseln (und in der Einrichtung) **direkt pro Zuständigkeit ändern**.

**Ein Modell** liest, verarbeitet und bewertet. **Mehrere Modelle**: bis zu drei Zuständigkeiten –

| Zuständigkeit | Wann | Vorschlag nur, wenn … |
|---|---|---|
| Bewerten & Rückmelden | immer | stärkstes Modell, das hier gut läuft (`recommend()`) |
| Wörtlich abschreiben (Sprache wird bewertet) | Aufgaben mit Schalter „Sprache wird bewertet“ | es deutlich mehr Schülerfehler stehen lässt (≥ +8 Punkte) oder gleich viele und deutlich schneller ist; Inhalt höchstens 4 Punkte schlechter |
| Lesen mit Kontext-Korrektur (Sprache wird nicht bewertet) | übrige Aufgaben, Notizen der Lehrkraft, Klassenlisten | es den Inhalt (höchstens 2 Punkte schlechter) deutlich schneller liest (≤ 75 % der Zeit) und die gesparte Zeit bei 30 Seiten einen Modellwechsel aufwiegt |

Ist das Bewertungsmodell nicht selbst gemessen, gelten die Werte seiner gemessenen Variante (`like`). Passen Lese- und
Bewertungsmodell nicht zusammen in den schnellen Speicher, liest PenPal erst alle Seiten und wechselt dann einmal.

Beispiele mit den Werten oben: **16 GB** → 27B bewertet, 9B liest bei Sprachbewertung, Gemma 4 12B ohne (spart ~6 Min.
pro 30 Seiten), je ein Wechsel pro Durchgang · **12 GB** → 9B für alles · **8 GB / nur Prozessor** → 4B für alles.

**Transparenz im Betrieb:** Die Aktivitätsleiste nennt immer das arbeitende Modell, seine Zuständigkeit und warum
(„… liest gerade die Handschrift – Sprache wird bewertet, also ein Modell, das Schülerfehler stehen lässt“). Vor jedem
Wechsel sagt PenPal, welches Modell aus dem Speicher genommen und welches geladen wird, und warum.

## Nachdenken beim Lesen (#164, 18. Dezember 2026)

Frage: Liest das Modell Handschrift genauer – und lässt es die Fehler der Schüler:innen eher stehen –, wenn es vor dem
Lesen nachdenkt (Stufe „medium“)? Gemessen mit `tools/read_think_test.py`.

- **Modell:** Qwen 3.8 27B (UD-Q3_K_XL) auf der RX 6800, PenPals Zeilenmodus, „Fehler nicht verbessern“.
- **Seiten:** die 24 Seiten der Biologie-Testarbeit (Klasse 7), auf denen die Lehrkraft mindestens eine Zeile
  korrigiert hat. Vergleichsgrundlage ist die Fassung der Lehrkraft (sie lässt die Schülerfehler stehen). Die
  Vergleichsgrundlage vom 7. November liegt nicht mehr vor.
- **Messgrößen:** Ähnlichkeit der ganzen Seite zur Fassung der Lehrkraft (1,0 = gleich) und wie viele der von der
  Lehrkraft korrigierten Zeilen der neue Durchgang genau so liest.

| | Ähnlichkeit | korrigierte Zeilen getroffen | s/Seite (Median) |
|---|---|---|---|
| ohne Nachdenken | 0,789 | 7 von 35 | 40 |
| mit Nachdenken (medium) | 0,795 | 7 von 35 | 75 |

Mit Nachdenken war das Ergebnis auf 8 Seiten besser, auf 9 schlechter, auf 7 gleich. Ein Teil der Zeiten fiel in eine
Phase, in der PenPal auf demselben Rechner geöffnet war.

**Folgerung:** Nachdenken macht das Lesen nicht genauer, aber fast doppelt so langsam – das Lesen bleibt ohne
Nachdenken. Die Suche nach Sprachfehlern (nur wenn Sprache bewertet wird) denkt auf der mittleren Stufe.

## KI-Motoren im Vergleich: Magnitude und Strata (20. Dezember 2026, #205)

RX 6800 (16 GB), 32 GB RAM, Linux. Qwen 4 35B-A3B: „groß“ = UD-Q4_K_M (bei beiden Motoren dieselbe Datei), „klein“ = UD-IQ2_XS.
Je Lauf dieselben 23 Aufgaben (2 Tempoproben, 8 kurze Prüfaufgaben mit fester Antwortform, 1 langer Text, 4 Handschriftseiten,
8 Bewertungen aus 4 bestätigten Arbeiten), Kontext 32k, höchstens 16 GB RAM, die Form steht auch bei der Aufgabe. **Je ein
Durchlauf** – acht Bewertungen sind zu wenig, um die Punkte der Läufe zu vergleichen.

| | unbrauchbar | s/Bewertung | s/Seite | Lesen: Ähnlichkeit zum geprüften Text | mittlerer Abstand zu den bestätigten Punkten |
|---|---|---|---|---|---|
| Magnitude groß, eingebauter Beschleuniger (MTP) | 0 | 39 | 32 | 0,879 | 1,00 |
| Magnitude groß, DFlash2 | 0 | 38 | 27 | 0,879 | 1,31 |
| Magnitude klein, MTP | 0 | 33 | 21 | 0,871 | 1,19 |
| Magnitude klein, DFlash2 | 0 | 29 | 18 | 0,871 | 1,75 |
| Strata groß, 300 Bild-Token | 1 Seite, 1 Bewertung, 1 Prüfaufgabe | 30 | 9 | 0,817 (3 Seiten) | 1,14 (7) |
| Strata groß, 3000 Bild-Token | 1 Bewertung | 24 | 58 | 0,896 | 1,36 (7) |
| … mit MTP | 2 Bewertungen, 3 Prüfaufgaben | 25 | 62 | 0,895 | 1,17 (6) |
| … mit DFlash2 | 3 Prüfaufgaben | 22 | 59 | 0,881 | 1,06 |

Ollama mit Qwen 3.8 27B am Tag davor (andere Anweisung, ohne RAM-Grenze, dieselben 8 Bewertungen): rund 295 s je Bewertung,
Abstand 1,6.

- Ohne die Form bei der Aufgabe ließ Qwen 4 auf 4 von 8 Seiten den äußeren Rahmen weg; mit ihr kamen 8 von 8 in der richtigen Form.
- Niedrigster freier RAM: Magnitude groß 7,9 GB, Magnitude klein 11,7 GB, Strata 13,8 GB.
- Strata ohne Grenzen füllte am 19. Dezember den RAM, das System beendete andere Programme.

### Mistral 5 Nano 95B (NemoChonk Nano 95B-A7B Preview, IQ2_XXS) mit Magnitude

Dieselben 23 Aufgaben und Grenzen, ein Durchlauf. Unterschied: Das Modell kann das Nachdenken nicht abschalten; wo die anderen ohne
Nachdenken arbeiteten, lief es auf der niedrigsten Stufe mit 6000 Token mehr Platz.

| | Mistral 5 Nano | Qwen 4 klein, DFlash2 (zum Vergleich) |
|---|---|---|
| Seiten gelesen | 2 von 4 (zwei bis zur Höchstlänge ohne Ergebnis, je rund 6 min) | 4 von 4 |
| Lesen: Ähnlichkeit zum geprüften Text | 0,756 (2 Seiten) | 0,871 |
| s/Seite | 244 | 18 |
| Prüfaufgaben richtig | 8 von 8 | 8 von 8 |
| s/Bewertung | 95 | 29 |
| mittlerer Abstand zu den bestätigten Punkten | 1,69 (1,3 strenger) | 1,75 (0,6 strenger) |
| Tempo | 33 Token/s (Magnitudes Schätzung: 4) | 60 Token/s |

**Nicht im Katalog:** liest Handschrift unzuverlässig, ist dreimal so langsam und bewertet nicht näher an der Lehrkraft. Von 33 GB passen
nur 8 GB auf die Grafikkarte; mit mehr Grafikspeicher neu messen. Ein Modell, das immer nachdenkt, müsste PenPal erst unterstützen.

Das große Qwen 4 lief in PenPal selbst vollständig durch (Einrichtung, Lesen, Bewerten, Chat, Stopp), war dem kleinen aber nicht erkennbar
überlegen. Ein größeres Qwen 4 als das 35B gab es am 20. Dezember 2026 nicht als GGUF.

### Inkling 2 Mini (IQ3_S, 13 GB) mit Magnitude, DFlash2 (20. Dezember 2026)

Dieselben 23 Aufgaben und 32k Kontext, ein Durchlauf; RAM-Grenze 20 statt 16 GB.

| | Inkling 2 Mini | Qwen 4 klein, DFlash2 (zum Vergleich) |
|---|---|---|
| Handschrift | keine der 4 Seiten brauchbar (Ähnlichkeit 0,00–0,03) | 4 von 4, 0,871 |
| kurze Prüfaufgaben | 5 von 8 | 8 von 8 |
| mittlerer Abstand zu den bestätigten Punkten | 4,00 (im Mittel 3,75 zu streng, viermal 0 Punkte) | 1,75 |
| s/Bewertung | 14 | 29 |

Eine Seite kam mit 627 Token an, bei Qwen 4 mit rund 3200: Das Bild wird vermutlich stark verkleinert. **Nicht angeboten.**

## Kleine Modelle für 8 GB Arbeitsspeicher (28. Dezember 2026, #315)

Ollama 0.40.26, Qualität auf der RX 6800 gemessen, je ein Durchlauf. **Lesen:** sechs unsaubere Seiten, darunter eine volle, hastig
geschriebene A4-Seite (270 Wörter, Vergleichstext vom Foto abgeschrieben, nicht von der Lehrkraft geprüft), sonst der Text in PenPal. Gezählt ist der
Anteil der Wörter, die erkennbar und in der Reihenfolge ankommen: kleine Abweichungen der Schreibweise zählen als richtig, Zahlen müssen
stimmen. **Bewerten:** 8 Bewertungen aus 4 Arbeiten; die Vergleichspunkte sind übernommene Vorschläge eines großen Modells.

| | Lesen, 6 Seiten | volle A4-Seite | Abstand der Punkte | Richtung | |
|---|---|---|---|---|---|
| Qwen 3.5 4B (Q4_K_M, 3,4 GB) | 88 % | 89 % | 3,9 | 2,1 strenger | angeboten |
| Qwen 3.5 2B (Q8, 2,7 GB) | 84 % | 80 % | 2,4 | 0,1 strenger | angeboten |
| Ministral 3 3B (3,0 GB) | 72 % | 50 % | 3,1 | 1,1 strenger | nicht angeboten |
| Gemma 4 E2B (QAT, 4,3 GB) | 47 %, eine Seite in Wiederholungen | 31 % | 3,0 | 1,4 strenger | nicht angeboten |
| zum Vergleich: der Text des großen Modells in PenPal | 98 % | 93 % | – | – | |

Auf fünf der sechs Seiten ist der Vergleichstext aus diesem großen Modell entstanden, seine 98 % sind deshalb geschönt; die A4-Seite nicht.

**Mit Nachdenken unbrauchbar:** Das 2B dachte bei einer Aufgabe bis zur Grenze von 18.000 Token nach. Beide arbeiten in PenPal deshalb ohne.

**Wie ein Laptop mit 8 GB** (nur Prozessor, 4 Kerne eines Desktop-Prozessors, höchstens 5 GB Speicher, kein Auslagern, Kontext 16k):

| | je Seite | je Aufgabe | belegter Speicher |
|---|---|---|---|
| Qwen 3.5 4B | 216 s | rund 50 s | 4,5 GB |
| Qwen 3.5 2B | 210 s | 55–77 s | 3,6 GB |

Ein echter Laptop ist vermutlich langsamer. Macs mit 8 GB sind nicht gemessen, ihre Zeiten in PenPal sind geschätzt.

## Magnitude mit weniger Grafikspeicher (29. Dezember 2026, #322)

Qwen 4 klein (UD-IQ2_XS) mit Magnitude 0.3.41 auf der RX 6800. Grafik- und Arbeitsspeicher sind über Magnitudes eigene Grenzen (`magnitude
memory set`) beschränkt, der Arbeitsspeicher zusätzlich vom System. Dieselben 4 Handschriftseiten und 8 Bewertungen, je ein Durchlauf, Kontext 32k.

| Nachgestellt | Grenze für das Modell | unbrauchbar | s/Seite | s/Bewertung | mittlerer Abstand zu den bestätigten Punkten | erste Antwort nach |
|---|---|---|---|---|---|---|
| Grafikkarte 16 GB | keine | 0 | 23 | 30 | 2,00 | 132 s |
| Grafikkarte 8 GB, Computer mit 16 GB RAM | 7 GB + 10 GB RAM | 0 | 31 | 36 | 2,06 | 313 s |
| Grafikkarte 6 GB, Computer mit 16 GB RAM | 5 GB + 10 GB RAM | startet nicht, 1,5 GB fehlen | – | – | – | – |

- Text zu 94 % gleich wie die geprüfte Fassung, mit 8 und mit 16 GB. Die Seiten sind nicht dieselben wie am 20. Dezember (18 s, 0,871).
- Die erste Antwort dauert beim ersten Mal so lange, weil Magnitude seine Rechenprogramme auf die Aufteilung abstimmt.
- **Grenzen:** eine schnelle Karte mit wenig freigegebenem Speicher, kein echter 8-GB-Computer. Eine echte 8-GB-Karte rechnet meist langsamer, und
  eine langsamere Festplatte bremst zusätzlich. NVIDIA und Windows sind nicht gemessen.

## Maßstab der Lehrkraft bei offenen Fragen (20. Dezember 2026, #200)

Magnitude mit Qwen 4 klein (UD-IQ2_XS, DFlash2), RX 6800. 8 bestätigte Arbeiten, Aufgaben A3 (10 Punkte) und A6 (8 Punkte), je zweimal
ohne und mit den bestätigten Urteilen anderer Arbeiten als Maßstab, dazu einmal mit künstlich strengem Maßstab (60 % der Punkte):
80 Bewertungen, keine gescheitert.

| | Abstand zu den bestätigten Punkten | Richtung | Unterschied zwischen zwei gleichen Läufen |
|---|---|---|---|
| ohne Maßstab | 1,88 / 2,03 | +0,44 / +0,47 | 0,53 |
| mit Maßstab | 1,84 / 1,81 | −0,09 / +0,06 | 0,72 |
| strenger Maßstab | 1,88 | −0,88 | – |

- Die Vorschläge sind im Mittel nicht weiter weg (0,12 Punkte näher, weniger als der Zufall zwischen zwei Läufen): 7 Fälle näher, 2 gleich, 7 weiter weg.
- Die KI folgt dem Maßstab: Mit dem strengen gab sie in 14 von 16 Fällen weniger Punkte, im Mittel 0,86.
- A3 wird vom leicht zu milden (+0,81) zum leicht zu strengen Vorschlag (−0,66), A6 etwas milder. Die Dauer bleibt gleich (32 s).
- **Grenzen:** Die bestätigten Punkte dieser Testarbeit sind unverändert übernommene Vorschläge eines anderen Modells, keine eigenen Urteile
  der Lehrkraft. Amtliche Raster sind nicht gemessen, dafür fehlen bestätigte Testarbeiten.
