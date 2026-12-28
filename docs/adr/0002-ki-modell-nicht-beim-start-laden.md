# Das KI-Modell wird nicht beim Start geladen

Das KI-Modell belegt rund 19 GB Speicher. PenPal lädt es deshalb erst bei der ersten Arbeit, die es braucht, oder wenn
die Lehrkraft den Schalter oben einschaltet; `keep_ai_warm` hält nur ein schon geladenes Modell warm. Der Preis: Die
erste KI-Arbeit nach dem Start wartet auf das Laden. (2026-11-18, `175b8ae`)
