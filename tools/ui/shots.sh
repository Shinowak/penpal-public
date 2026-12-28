#!/usr/bin/env bash
# Screenshots of the interface for the README (docs/img/<lang>-<view>.png, the texts also in dark), from the invented demo library.
#   tools/ui/shots.sh <handwriting font .ttf, e.g. Caveat from Google Fonts>
# Needs chromium. Builds the demo library in a temporary folder (tools/ui/demo_library.py) – no real pupil data, no AI (fake_ai.py).
# The pictures in docs/img are only replaced once all of them are there.
set -euo pipefail
font=$(realpath "$1"); cd "$(dirname "$0")"; root=$(cd ../.. && pwd); py="$root/.venv/bin/python"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
export TMPDIR=$tmp  # the servers' own folders go with it
ids=$($py demo_library.py "$tmp/lib" "$font" | tail -1)
aid=$($py -c 'import json,sys; print(json.loads(sys.argv[1])["assignment"])' "$ids")
mkdir "$tmp/img"
shoot() (  # <lang> <theme> <view>…: an own server and library each, so that they run side by side
  lang=$1 theme=$2 own="$tmp/$1-$2-$3"; shift 2
  mkdir "$own"; cp -r "$tmp/lib" "$own/lib"
  port=$($py -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
  PORT=$port PP_FAKE_AI='[]' PP_REPORT="$own/report" PP_SETTINGS="{\"library\": \"$own/lib\", \"language\": \"$lang\", \"theme\": \"$theme\"}" \
    $py bridge.py > "$own/bridge.log" 2>&1 & server=$!
  trap 'kill $server 2>/dev/null || true' EXIT  # a subshell: its server ends with it, also after an error
  for _ in $(seq 60); do curl -so /dev/null "http://127.0.0.1:$port/" && break; sleep 0.25; done
  kill -0 $server 2>/dev/null && curl -sfo /dev/null "http://127.0.0.1:$port/" || { echo "no server for $lang $theme:" >&2; cat "$own/bridge.log" >&2; exit 1; }
  for tab in "$@"; do
    js="setTimeout(()=>{S.tab['$aid']='$tab';go({type:'assignment',id:'$aid'})},10)"
    url="http://127.0.0.1:$port/?run=$($py -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$js")"
    name="$lang-$tab"; if [ "$theme" = dark ]; then name+=-dark; fi
    height=1000; if [ "$tab" = assess ]; then height=1500; fi  # the feedback sheet is below the assessment
    chromium --headless=new --no-sandbox --disable-gpu --user-data-dir="$own/chr" --hide-scrollbars \
      --window-size=1440,$height --virtual-time-budget=15000 --screenshot="$tmp/img/$name.png" "$url" 2>/dev/null || true
    [ -s "$tmp/img/$name.png" ] || { echo "no picture: $name" >&2; exit 1; }
  done
)
pids=()
for lang in en de; do
  shoot $lang light setup subs texts & pids+=($!)
  shoot $lang light assess export & pids+=($!)
  shoot $lang dark texts & pids+=($!)
done
failed=0; for p in "${pids[@]}"; do wait "$p" || failed=1; done
[ $failed = 0 ] || { echo "nothing replaced in docs/img" >&2; exit 1; }
mkdir -p "$root/docs/img"; cp "$tmp"/img/*.png "$root/docs/img/"
ls -1 "$root/docs/img"
