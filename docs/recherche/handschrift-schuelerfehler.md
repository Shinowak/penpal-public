# Handschrift lesen: Schülerfehler bleiben nicht stehen (#296)

Stand 2026-12-22. Frage: Wie liest PenPal Handschrift besser, und welche einfachen Möglichkeiten übersehen wir?

**Ergebnis:** Das größte Problem ist nicht die Bildqualität. Die KI verbessert Rechtschreibfehler beim Lesen. Keine der geprüften
Möglichkeiten behebt das; die Sprachbewertung wird deshalb vorerst ausgegraut (Entscheidung des Nutzers).

## Messung
Drei Seiten (zweimal Biologie Klasse 7, ein Aufsatz S6 in verbundener Schrift), von Claude vom Foto abgeschrieben: 455 Wörter, 33
Schülerfehler, 29 davon im Aufsatz. Kleine Stichprobe; auch die Abschrift kann Fehler enthalten. „Richtig“ zählt Wörter ohne Reihenfolge,
gestrichene Wörter zählen nicht. Modell: Qwen4 35B A3B, 2 Bit (UD-IQ2_XS), mit Magnitude, Temperatur 0.

| Weg | Wörter richtig | Fehler verbessert (von 33) |
|---|---|---|
| **heute: Zeilen mit Position, 2048 px** | 0,848 | 24 |
| 1448 px | 0,662 (eine Seite ohne Ergebnis) | 26 |
| 2400 px (volle Auflösung) | 0,831 | 26 |
| mit Fach und Aufgaben als Kontext | 0,862 | 23 |
| nur Text, ohne Positionen | 0,831 | 24 |
| nur Text, Gedrucktes ausdrücklich weglassen | 0,866 | 26 |
| strenger Auftrag (Buchstabe für Buchstabe, Beispiele) | 0,851 | 21 |
| nur Text, strenger Auftrag, Gedrucktes weglassen | 0,846 | 24 |
| jede Zeile einzeln | 0,829 | 23 |
| jede Zeile einzeln, strenger Auftrag | 0,829 | 21 |
| Handschrift-Turbo (Kraken, 1.364 gelernte Zeilen) | 0,281 | 0 |
| party (1.364 gelernte Zeilen) | 0,626 | 10 |
| PaddleOCR v5, lateinisch (8 MB) | 0,257 | 0 |
| TrOCR deutsch (2,2 GB) | 0,466 | 2 |

PaddleOCR als Schiedsrichter zwischen zwei Schreibweisen: die des Schülers bevorzugt in 20 von 29 Fällen, die richtige gegenüber einem
erfundenen Fehler aber nur in 2 von 36. Die kürzere Fassung gewinnt meist, das hilft also nicht.

„Nur Text, Gedrucktes weglassen“ liest etwa doppelt so schnell wie heute und nicht schlechter, liefert aber keine Zeilenpositionen (Zeile über dem
Text, Neulesen einzelner Zeilen).

Beispielzeilen derselben Person (Aufsatzseite, Zeilenbild mit fehlertreuer Abschrift vor der Seite; gezählt nur auf den übrigen Zeilen):

| Beispiele | Wörter richtig (von 226) | Fehler stehen geblieben (von 21) |
|---|---|---|
| 0 | 183 | 1 |
| 2 | 179 | 2 |
| 4 | 173 | 2 |

## Was andere gefunden haben
- [When VLMs “Fix” Students, EMNLP 2026](https://aclanthology.org/2026.emnlp-main.476.pdf): dasselbe bei handschriftlicher Mathematik. Größere
  Modelle einer Familie verbessern häufiger; ein strengerer Auftrag half kaum.
- [Recognizing Learner Handwriting Retaining Orthographic Errors, BEA 2023](https://aclanthology.org/2023.bea-1.28.pdf): deutsche Schülertexte.
  Zeichenleser (CTC), mit rund 12.200 fehlertreu abgeschriebenen Zeilen trainiert: 10,7 % falsche Zeichen, 34,7 % falsche Wörter; mit Wörterbuch
  samt erzeugten Fehlern bestenfalls 9,0 % und 25,9 %.
- [In-Context Learning for HTR, 2026](https://arxiv.org/pdf/2609.37195): Beispielzeilen im Auftrag helfen meist, der größte Teil schon mit
  zwei bis vier. In PenPal gemessen, ohne Nutzen (siehe unten).
- [OmniHandwritingOCR, 2026](https://arxiv.org/pdf/2608.18586): Modellgröße allein entscheidet nicht.

## Offener Weg
Zeichenleser mit fehlertreu abgeschriebenen Zeilen trainieren, der der KI widerspricht, wo sie verbessert. Die heutigen Lernzeilen des Turbo
können selbst verbesserte Wörter enthalten; das ist nicht gezählt.

Nicht gemessen: Grammatik (nur Rechtschreibung gezählt), andere Sprachen als Deutsch, andere Modelle und Quantisierungen.
