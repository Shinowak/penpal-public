# Der KI-Motor ist wählbar: Ollama, Magnitude oder Strata

Die Lehrkraft wählt in der Einrichtung, welches Programm die KI ausführt. Ollama bleibt Standard (am längsten erprobt, läuft
fast überall); Magnitude und Strata führen größere Modelle schneller aus. Ein neuer Motor wird erst übernommen, wenn sein
Modell den Test bestanden hat. `ollama.py` bleibt die eine Stelle, über die PenPal mit der KI spricht, und gibt die Arbeit an
den Motor aus `engines.py` weiter – Lesen, Bewerten und Chat wissen nicht, wer antwortet.

Andere Motoren werden nicht beim Wort genommen: Strata bittet das Modell nur um die Form der Antwort, und auch mit der Form
direkt bei der Aufgabe kamen einzelne falsche Antworten. PenPal prüft deshalb die Form, fragt einmal neu und sagt es sonst der
Lehrkraft. Strata startet nur mit Grenzen und genug freiem Arbeitsspeicher, weil es ohne sie andere Programme verdrängt hat.
Stratas Beschleuniger (DFlash2) ist wählbar und anfangs aus: etwas schneller, aber mehr Antworten in falscher Form.
Messwerte: `docs/model-tests.md`. (2026-12-20, #205, #208, #209)

Nachtrag 2026-12-23 (Lehrkraft, #308): Die Einrichtung empfiehlt den Motor nach dem Computer: Magnitude, wo ein damit getestetes
Qwen 4 in den schnellen Speicher passt (auch unter Windows und auf dem Mac, obwohl dort noch nicht erprobt), sonst Ollama. Sie nennt den
Grund, was gemessen und was geschätzt ist, und was noch nicht erprobt ist. Jede Wahl lässt sich später ändern, auch nach einem Fehler.

Nachtrag 2026-12-29 (Lehrkraft, #322): Magnitude auch ab 8 GB Grafikspeicher und 16 GB Arbeitsspeicher. Es verteilt Qwen 4 auf
Grafikkarte, Arbeitsspeicher und Festplatte; mit auf 8 GB begrenztem Grafikspeicher gemessen, mit 6 GB startete es nicht. Darunter,
auf Macs mit weniger als 24 GB und ohne Grafikkarte bleibt es bei Ollama, weil dafür Messungen fehlen.
