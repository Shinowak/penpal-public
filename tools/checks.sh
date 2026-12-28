#!/usr/bin/env bash
# Every check of a commit – ruff, translations, JS, all of pytest – in independent parts at the same time: about 20 s
# instead of 70. By hand: tools/checks.sh
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 2
py=.venv/bin/python parts=4 out=$(mktemp -d) pids=() names=()
trap 'rm -r "$out"' EXIT
start() { local name=$1; shift; nice -n 10 "$@" >"$out/$name" 2>&1 & pids+=($!); names+=("$name"); }  # nice: the teacher works on the same computer
files=($(ls -S tests/test_*.py))  # largest first, dealt out in turn: the parts take about the same time
for ((i = 0; i < parts; i++)); do
  part=(); for ((j = i; j < ${#files[@]}; j += parts)); do part+=("${files[j]}"); done
  start "pytest-$((i + 1))" "$py" -m pytest -q -p no:cacheprovider "${part[@]}"
done
start ruff "$py" -m ruff check .
start Übersetzungen node tools/check_i18n.mjs
start JS-Syntax node --check web/app.js
start JS-Tests sh -c 'node --test tests/js/*.test.mjs'
bad=0
for k in "${!pids[@]}"; do
  wait "${pids[k]}" || { bad=1; echo "${names[k]} ist ROT:"; tail -25 "$out/${names[k]}"; }
done
[ $bad = 0 ] && grep -hE '[0-9]+ passed' "$out"/pytest-*
exit $bad
