<div align="center">

<img src="web/icons/penpal.svg" alt="" width="72">

# PenPal

**Von der Handschrift zum begründeten Rückmeldebogen – auf dem eigenen Computer der Lehrkraft.**

PenPal liest Fotos handschriftlicher Schülerarbeiten, zeigt den Text zum Prüfen neben dem Original<br>
und bereitet die Bewertung nach dem eigenen Erwartungshorizont vor.<br>
**Die KI schlägt vor. Die Lehrkraft entscheidet.**

[Herunterladen](https://github.com/Shinowak/penpal-public/releases) · [Installieren](docs/INSTALL.md) · [So arbeitet PenPal](#so-arbeitet-penpal) · [Datenschutz](#datenschutz) · [English](README.md) · **Deutsch**

![Stand: Tester-Version](https://img.shields.io/badge/Stand-Tester--Version-E08A00)
![Die KI läuft lokal](https://img.shields.io/badge/KI-l%C3%A4uft%20lokal-1A8F4A)
![Windows · macOS · Linux](https://img.shields.io/badge/Windows%20·%20macOS%20·%20Linux-555)
![Lizenz EUPL-1.2](https://img.shields.io/badge/Lizenz-EUPL--1.2-2F6FDE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/de-texts-dark.png">
  <img src="docs/img/de-texts.png" alt="PenPal, Schritt Texte: links die handschriftliche Seite, rechts jede Zeile mit dem gelesenen Text" width="900">
</picture>

</div>

## Wozu PenPal

Handschriftliche Arbeiten zu korrigieren kostet Abende und Wochenenden: entziffern, jede Antwort mit dem
Erwartungshorizont vergleichen, für alle einen fairen, begründeten Bogen schreiben. Vieles davon kann KI abnehmen – aber
Schülerarbeiten sind personenbezogene Daten Minderjähriger, und die meisten KI-Werkzeuge schicken sie in eine Cloud.

| | |
|---|---|
| 🔒 **Bleibt auf deinem Computer** | Das KI-Modell läuft lokal. Keine Cloud, kein Konto, keine Telemetrie. |
| ✍️ **Liest Handschrift** | Jede Zeile des Fotos steht neben dem gelesenen Text und lässt sich gleich korrigieren. |
| ⚖️ **Bewertet nach deinem Erwartungshorizont** | Jede Erwartung wird einzeln geprüft, mit Zitaten aus dem Schülertext als Beleg, wo es welche gibt. |
| 🧑‍🏫 **Du entscheidest** | Nichts gilt, bevor du es bestätigst. Deine eigene Note hat immer Vorrang. |

## So arbeitet PenPal

**1 · Arbeit & Kriterien** – Aufgaben, Punkte und Erwartungshorizont eintragen, aus einer Datei lesen oder von der KI
entwerfen lassen. Du legst fest, worauf es ankommt, wie streng und in welchem Ton. Ohne deine Vorgaben keine KI-Bewertung.

**2 · Abgaben** – Alle Fotos der Klasse auf einmal ablegen. PenPal liest die Namen und ordnet die Seiten zu.

**3 · Texte** – Den Text Zeile für Zeile mit dem Foto vergleichen.

**4 · Bewerten** – Deine erste Einschätzung steht neben PenPals Checkliste. Den Bewertungsvorschlag ändern, besprechen oder
bestätigen.

**5 · Ausgeben** – Rückmeldebögen als Word-Dateien (auch als PDF, wenn LibreOffice installiert ist), eine Klassenübersicht und
eine Excel-Tabelle.

<img src="docs/img/de-assess.png" alt="Schritt Bewerten: Notenvorschlag, die erste Einschätzung der Lehrkraft neben PenPals Checkliste und der Rückmeldebogen mit den Begründungen" width="900">

<details>
<summary><b>Weitere Bilder</b>: Arbeit & Kriterien, Abgaben, Ausgeben</summary>
<br>
<img src="docs/img/de-setup.png" alt="Schritt Arbeit und Kriterien: Aufgaben mit Punkten, Erwartungshorizont und die Vorgaben der Lehrkraft" width="900">
<img src="docs/img/de-subs.png" alt="Schritt Abgaben: alle Schülerinnen und Schüler mit Fotos, Stand des Textes, Bewertung und Note" width="900">
<img src="docs/img/de-export.png" alt="Schritt Ausgeben: Durchschnitt, Notenspiegel und die am häufigsten verfehlten Erwartungen" width="900">
</details>

Die Bilder zeigen eine erfundene Klasse, keine echten Schüler:innen.

## Was PenPal kann

- **Europäische Schulen zuerst:** die Fächer der Europäischen Schulen mit ihren amtlichen Bewertungskriterien, gelesen aus
  dem offiziellen Lehrplan, und ihre Notenskalen (A–FX, 0–10).
- **Auch für andere Schulen:** deutsche Skalen (1–6, 0–15 Punkte, Dezimalnoten), Prozent oder deine eigene Skala.
- **Gleicher Maßstab für alle:** *Einheitlichkeit prüfen* vergleicht die Urteile innerhalb der Klasse.
- **Ein Assistent, der die Arbeit kennt:** ein Gespräch für jede Klassenarbeit und eines für jede Abgabe. Er beantwortet
  Fragen und schlägt Änderungen als Karten vor. Du übernimmst sie oder nicht.
- **Lernt sichtbar von dir:** Änderst du Vorschläge öfter auf dieselbe Weise, schlägt PenPal eine Regel vor, die du lesen,
  ändern und löschen kannst. Der optionale Handschrift-Turbo lernt aus geprüften Texten die
  Handschriften deiner Klasse.
- **KI wählen und tauschen:** Die Einrichtung schlägt KI-Motor und Modell für deinen Computer vor, mit Grund, Downloadgröße
  und erwarteter Zeit. Beides lässt sich später ändern.
- Deutsch und Englisch, hell und dunkel, mit Erklärungen neben den Bedienelementen.

## Was noch nicht geht

- **Sprache in Handschrift beurteilen.** Beim Lesen verbessert die KI viele Rechtschreibfehler still (24 von 33 in einer
  eigenen kleinen Messung). Bei handschriftlichen Arbeiten beurteilt deshalb die Lehrkraft die Sprache am Foto. Getippte Arbeiten sind
  nicht betroffen.
- **Fehlerfrei lesen.** Darum ist das Prüfen der Texte ein eigener Schritt.
- **Auf jedem Computer gut laufen.** Ohne Grafikkarte kann das Lesen einer Seite mehrere Minuten dauern. Bei 8 GB
  Arbeitsspeicher passt nur ein kleines Modell: Es liest ungenauer, und seine Punktvorschläge sind nur ein grober Anhaltspunkt.

Das ist eine **Tester-Version**. Entwickelt und benutzt wird PenPal unter Linux mit einer AMD-Grafikkarte. Die Pakete für
Windows und macOS werden beim Bauen automatisch installiert und ausprobiert. Auf echten Windows- und Mac-Computern und mit
NVIDIA-Grafikkarten ist PenPal **noch nicht getestet**.

## Installieren

Lade das Paket für dein System von den [Veröffentlichungen](https://github.com/Shinowak/penpal-public/releases) und folge
[`docs/INSTALL.md`](docs/INSTALL.md). Beim ersten Start richtet PenPal die KI ein und erklärt jeden Schritt.

| Dein Computer | Diesen KI-Motor schlägt die Einrichtung vor |
|---|---|
| Grafikkarte ab 16 GB, Mac ab 24 GB | [Magnitude](https://magnitude.dev) |
| Grafikkarte mit 8 bis 12 GB, Mac mit 16 GB, Laptop mit 16 GB (langsam) | [Ollama](https://ollama.com) |
| 8 GB Arbeitsspeicher ohne Grafikkarte, Mac mit 8 GB, Grafikkarte mit 6 GB | [Ollama](https://ollama.com) mit einem kleinen Modell (mit Grenzen, siehe oben) |

[Strata](https://github.com/Niko1221/Strata) lässt sich als dritter, experimenteller KI-Motor wählen. Macs brauchen einen Apple-Chip (M1 oder neuer).

<details>
<summary><b>Aus dem Quelltext starten</b> (Linux, macOS)</summary>

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

Unter Linux nutzt PenPal GTK und WebKit der Distribution (`python-gobject`, `webkit2gtk-4.1`).
</details>

## Datenschutz

- **Schülerarbeiten verlassen den Computer nie.** PenPal nutzt das Internet nur für Programme, Modelle und Updates und um
  offizielle Lehrpläne zu holen.
- **Namen werden vor dem Bewerten verborgen.** Namen im Text werden unkenntlich gemacht, Namen auf Fotos
  abgedeckt. Im Zweifel verbirgt PenPal lieber zu viel als zu wenig.
- **Alles ist sichtbar und löschbar.** Die Daten liegen in gewöhnlichen Ordnern unter `Dokumente/PenPal`, und PenPal
  kann dich für jede Klasse an ein Löschdatum erinnern.
- **KI-Inhalte sind gekennzeichnet**, im Fenster und auf dem Rückmeldebogen.

> [!IMPORTANT]
> PenPal ist keine Rechtsberatung. Nach der EU-KI-Verordnung ist KI, die Lernergebnisse bewertet, grundsätzlich
> Hochrisiko. PenPal ist als vorbereitendes Werkzeug gebaut; ob die Ausnahme für solche Werkzeuge greift, ist rechtlich
> nicht geklärt. Binde vor dem Einsatz mit echten Schülerarbeiten die Schulleitung und die oder den
> Datenschutzbeauftragten ein. Einzelheiten: [`docs/KONZEPT.md`](docs/KONZEPT.md#recht-keine-rechtsberatung).

## Mitmachen

Fehler gefunden oder etwas vermisst? Eröffne ein [Issue](https://github.com/Shinowak/penpal-public/issues), bitte **ohne Namen,
Fotos oder Texte von Schüler:innen**. Größere Änderungen bitte vorher in einem Issue besprechen. Beiträge stehen unter
derselben Lizenz.

Zum Weiterlesen: [Konzept](docs/KONZEPT.md) · [Regeln der Oberfläche](docs/DESIGN.md) · [Entscheidungen](docs/adr/) ·
[Begriffe](GLOSSARY.md) · [Messungen der Modelle](docs/model-tests.md)

## Lizenz

Copyright © 2026 Maik Nowak. Lizenziert unter der [EUPL-1.2](LICENSE), der Open-Source-Lizenz der Europäischen Union.

Du darfst PenPal kostenlos nutzen, ändern und weitergeben. Wer es weitergibt, geändert oder nicht, oder anderen über ein
Netzwerk anbietet, muss die Urheberhinweise behalten, Änderungen kennzeichnen und den Quelltext unter derselben Lizenz
offenlegen (oder unter einer, die die EUPL als vereinbar nennt). Am Namen PenPal gibt die Lizenz kein Recht. Es gilt der Text
der Lizenz, nicht diese Zusammenfassung. Fremde Bestandteile behalten ihre eigenen Lizenzen, siehe
[`requirements.txt`](requirements.txt) und *Über PenPal* im Programm.

Gebaut von Maik Nowak zusammen mit Claude (Anthropic).
