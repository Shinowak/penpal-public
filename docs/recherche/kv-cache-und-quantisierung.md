# Komprimierter Zwischenspeicher (KV-Cache) und stärkere Quantisierung (#157)

Gemessen am 2026-12-16 auf dem Desktop (`cachyos-desktop`, AMD RX 6800 16 GB, ROCm, Ollama 0.40.22),
Modell Qwen 3.8 27B UD-Q3_K_XL (14 GB). Quelle: Ollama-Protokoll (`journalctl -u ollama`), Testdaten.

## Was schon eingestellt ist
Die systemd-Einstellung von Ollama (`/etc/systemd/system/ollama.service.d/override.conf`) setzt bereits
`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q4_0` und `OLLAMA_CONTEXT_LENGTH=57344`.
Das Protokoll bestätigt: `flash_attn = enabled`, alle 66 Schichten auf der Grafikkarte.

## Messwerte
- Zwischenspeicher bei 57 344 Tokens: **1008 MiB** (K und V je 504 MiB, q4_0). Das Modell legt ihn nur in
  **16 von 64 Schichten** an (gemischte Architektur). In f16 wären es ungefähr 3,6 GB, bei 16k Kontext ungefähr 1 GB.
- Schreiben: **≈ 25 Tokens/s** (39 ms je Token), gleich bei kurzen und langen Anfragen.
- Einlesen der Anfrage: **≈ 275–380 Tokens/s**.

## Bewertung
- Der Kontext ist auf diesem Gerät nicht der Engpass: 57k Tokens kosten 1 GB. PenPal fordert je Anfrage nur
  16k an (`ollama.NUM_CTX`). Mehr bräuchte nur der Chat mit vielen Abgaben.
- Das Tempo hängt an den Modellgewichten (14 GB werden für jedes Token gelesen). Q2 statt Q3 würde etwa
  20–25 % weniger Daten bedeuten. Das ist eine Schätzung aus dem Größenverhältnis, nicht gemessen. Dafür würde das
  Modell beim Abhaken der Erwartungen spürbar unzuverlässiger. Abgeraten.
- Mehr Tempo brächte ein MoE-Modell (z. B. `qwen3-vl:30b-a3b`, ≈ 3 Mrd. aktive Parameter). Dafür müsste man
  auf denselben Testabgaben vergleichen, ob es gleich abhakt.
- Für Kolleg:innen: Startet PenPal Ollama selbst (`ollama.py`, Windows/Mac/Linux ohne Dienst), sind
  Flash Attention und der komprimierte Zwischenspeicher nicht gesetzt. Ein sicherer Gewinn wäre `q8_0`,
  denn er verliert kaum Qualität. Ohne Unterstützung der Grafikkarte schaltet Ollama Flash Attention selbst ab.
