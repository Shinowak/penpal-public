"""Reads an attainment-descriptor table of a European Schools syllabus (bands A–FX as rows, criteria as columns) from
the PDF, word by word with its position – so the wording stays exactly as printed. A developer tool, not part of the
app: its output goes, checked by eye, into penpal/data/es_<subject>_descriptors.json.

    .venv/bin/python tools/es_descriptors.py <pdf> --pages 8-10 --grade 200:270 \
        --cols 270:415,415:545,545:690,690:842 [--top 100] [--bottom 560] [--stop "5.2."]

--grade: x range of the column with the band letters; --cols: x range of each criterion column; --top/--bottom: y range
of the table on a page (cuts header row and page footer); --stop: a word that ends the table. Needs poppler's pdftotext.
Prints JSON {"1": {"A": "...", ...}, "2": {...}} – columns numbered from 1."""
import argparse
import html
import json
import re
import subprocess

BANDS = ("A", "B", "C", "D", "E", "F", "FX")


def words(pdf: str, first: int, last: int):
    out = subprocess.run(["pdftotext", "-f", str(first), "-l", str(last), "-bbox", pdf, "-"],
                         capture_output=True, text=True, check=True).stdout
    for page, body in enumerate(re.split(r"<page ", out)[1:]):
        for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', body):
            x0, y0, x1, y1 = map(float, m.groups()[:4])
            yield page, x0, y0, html.unescape(m.group(5))


def table(pdf, pages, grade, cols, top, bottom, stop=None):
    first, last = map(int, pages.split("-"))
    rows, band = {}, None
    ws = sorted(words(pdf, first, last), key=lambda w: (w[0], round(w[2]), w[1]))
    for page, x, y, w in ws:
        if not top <= y <= bottom:
            continue
        if stop and w == stop:
            break
        if grade[0] <= x < grade[1] and w in BANDS:
            band = w
            continue
        if band is None:
            continue
        for i, (c0, c1) in enumerate(cols, 1):
            if c0 <= x < c1:
                rows.setdefault(str(i), {}).setdefault(band, []).append((page, y, x, w))
    out = {}
    for col, by_band in rows.items():
        for b, ws_ in by_band.items():
            ws_.sort()
            text = " ".join(w for *_, w in ws_)
            text = re.sub(r"(\w)- (\w)", r"\1-\2", text)  # "well-" + "structured" at a line end
            out.setdefault(col, {})[b] = re.sub(r"\s+", " ", text).strip()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--pages", required=True)
    ap.add_argument("--grade", required=True)
    ap.add_argument("--cols", required=True)
    ap.add_argument("--top", type=float, default=100)
    ap.add_argument("--bottom", type=float, default=560)
    ap.add_argument("--stop")
    a = ap.parse_args()
    rng = lambda s: tuple(map(float, s.split(":")))  # noqa: E731
    print(json.dumps(table(a.pdf, a.pages, rng(a.grade), [rng(c) for c in a.cols.split(",")], a.top, a.bottom, a.stop),
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
