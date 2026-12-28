"""Check the automatic curriculum download against the live official pages (#18).

    .venv/bin/python tools/check_syllabi.py          # every entry of penpal/syllabi.CATALOG, every language

For each entry and language: read the official overview page, pick the file as PenPal would, fetch its first
bytes and check it is a PDF; with --titles also print the first line of text of each European Schools file,
so a wrong pick (e.g. attainment descriptors instead of the syllabus) shows. Needs the internet; not part of the
pre-commit checks. Exit code 1 if anything failed.
"""
import concurrent.futures as cf
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from penpal import syllabi  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (PenPal curriculum download)"}


def _title(url: str) -> str:
    """First words of the PDF (pdftotext), to see which document it is."""
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(syllabi._get(url))
        f.flush()
        txt = subprocess.run(["pdftotext", "-l", "1", f.name, "-"], capture_output=True, text=True).stdout
    return " ".join(txt.split())[:160]


def check(entry: dict, titles: bool) -> list[tuple[bool, str]]:
    out = []
    for lang in entry.get("langs") or ["de"]:
        name = f"{entry['system']}/{entry['level']}/{entry['subject']} [{lang}]"
        for attempt in range(3):  # some servers (Hamburg) drop connections under load
            try:
                url, got = syllabi.resolve(entry, lang)
                req = urllib.request.Request(url, headers=UA | {"Range": "bytes=0-7"})
                with urllib.request.urlopen(req, timeout=40) as r:
                    pdf = r.read(8).startswith(b"%PDF")
                ok = pdf  # a syllabus that exists in another language only is taken in that one – a note, no failure
                note = "" if not pdf or got == lang else f" – note: only in {got}"
                note = " – not a PDF" if not pdf else note
                line = f"{name} {url.rsplit('/', 1)[-1]}{note}"
                if titles and entry["system"] == "es":
                    line += f"\n      {_title(url)}"
                out.append((ok, line))
                break
            except Exception as x:  # noqa: BLE001 – report every failure, go on with the next entry
                if attempt == 2:
                    out.append((False, f"{name} {type(x).__name__}: {str(x)[:100]}"))
                time.sleep(10 * (attempt + 1))  # Hesse answers 503 when asked too often
    return out


def main() -> int:
    titles = "--titles" in sys.argv
    bad = 0
    with cf.ThreadPoolExecutor(2) as ex:
        for lines in ex.map(lambda e: check(e, titles), syllabi.CATALOG):
            for ok, line in lines:
                bad += not ok
                print(("OK   " if ok else "FAIL ") + line, flush=True)
    print(f"\n{'all fine' if not bad else f'{bad} failed'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
