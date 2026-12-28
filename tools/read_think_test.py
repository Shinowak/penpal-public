"""Reading with and without thinking (#164), measured against the teacher's corrected lines.

    .venv/bin/python tools/read_think_test.py "<path to assignment.json>" [max pages] [model] [first page]

Uses the pages of one assignment where the teacher changed at least one line: the teacher's version keeps the pupils'
own mistakes, so it is the right text. For each page the AI reads again (PenPal's line mode, mistakes kept) once
without and once with thinking at "medium". Prints only numbers – no pupil text or names:
  similarity  how close the whole page is to the teacher's text (difflib ratio, 1.0 = identical)
  lines hit   of the lines the teacher corrected, how many the new reading has exactly as the teacher wrote them
  s/page      seconds per page
Needs Ollama with the model; the library in PenPal's settings must contain the assignment (test data only)."""
import difflib
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from penpal import config, photos, transcribe  # noqa: E402


def teacher_text(page: dict) -> str:
    return "\n".join(l["text"] for l in page["lines"] if (l.get("text") or "").strip())


def main():
    path = Path(sys.argv[1])
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 24
    model = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != "-" else config.effective_models()["read"][0]
    a = json.loads(path.read_text())
    pages = [p for p in a.get("pages") or [] if p.get("lines") and any(l.get("text") != l.get("ai") for l in p["lines"])]
    first = int(sys.argv[4]) if len(sys.argv) > 4 else 1  # to go on after an interrupted run
    pages = pages[:limit][first - 1:]
    print(f"{len(pages)} pages with the teacher's corrections, model {model}", flush=True)
    res = {None: [], "medium": []}
    for i, p in enumerate(pages, 1):
        _, best, _ = photos.resolve({"kind": "page", "aid": a["id"], "pid": p["id"]})
        img, size = transcribe.for_model(best, with_size=True)
        want = teacher_text(p)
        fixed = [l["text"] for l in p["lines"] if l.get("text") != l.get("ai") and (l.get("text") or "").strip()]
        for think in (None, "medium"):
            t0 = time.time()
            r = transcribe.read_page_lines(model, img, size, keep=True, think=think)
            secs = time.time() - t0
            got = r["text"] if r else ""
            sim = difflib.SequenceMatcher(None, want, got).ratio()
            hit = sum(1 for f in fixed if f in got)
            res[think].append({"sim": sim, "hit": hit, "fixed": len(fixed), "secs": secs, "failed": r is None})
            print(f"page {i}/{len(pages)} think={think or 'off'}: similarity {sim:.3f}, lines hit {hit}/{len(fixed)}, "
                  f"{secs:.0f} s{' (line mode failed)' if r is None else ''}", flush=True)
    print("\nRESULT")
    for think, rows in res.items():
        if not rows:
            continue
        print(f"think={think or 'off'}: similarity {statistics.mean(r['sim'] for r in rows):.3f} (mean), "
              f"lines hit {sum(r['hit'] for r in rows)}/{sum(r['fixed'] for r in rows)}, "
              f"{statistics.median(r['secs'] for r in rows):.0f} s/page (median), "
              f"line mode failed {sum(r['failed'] for r in rows)}×")


if __name__ == "__main__":
    main()
