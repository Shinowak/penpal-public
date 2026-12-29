"""Draws the download buttons of the README (docs/img/<lang>-download[-<system>].svg). Not part of the app.
    python tools/ui/download_buttons.py"""
from pathlib import Path

WORDS = {
    "de": {"": ("PenPal herunterladen", "für Windows, Mac und Linux · kostenlos"),
           "-windows": ("Für Windows herunterladen", "Windows 10 und 11 · 1,2 GB"),
           "-mac": ("Für Mac herunterladen", "Apple-Chip, M1 oder neuer · 1,3 GB"),
           "-linux": ("Für Linux herunterladen", "1,4 GB")},
    "en": {"": ("Download PenPal", "for Windows, Mac and Linux · free"),
           "-windows": ("Download for Windows", "Windows 10 and 11 · 1.2 GB"),
           "-mac": ("Download for Mac", "Apple chip, M1 or newer · 1.3 GB"),
           "-linux": ("Download for Linux", "1.4 GB")},
}


def button(title: str, more: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="380" height="76" viewBox="0 0 380 76" role="img" '
            f'font-family="system-ui, -apple-system, Segoe UI, sans-serif"><title>{title}, {more}</title>'
            '<rect width="380" height="76" rx="12" fill="#0b5cd5"/>'
            '<path d="M38 20v26m-11-11 11 11 11-11M25 56h26" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<text x="74" y="36" font-size="21" font-weight="700" fill="#fff">{title}</text>'
            f'<text x="74" y="58" font-size="14" fill="#fff">{more}</text></svg>\n')


if __name__ == "__main__":
    for lang, buttons in WORDS.items():
        for name, words in buttons.items():
            (Path(__file__).resolve().parents[2] / "docs" / "img" / f"{lang}-download{name}.svg").write_text(button(*words), encoding="utf-8")
