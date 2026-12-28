# PenPal installieren (für Kolleg:innen)

PenPal läuft komplett auf deinem Rechner. Installiert wird zuerst nur das Programm; beim ersten Start richtet PenPal
die KI ein und erklärt dabei jeden Schritt: den KI-Motor (Ollama, Magnitude oder, experimentell, Strata) und ein Modell.
Was zu deinem Rechner passt, ist als „hier empfohlen“ markiert – mit Grund, Downloadgröße und der Zeit, die zu erwarten ist.
Alles lässt sich später tauschen: Einstellungen → Einrichtung erneut durchlaufen.

## Windows 10/11

1. `PenPal-Setup-….exe` starten (z. B. vom USB-Stick).
2. Windows warnt vielleicht („Der Computer wurde durch Windows geschützt“), weil PenPal nicht kostenpflichtig signiert
   ist: **Weitere Informationen → Trotzdem ausführen**.
3. Installiert wird nur für dich – **keine Administratorrechte nötig**. Danach PenPal im Startmenü.

## macOS (Apple-Chip, M1 oder neuer)

1. `PenPal-…-macOS.dmg` öffnen und **PenPal** in den Ordner „Programme“ ziehen.
2. Beim ersten Start: **Rechtsklick auf PenPal → Öffnen → Öffnen** (oder Systemeinstellungen → Datenschutz & Sicherheit
   → „Dennoch öffnen“). Grund: PenPal ist nicht bei Apple kostenpflichtig beglaubigt.

## Linux

```sh
tar xzf PenPal-…-Linux.tar.gz && ./install.sh
```

PenPal erscheint im Startmenü. Unter Linux läuft PenPal mit dem Python, GTK und WebKit deines Systems (die lassen sich
nicht zuverlässig mitliefern). `install.sh` prüft das vorher und nennt den passenden Befehl, falls etwas fehlt:

- Arch/CachyOS/Manjaro: `sudo pacman -S --needed python python-gobject gtk3 webkit2gtk-4.1`
- Debian/Ubuntu/Mint: `sudo apt install python3 python3-venv python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1`
- Fedora: `sudo dnf install python3 python3-gobject gtk3 webkit2gtk4.1`

Danach richtet `install.sh` im Installationsordner eine eigene Python-Umgebung ein (einmalig ca. 90 MB aus dem Internet)
und macht einen Selbsttest. Ein Update baut die neue Version neben der bisherigen auf und tauscht sie erst am Ende aus; scheitert es (z. B. ohne Internet), bleibt die bisherige unverändert.

**KI-Motor Ollama:** Die Einrichtung installiert ihn mit einer Passwortabfrage. Wo deine Distribution Ollama selbst
in aktueller Version anbietet (Arch, CachyOS, Manjaro, EndeavourOS; Fedora und openSUSE, sofern ihr Paket mindestens
Version 0.40 hat), kommt es von dort – dann hält der normale System-Updater es aktuell. Sonst (Debian, Ubuntu, Mint,
ältere Fedora …) nimmt PenPal das offizielle Programm von ollama.com; das aktualisiert sich nicht von selbst, deshalb
schaut PenPal höchstens einmal pro Woche nach einer neuen Version und bietet das Update an (dabei wird nur die
Versionsnummer bei GitHub abgefragt).

Für gedruckte Texte auf Scans und Fotos (Arbeitsblätter, Erwartungshorizonte, Lehrpläne, Klassenlisten) nutzt PenPal
unter Linux **Tesseract**, wenn es installiert ist – dann liest es eine Seite in etwa einer Sekunde statt über die KI.
Mit deutschen Sprachdaten installieren, z. B. Arch/CachyOS `sudo pacman -S tesseract tesseract-data-deu tesseract-data-eng`,
Debian/Ubuntu `sudo apt install tesseract-ocr tesseract-ocr-deu`. Ohne Tesseract liest die KI (langsamer).
Auf dem Mac (Apple-Texterkennung) und unter Windows (in Windows eingebaut) ist nichts zu installieren.

## Zusatzmodul „Handschrift-Turbo“ (optional, im Installer wählbar)

Liest Handschrift auf dem Prozessor (Kraken, Open Source) – auch ohne starke Grafikkarte, eine Seite in Sekunden – und
wird mit jeder bestätigten Arbeit genauer (es lernt, sobald alle Texte einer Arbeit bestätigt sind). Ca. 1,2 GB.

- **Windows:** im Installer unter „Selbst auswählen“ an- oder abwählbar (bei „Empfohlen“ dabei).
- **Linux:** `install.sh` fragt nach (ohne Terminal: dabei).
- **macOS:** steckt in der App.

**party-Modell (optional, ca. 1 GB):** eine zweite Lesart des Turbos (party, Apache-2.0, B. Kiessling) – kennt
moderne Handschrift von Anfang an besser, braucht auf dem Prozessor aber eine bis mehrere Minuten pro Seite und lernt
nur mit dem Grafikkarten-Lernpaket dazu. Enthält die zwei Bausteine, aus denen party sein Modell baut (Sprachmodell „bytellama“ und
Bild-Encoder „Swin“) – party lädt nie etwas aus dem Internet nach und läuft auch ohne Netz. Windows: im Installer unter dem Turbo anhakbar; Linux: `install.sh` fragt nach. Gewählt wird die Lesart in
PenPal unter Einstellungen → **Handschrift-Turbo** → „Wie der Turbo liest“.

