#!/usr/bin/env bash
# Layout audit of the whole interface in German and English, at 1280 and 900 px (smallest window).
#   tools/ui/audit.sh <folder with a test library (a copy of Documents/PenPal – stays local)>
# Needs chromium. Prints every finding; nothing found = the layout holds.
set -euo pipefail
cd "$(dirname "$0")"; here=$PWD; lib=$(realpath "$1"); py="$(cd ../.. && pwd)/.venv/bin/python"
rm -f report.jsonl
for lang in de en; do
  PP_SETTINGS="{\"library\": \"$lib\", \"language\": \"$lang\", \"theme\": \"light\"}" $py bridge.py > bridge.log 2>&1 & bp=$!
  sleep 2.5
  for size in 1280,900 900,660; do
    chromium --headless=new --no-sandbox --disable-gpu --user-data-dir="$here/.chromium" --hide-scrollbars --window-size=$size \
      --virtual-time-budget=150000 --dump-dom "http://127.0.0.1:8765/?run=import(%22/__x/layout-audit.js%22)" >/dev/null 2>&1
  done
  kill $bp
done
$py - <<'PY'
import json
rows = [json.loads(l) for l in open("report.jsonl")]
# by design: line inputs scroll, long expectation labels, pupil names in lists and the class line above an assignment title
# end in "…" (full text as tooltip)
skip = lambda i: ("ln-edit" in i.get("el", "") and i["k"] in ("clipped", "input-cut")) or any(x in i.get("el", "") for x in ("hbars", "small.ell", "ptag", "atitle > div.crumb"))
found = [(r["lang"], r["w"], r["state"], i["k"], i.get("el", "")[-50:], i.get("txt", "")[:40]) for r in rows for i in r.get("issues", []) if not skip(i)]
errors = [r for r in rows if r.get("error")]
print(f"{len([r for r in rows if r['state'] == 'DONE'])} runs, {len(rows)} views checked, {len(found)} findings, {len(errors)} errors")
for f in found: print("  ", *f)
for e in errors: print("  ERROR", e["lang"], e["w"], e["state"], e["error"][:120])
PY
