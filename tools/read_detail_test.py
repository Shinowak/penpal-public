"""Reading with more detail of the photo, measured against the teacher's corrected lines (how: tools/read_think_test.py).

    .venv/bin/python tools/read_detail_test.py "<path to assignment.json>" [max pages] [variants, e.g. 2048,3072,halves,thirds] [file for the texts]

2048 = as PenPal reads today (longest side of the picture in pixels); halves / thirds = the page is cut between two lines of
writing and every part read on its own, so the AI sees the same writing larger. Prints only numbers, no pupil text or names.
The teacher's text was made from an AI reading at 2048 and is not free of mistakes: with the last argument the texts are kept
(outside the repository) to look at the photo where they differ."""
import base64
import difflib
import io
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from penpal import config, photos, transcribe, vault  # noqa: E402


def picture(img, side: int):
    img = img.copy()
    img.thumbnail((side, side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode(), img.size


def cuts(lines: list[dict], parts: int) -> list[float]:
    """Where to cut: between two lines, as near as possible to equal parts."""
    boxes = sorted((l["box"] for l in lines if l.get("box")), key=lambda b: b[1])
    gaps = [(a[3] + b[1]) / 2 for a, b in zip(boxes, boxes[1:]) if b[1] >= a[1] + 0.005]
    return sorted({min(gaps, key=lambda g: abs(g - k / parts)) for k in range(1, parts)}) if gaps else []


def read(model: str, path: Path, page: dict, how: str) -> str | None:
    img = vault.open_image(path)
    if how.isdigit():
        r = transcribe.read_page_lines(model, *picture(img, int(how)), keep=True)
        return r["text"] if r else None
    at = [0.0, *cuts(page["lines"], {"halves": 2, "thirds": 3}[how]), 1.0]
    out = []
    for top, bottom in zip(at, at[1:]):
        r = transcribe.read_page_lines(model, *picture(img.crop((0, int(top * img.height), img.width, int(bottom * img.height))), 2048), keep=True)
        if r is None:
            return None
        out.append(r["text"])
    return "\n".join(out)


def main():
    a = json.loads(Path(sys.argv[1]).read_text())
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 24
    variants = (sys.argv[3] if len(sys.argv) > 3 else "2048,3072,halves,thirds").split(",")
    model = config.effective_models()["read"][0]
    pages = [p for p in a.get("pages") or [] if p.get("lines") and any(l.get("text") != l.get("ai") for l in p["lines"])][:limit]
    print(f"{len(pages)} pages with the teacher's corrections, model {model}", flush=True)
    res, texts = {v: [] for v in variants}, []
    for i, p in enumerate(pages, 1):
        _, best, _ = photos.resolve({"kind": "page", "aid": a["id"], "pid": p["id"]})
        want = "\n".join(l["text"] for l in p["lines"] if (l.get("text") or "").strip())
        fixed = [l["text"] for l in p["lines"] if l.get("text") != l.get("ai") and (l.get("text") or "").strip()]
        for v in variants:
            t0 = time.time()
            got = read(model, best, p, v)
            row = {"sim": difflib.SequenceMatcher(None, want, got or "", autojunk=False).ratio(), "hit": sum(f in (got or "") for f in fixed),
                   "fixed": len(fixed), "secs": time.time() - t0, "failed": got is None}
            res[v].append(row)
            texts.append({"page": p["id"], "how": v, "got": got, "want": want})
            if len(sys.argv) > 4:
                Path(sys.argv[4]).write_text(json.dumps(texts, ensure_ascii=False))
            print(f"page {i}/{len(pages)} {v}: similarity {row['sim']:.3f}, lines hit {row['hit']}/{len(fixed)}, {row['secs']:.0f} s"
                  f"{' (failed)' if row['failed'] else ''}", flush=True)
    print("\nRESULT")
    for v, rows in res.items():
        print(f"{v}: similarity {statistics.mean(r['sim'] for r in rows):.3f} (mean), lines hit {sum(r['hit'] for r in rows)}/"
              f"{sum(r['fixed'] for r in rows)}, {statistics.median(r['secs'] for r in rows):.0f} s/page (median), failed {sum(r['failed'] for r in rows)}×")


if __name__ == "__main__":
    main()
