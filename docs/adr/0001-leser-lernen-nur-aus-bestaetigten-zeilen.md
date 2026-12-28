# Leser lernen nur aus Zeilen, die die Lehrkraft bestätigt hat

Die Leser (Handschrift-Turbo, KI …) werden nur mit Zeilen trainiert, die die Lehrkraft bestätigt hat –
nie mit Korrekturen der KI oder eines anderen Lesers, auch wenn der als besser gemessen wurde. Die Messung „wer liest
besser“ (`readers.scoreboard`) entscheidet nur, wer wen prüft. So kann sich kein Lesefehler über das Training
fortpflanzen; der Preis ist, dass ein Leser langsamer besser wird. (vor 2026-11-18, festgehalten 2026-11-26)

**Nachtrag 2026-12-11 (#147): Kraken lernt auch von party.** Auf Wunsch der Lehrkraft lernt der schnelle Leser
(Kraken) zusätzlich aus den Zeilen, die party auf noch nicht bestätigten Seiten gelesen hat – party liest deutlich
genauer, Kraken wird so schneller besser. Bestätigt oder korrigiert die Lehrkraft eine Seite, tritt ihre Fassung an
die Stelle der party-Zeilen. Ob ein neues Kraken-Modell behalten wird, misst PenPal **nur an bestätigten Zeilen**, die
vom Lernen zurückgehalten werden (jede zehnte) – nie an party-Zeilen, sonst hieße „besser“ nur „liest wie party“.
party selbst lernt weiter nur aus bestätigten Zeilen, damit sich kein Fehler im Kreis verstärkt. Ein älterer
Handschrift-Turbo (vor Stand 4) kann keine eigene Prüfmenge annehmen und bekommt deshalb keine party-Zeilen. Preis: Ein Fehler, den party
macht und die Lehrkraft nie korrigiert, kann in Kraken landen.
Übergang: Das Modell von vor dieser Änderung hat die Prüfzeilen selbst gelernt und liest sie zu gut. Beim ersten
fairen Vergleich darf das neue Modell bis zu 3 Prozentpunkte darunter bleiben, wenn es mindestens 10 Punkte besser
liest als das Grundmodell, das keine Zeile gelernt hat. Ist so ein Modell behalten, gilt der strenge Vergleich.