Von Hand: Liegt der Ordner `turbo` neben PenPal, wird er gefunden; sonst unter Einstellungen → **Handschrift-Turbo** →
„Modul-Ordner wählen…“. party: `model.safetensors` nach `turbo/models/party/`.
macOS: Ist das Modul blockiert, einmal im Terminal `xattr -dr com.apple.quarantine <Pfad zum Ordner turbo>` ausführen.
Bauen: GitHub → Actions → **build-turbo** → „Run workflow“ (danach **build**: holt den neuesten Turbo und das party-Modell
von selbst dazu).

**Grafikkarten-Lernpaket (optional, mehrere GB – AMD/Linux etwa 13 GB, gemessen):** derselbe Turbo, gebaut für die Grafikkarte – NVIDIA unter Windows
und Linux (CUDA), AMD unter Linux (ROCm); nicht für Macs. Damit liest party als **zweiter Leser** mit: In der
Textprüfung zeigt „Vielleicht übersehen?“ Wörter, die party anders liest, als Vorschläge (etwa eine halbe Minute pro
Seite; nichts wird von selbst geändert). party lernt aus den bestätigten Seiten von selbst, wenn die KI ein paar
Minuten nichts zu tun hat (etwa 15 Minuten; gibt nach, sobald die KI gebraucht wird; „Stopp“ beendet es; unter 6,5 GB
Grafikspeicher liest party nur mit). Braucht das party-Modell.

- **Wo es herkommt:** GitHub → Actions → **build-turbo** → Artefakt `PenPal-Handschrift-Turbo-windows-nvidia`,
  `-linux-nvidia` oder `-linux-amd`. Entpacken in einen Ordner `Grafikkarten-Lernpaket-nvidia` (bzw. `-amd`) **neben**
  dem Installer / `install.sh` (z. B. auf dem USB-Stick) – darin liegt dann `turbo/`.
- **Windows:** Liegt der Ordner neben dem Setup, erscheint nach der Komponentenwahl die Seite „Grafikkarten-Lernpaket“
  (angehakt, wenn eine NVIDIA-Karte erkannt wird); es ersetzt dann den normalen Turbo.
- **Linux:** `install.sh` erkennt die Karte (`nvidia-smi` bzw. `/dev/kfd`) und fragt nach, wenn der passende Ordner da ist.
- **Von Hand:** den Ordner `turbo` aus dem Paket statt des normalen Turbos verwenden (Einstellungen → Handschrift-Turbo →
  „Modul-Ordner wählen…“). Ob die Karte erkannt wurde, steht dort unter „Grafikkarten-Lernpaket · <Kartenname>“.

## Speicherorte selbst festlegen

- **PenPal selbst:** Windows fragt im Installationsprogramm nach dem Zielordner; macOS: dorthin ziehen, wo du möchtest;
  Linux: `./install.sh /pfad/zum/ordner` (ohne Angabe fragt das Skript).
- **Beim ersten Start** (Schritt 3 der Einrichtung „Wo soll PenPal speichern?“) wählst du – mit freiem Platz je Laufwerk:
  - **Deine Daten** (Klassen, Fotos, Bewertungen) – Standard: `Dokumente/PenPal`
  - **Ausgaben** (Rückmeldebögen, Excel, Texte, Drucke) – Standard: im Ordner der jeweiligen Aufgabe
  - **KI-Modelle** (mehrere GB) – z. B. eine zweite Festplatte, wenn auf C: wenig Platz ist
  - **KI-Motor Ollama** (Windows, macOS; unter Linux legt die Paketverwaltung den Ort fest)
- **Später ändern:** Einstellungen → „Speicherorte“. Daten und Modelle ziehen mit um (erst kopieren, dann am alten Ort
  löschen); den Fortschritt zeigt PenPal unten an.

## Deinstallieren

Windows: Einstellungen → Apps → PenPal. macOS: PenPal aus „Programme“ löschen. Linux: `~/.local/share/penpal-app` und
`~/.local/share/applications/penpal.desktop` löschen. **Deine Daten bleiben** (Ordner „Dokumente/PenPal“ und die
Einstellungen) – löschen kannst du sie in PenPal unter „Deine Daten“ oder selbst.

## Für Entwickler: Pakete bauen

GitHub → Actions → **build** → „Run workflow“ (oder ein Tag `v0.2.0` hochladen – dann entsteht ein Release).
Jedes Paket wird dabei installiert und ausprobiert (`tools/try_package.py`: Selbsttest, Turbo und party lesen eine Seite).
Veröffentlicht wird nur, wenn alle drei Systeme bestehen. Mit `only` baut und prüft man ein einzelnes System, ohne zu veröffentlichen.
Lokal: `.venv/bin/python -m PyInstaller packaging/penpal.spec --noconfirm`, Prüfung: `dist/PenPal/PenPal --self-test`.
Der Selbsttest prüft auf dem Mac Apples Texterkennung (`apple_text_recognition`) und unter Windows die eingebaute
Windows-Texterkennung (`windows_text_recognition`, Pakete `winrt-*` aus `requirements.txt`) mit einer echten Probeseite.
