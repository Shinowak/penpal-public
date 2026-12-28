"""Printed text (computer type) on scans and photos – read by the computer's own text recognition: on a Mac Apple's
(Vision, as Live Text), on Windows the one built into Windows (Windows.Media.Ocr), on Linux Tesseract if installed.
A page in about a second instead of an AI reading – for worksheets, marking schemes, curricula and class lists.
Handwriting stays with the AI (and Apple/Handschrift-Turbo, see readers.py): these recognisers are made for print.
Nothing here leaves the computer. If a recogniser is missing or the result does not look like printed text, the
caller falls back to the AI."""
from __future__ import annotations

import io
import logging
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config

log = logging.getLogger("penpal")



def _plain_dir():
    from . import library  # the page as a plain picture only inside PenPal's folder, emptied at every start
    return library.plain_temp_dir()

def engine() -> str | None:
    """Which recogniser this computer has: 'apple', 'windows', 'tesseract' or None."""
    if sys.platform == "darwin":
        from . import readers
        return "apple" if readers.apple_available() else None
    if sys.platform == "win32":
        try:
            from winrt.windows.media.ocr import OcrEngine  # noqa: F401
            return "windows"
        except ImportError:
            return None
    return "tesseract" if shutil.which("tesseract") else None


def enabled() -> str | None:
    """The recogniser to use now – None when there is none or the teacher switched it off."""
    return engine() if config.load().get("print_ocr", True) else None


def read(jpeg: bytes, lang: str = "de") -> str:
    """Text of one printed page ('' if there is no recogniser or it failed – the caller then asks the AI)."""
    eng = enabled()
    if not eng:
        return ""
    try:
        if eng == "apple":
            from . import readers
            return readers.apple_read(jpeg, lang, keep=False)["text"]  # printed text: language correction helps
        if eng == "windows":
            return _windows(jpeg, lang)
        return _tesseract(jpeg, lang)
    except Exception as e:  # noqa: BLE001 – any failure: the AI reads instead
        log.warning("printed-text recognition (%s) failed: %s", eng, e)
        return ""


WORD = re.compile(r"^[A-Za-zÄÖÜäöüßÀ-ÿ][A-Za-zÄÖÜäöüßÀ-ÿ'’.-]*[,.;:!?)]?$")


def is_print(text: str, min_chars: int = 40) -> bool:
    """Does this look like printed text that was read well? Enough text, and most tokens are ordinary words
    (a print recogniser on handwriting or a diagram gives fragments like 'l1 ~a ,,r')."""
    words = text.split()
    if len(text.strip()) < min_chars or len(words) < 5:
        return False
    plain = sum(1 for w in words if WORD.match(w) or w.isdigit() or re.fullmatch(r"[\d.,:/%–-]+", w))
    return plain / len(words) >= 0.7


# ------------------------------------------------------------------ Windows (Windows.Media.Ocr, built in)

def _windows(jpeg: bytes, lang: str) -> str:
    """Windows' own text recognition via the WinRT packages (winrt-Windows.Media.Ocr …). Uses the recognition
    language of the teacher's language if Windows has it, else the languages of the Windows profile."""
    import asyncio

    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage import FileAccessMode, StorageFile

    jpeg = _fit(jpeg, int(OcrEngine.max_image_dimension))
    with tempfile.TemporaryDirectory(dir=_plain_dir()) as tmp:
        f = Path(tmp) / "page.jpg"
        f.write_bytes(jpeg)

        async def run() -> str:
            file = await StorageFile.get_file_from_path_async(str(f))
            stream = await file.open_async(FileAccessMode.READ)
            bitmap = await (await BitmapDecoder.create_async(stream)).get_software_bitmap_async()
            tag = {"de": "de-DE", "en": "en-GB"}.get(lang, "en-GB")
            ocr = (OcrEngine.try_create_from_language(Language(tag)) if OcrEngine.is_language_supported(Language(tag))
                   else None) or OcrEngine.try_create_from_user_profile_languages()
            if ocr is None:
                return ""
            result = await ocr.recognize_async(bitmap)
            return "\n".join(line.text for line in result.lines)
        return asyncio.run(run())


def _fit(jpeg: bytes, max_side: int) -> bytes:
    from PIL import Image
    img = Image.open(io.BytesIO(jpeg))
    if max(img.size) <= max_side:
        return jpeg
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=90)
    return buf.getvalue()


# ------------------------------------------------------------------ Linux (Tesseract, if installed)

def _tesseract(jpeg: bytes, lang: str) -> str:
    exe = shutil.which("tesseract")
    have = set(subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=20).stdout.split())
    order = ["deu", "eng", "fra"] if lang == "de" else ["eng", "deu", "fra"]
    langs = "+".join(x for x in order if x in have) or "eng"
    with tempfile.TemporaryDirectory(dir=_plain_dir()) as tmp:
        f = Path(tmp) / "page.jpg"
        f.write_bytes(jpeg)
        out = subprocess.run([exe, str(f), "-", "-l", langs], capture_output=True, text=True, timeout=120)
    return out.stdout.strip()
