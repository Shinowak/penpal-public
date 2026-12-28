# Die KI bewertet als Checkliste je Erwartung, nicht als Gesamturteil

Die KI prüft jede Erwartung des Erwartungshorizonts einzeln (erfüllt / teilweise / fehlt / trifft nicht zu, mit Zitat-Beleg aus dem
Schülertext); Punkte und Notenvorschlag ergeben sich daraus. Eine ganzheitliche KI-Bewertung war im Test
inkonsistent, die Checkliste deutlich stabiler. Der Preis: mehr KI-Aufrufe und ein Erwartungshorizont mit einzelnen
Erwartungen ist nötig. (2026-11-05)

**Nachtrag 2026-12-10 (#44): Amtliche Raster.** Wo der Lehrplan ein Bewertungsraster mit Stufen vorgibt (Sprache 2 der
Europäischen Schulen: Content 10, Organisation 8, Accuracy 8, Style 4, Lehrplan 2015-01-D-33, S. 28–30), gilt das Raster
statt einer Checkliste. Es ist ein eigener Block („grid“): eine Aufgabenstellung für den ganzen Text, je Kriterium
Höchstpunkte und die Leistungsbeschreibungen wörtlich. Die KI bewertet jedes Kriterium am ganzen Text, wählt die passende Leistungsbeschreibung und
gibt ganze Punkte; die Note ergibt sich aus der Summe. Für Raster-Kriterien wird kein Erwartungshorizont entworfen;
ein Aufgabenblatt oder der Schnellcheck füllen nur die Aufgabenstellung, die Kriterien bleiben. Grund: Der Lehrplan
empfiehlt das Raster „for the assessment of all written production exercises“; seine Leistungsbeschreibungen sind die Erwartungen.

**Nachtrag 2026-12-18 (#173): Punkte folgen der Begründung.** Die Notizen der KI je Erwartung sind meist treffend; die
Punkte bauen jetzt darauf auf. Grundlage in dieser Reihenfolge: die eigenen Notizen, der Erwartungshorizont, das eigene
Nachdenken. In der Antwort steht deshalb je Zeile erst Zitat und Notiz, dann Status und Punkte. „Erfüllt“ gibt weiter
alle Punkte der Zeile, „fehlt“ keine; nur bei „teilweise“ wägt die KI ab (mehr als 0, weniger als die Zeile, sonst
gilt die Hälfte). Setzt die Lehrkraft eine Zeile auf „teilweise“, wo die KI etwas anderes sah, gilt die Hälfte; kehrt sie zum „teilweise“ der KI zurück, gilt wieder deren Abwägung. Ganzheitlich und im Raster
kommen Stärken, Schwächen und Belege zuerst, dann ein Satz Punktebegründung, dann die Punkte. Die Begründung sieht nur
die Lehrkraft, nie der Schüler. Grund: Die Reihenfolge der Antwort bestimmt, worauf das Modell die Punkte stützt; eine
Anfrage, keine zusätzliche Zeit.

**Nachtrag 2026-12-18 (#136): Raster für Sprache 3 und 4.** Sprache 4 bekommt ihr amtliches Raster für schriftliche
Produktion (Lehrplan 2016-07-D-12, Anhang S. 39–40: Content 12, Organisation 12, Accuracy 12, Expression 4, Wortlaut
wörtlich). Sprache 3 nennt Kriterien und Punkte (2022-11-D-33, Anhang 2: Content 9, Organisation 9, Accuracy 9,
Expression 3), aber keine Stufentexte („Agreed Rubric“). Entscheidung der Lehrkraft: der amtliche L4-Wortlaut auf
gleichem Rang. Die Punktstufen für 9 Punkte folgen den Noten der Europäischen Schulen (9 · 8 · 7 · 6 · 5 · 4–3 · 2–0),
bei Expression (3 Punkte) bilden die beiden schwächsten L4-Stufen die 0 – PenPals Aufteilung. Wie bei Sprache 2 gilt
das Raster für alle schriftlichen Arbeiten, nicht nur fürs Abitur.

**Nachtrag 2026-12-19 (#186): Nur der Kern leitet Punkte und ✓/✗-Listen ab.** Das Fenster schickt bei einem Klick auf
✓ ½ ✗ – nur den neuen Status; der Kern (`assess.set_check_status`) setzt ihn, leitet Punkte und Listen ab und speichert.
Auch die Vorschau in „Einheitlichkeit prüfen“ kommt aus dem Kern. Eine teilweise erfüllte Erwartung steht unter ✗ mit
der Notiz oder „unvollständig“, nie mit demselben Text unter ✓ und ✗. Ersetzt ein Klick eingetippte Punkte, sagt PenPal
das (alt → neu, rückgängig mit Strg+Z). Gespeicherte Bewertungen ändern sich erst beim nächsten Klick. Grund: Die Regel
stand doppelt, in Python und im Fenster, und beide Fassungen wichen voneinander ab.

**Nachtrag 2026-12-23 (#303): „Teilweise“ steht im Bogen einmal, mit ½ und der Notiz.** Bisher stand es unter ✓ und unter ✗, nur mit
anderer Zeichensetzung – im Bogen ein Widerspruch. Gespeichert wird die Zeile in der Liste „fehlt“ mit „½ “ am Anfang, damit sie
änderbar bleibt. (Entscheidung der Lehrkraft; bei Stufen in Worten gilt „teilweise erfüllt“ als bestanden.)
