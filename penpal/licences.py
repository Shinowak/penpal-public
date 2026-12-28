"""What comes with PenPal, by whom and under which licence – shown in "About PenPal" (#314).

PARTS is the one list. The licence texts of everything in a package, also of the parts of the parts, are collected while
it is built (tools/collect_licences.py) into LICENCES.txt: beside PenPal's own files, and beside the Handschrift-Turbo.
A new library in requirements.txt without a line here makes tests/test_licences.py fail."""
import sys
from pathlib import Path

FILE = "LICENCES.txt"


def _p(name: str, licence: str, de: str, en: str, *, by: str = "", url: str = "", on: str = "", turbo: bool = False) -> dict:
    return {"name": name, "licence": licence, "use": {"de": de, "en": en}, "by": by, "url": url, "on": on, "turbo": turbo}


# on: only on this system (sys.platform). turbo: comes with the Handschrift-Turbo
PARTS = [
    _p("Python", "PSF-2.0", "Programmiersprache", "programming language"),
    _p("pywebview", "BSD-3-Clause", "Fenster", "window"),
    _p("bottle", "MIT", "Hilfsteil von pywebview", "helper of pywebview"),
    _p("proxy_tools", "BSD-3-Clause", "Hilfsteil von pywebview", "helper of pywebview"),
    _p("typing_extensions", "PSF-2.0", "Hilfsteil von pywebview und python-docx", "helper of pywebview and python-docx"),
    _p("pythonnet · clr_loader", "MIT", "Fenster unter Windows", "window on Windows", on="win32"),
    _p("python-docx", "MIT", "Word-Dateien", "Word files"),
    _p("lxml", "BSD-3-Clause", "Hilfsteil von python-docx", "helper of python-docx"),
    _p("openpyxl · et_xmlfile", "MIT", "Excel-Dateien", "Excel files"),
    _p("xlrd", "BSD-3-Clause", "ältere Excel-Dateien", "older Excel files"),
    _p("pypdfium2", "Apache-2.0 / BSD-3-Clause", "PDF-Dateien lesen", "reading PDF files"),
    _p("Pillow", "MIT-CMU", "Fotos", "photos"),
    _p("pi-heif", "BSD-3-Clause", "iPhone-Fotos (mit libheif und libde265, LGPL-3.0)", "iPhone photos (with libheif and libde265, LGPL-3.0)"),
    _p("qrcode", "BSD-3-Clause", "QR-Codes auf dem Bogen", "QR codes on the sheet"),
    _p("colorama", "BSD-3-Clause", "Hilfsteil von qrcode", "helper of qrcode", on="win32"),
    _p("numpy", "BSD-3-Clause", "Bildprüfung", "checking pictures"),
    _p("cryptography", "Apache-2.0 / BSD-3-Clause", "Verschlüsselung", "encryption"),
    _p("cffi", "MIT-0", "Hilfsteil von cryptography", "helper of cryptography"),
    _p("pycparser", "BSD-3-Clause", "Hilfsteil von cryptography", "helper of cryptography"),
    _p("pyobjc-framework-Vision", "MIT", "Verbindung zur Apple-Texterkennung und zum Fenster",
       "connection to Apple's text recognition and the window", on="darwin"),
    _p("pywinrt", "MIT", "Verbindung zur Windows-Texterkennung", "connection to the Windows text recognition", on="win32"),
    _p("Inter", "SIL OFL 1.1", "Schrift", "font", by="The Inter Project Authors", url="https://github.com/rsms/inter"),
    _p("Kraken", "Apache-2.0", "liest Handschrift", "reads handwriting", by="Benjamin Kiessling", url="https://kraken.re", turbo=True),
    _p("PyTorch", "BSD-3-Clause", "rechnet für Kraken und party", "computes for Kraken and party", turbo=True),
    _p("McCATMuS", "CC-BY-4.0", "Grundmodell für Handschrift, unverändert", "base model for handwriting, unchanged",
       by="Alix Chagué", url="https://doi.org/10.5281/zenodo.13788177", turbo=True),
    _p("party", "Apache-2.0", "zweiter Leser und sein Modell", "second reader and its model",
       by="Benjamin Kiessling", url="https://doi.org/10.5281/zenodo.20642057", turbo=True),
    _p("bytellama-43m", "Apache-2.0", "Baustein von party", "part of party", by="Benjamin Kiessling",
       url="https://huggingface.co/mittagessen/bytellama-43m-cc", turbo=True),
    _p("Swin Transformer", "MIT", "Baustein von party (über timm)", "part of party (through timm)", by="Ze Liu et al., Microsoft",
       url="https://huggingface.co/timm/swin_base_patch4_window7_224.ms_in22k_ft_in1k", turbo=True),
]


def parts() -> list[dict]:
    return [p for p in PARTS if p["on"] in ("", sys.platform)]


def files(app: Path, turbo: Path | None) -> dict[str, str]:
    """The licence texts that are here. PenPal started from its source has none of its own: pip put them beside each library."""
    return {k: str(d / FILE) for k, d in (("penpal", app), ("turbo", turbo)) if d and (d / FILE).is_file()}
