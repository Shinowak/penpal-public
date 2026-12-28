# „Wer liest besser“ zählt nur die neuesten 20 bestätigten Seiten je Leser

Die Messung, welcher Leser besser liest, nimmt je Leser nur seine 20 zuletzt gelesenen bestätigten Seiten
(`readers.WINDOW`, Zeitstempel `read_at`). Sonst bremsen Seiten, die eine ältere Version des Turbos gelesen hat, einen
neu trainierten Turbo aus, und die KI prüft ihn weiter, obwohl er inzwischen besser liest. Ältere Seiten ohne
Zeitstempel zählen als die ältesten. (2026-11-21, `1079691`)
