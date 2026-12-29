#!/usr/bin/env bash
# Screenshots of the interface for the README (docs/img/<lang>-<picture>.webp, the first one also in dark), from the invented
# demo class in the language of the page.
#   tools/ui/shots.sh <handwriting font .ttf, e.g. Caveat from Google Fonts> [picture …]
# Needs chromium (runs without a window). Builds the demo library in a temporary folder (tools/ui/demo_library.py) – no real
# pupil data, no AI (fake_ai.py). The pictures in docs/img are only replaced once all of them are there.
set -euo pipefail
font=$(realpath "$1"); shift; only=" $* "
cd "$(dirname "$0")"; root=$(cd ../.. && pwd); py="$root/.venv/bin/python"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
export TMPDIR=$tmp  # the servers' own folders go with it
mkdir "$tmp/img"
for lang in en de; do $py demo_library.py "$tmp/lib-$lang" "$font" $lang | tail -1 > "$tmp/ids-$lang" & done; wait
[ -s "$tmp/ids-en" ] && [ -s "$tmp/ids-de" ]

# picture · size · more settings (JSON) · what is opened, as JavaScript: open(tab, pupil) shows a step of the assignment,
# up(selector) scrolls there; the status bar at the bottom is folded
OPEN='const D=IDS,open=(tab,who)=>{S.tab[D.assignment]=tab;if(who)S.sel[D.assignment]=D.pupils[who];go({type:"assignment",id:D.assignment})},later=(f,ms=1500)=>setTimeout(f,ms),CHECKS="#assessPane .crit:has(.chk)",up=(sel,ms)=>later(()=>{const el=document.querySelector(sel);el.style.scrollMarginTop="90px";el.scrollIntoView({block:"start",behavior:"instant"})},ms);localStorage.setItem("pp_actFold","1");statusLayout();'
pictures() {
  cat <<'LIST'
texts|1280x860|{}|open("texts","Lena Moreau")
texts-dark|1280x860|{"theme":"dark"}|open("texts","Lena Moreau")
setup|1280x1000|{}|open("setup")
subs|1280x900|{}|open("subs")
checks|1280x900|{}|S.assessView="edit";open("assess","Tomás Ferreira");up(CHECKS)
sheet|1280x1000|{}|S.assessView="sheet";open("assess","Lena Moreau");up("#devCard")
assistant|1280x860|{}|S.assessView="edit";open("assess","Tomás Ferreira");later(()=>openChat(false));up(CHECKS,2500)
consistency|1280x860|{}|api().update_assignment(D.assignment,{consistency:D.consistency}).then(()=>{S.assessView="sheet";open("assess","Tomás Ferreira");up(".conscase")})
export|1280x900|{}|open("export")
tutorial|1280x860|{"tutorial_mode":true}|open("texts","Anna Kowalski")
private|1280x860|{}|api().set_pin("1234").then(()=>refreshPrivacy(false)).then(()=>open("texts","Lena Moreau"))
settings|1280x1100|{}|open("texts","Lena Moreau");later(showSettings)
engines|1280x1000|{}|startWizard("model","redo")
models|1280x860|{}|open("texts","Lena Moreau");later(modelDialog)
LIST
}
shoot() (  # one picture: its own server and library, so that they run side by side
  lang=$1 name=$2 size=$3 more=$4 js=$5 port=$6 own="$tmp/$1-$2"
  mkdir "$own"; cp -r "$tmp/lib-$lang" "$own/lib"
  settings=$($py -c 'import json,sys; print(json.dumps({"library": sys.argv[1], "language": sys.argv[2], "theme": "light"} | json.loads(sys.argv[3])))' "$own/lib" "$lang" "$more")
  PORT=$port PP_FAKE_AI='[]' PP_AI_ON=1 PP_REPORT="$own/report" PP_SETTINGS="$settings" $py bridge.py > "$own/bridge.log" 2>&1 & server=$!
  trap 'kill $server 2>/dev/null || true' EXIT  # a subshell: its server ends with it, also after an error
  for _ in $(seq 60); do curl -so /dev/null "http://127.0.0.1:$port/" && break; sleep 0.25; done
  kill -0 $server 2>/dev/null && curl -sfo /dev/null "http://127.0.0.1:$port/" || { echo "no server for $lang $name:" >&2; cat "$own/bridge.log" >&2; exit 1; }
  url="http://127.0.0.1:$port/?run=$($py -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1].replace("IDS", open(sys.argv[2]).read().strip(), 1) + sys.argv[3]))' "$OPEN" "$tmp/ids-$lang" "$js")"
  env -u DISPLAY -u WAYLAND_DISPLAY timeout 60 chromium --headless=new --ozone-platform=headless --no-sandbox --disable-gpu --user-data-dir="$own/chr" --hide-scrollbars \
    --window-size="${size/x/,}" --force-device-scale-factor=1.5 --virtual-time-budget=15000 --screenshot="$own/shot.png" "$url" 2>/dev/null || true
  [ -s "$own/shot.png" ] || { echo "no picture: $lang $name" >&2; exit 1; }
  # WebP without loss: the page loads quickly and the colours stay as they are
  $py -c 'import sys; from PIL import Image; Image.open(sys.argv[1]).convert("RGB").save(sys.argv[2], lossless=True, quality=80, method=4)' "$own/shot.png" "$tmp/img/$lang-$name.webp"
)
# all ports at once, so that no two servers get the same one
read -ra ports < <($py -c 'import socket; s=[socket.create_server(("127.0.0.1", 0)) for _ in range(40)]; print(*[x.getsockname()[1] for x in s])')
failed=0 n=0
while IFS='|' read -r name size more js; do
  [ "$only" = "  " ] || [[ "$only" == *" $name "* ]] || continue
  for lang in en de; do
    while [ "$(jobs -rp | wc -l)" -ge 6 ]; do wait -n || failed=1; done  # six at a time: the computer stays usable
    port=${ports[n]}; n=$((n + 1))  # not inside the call: that runs in its own shell and would never count on
    shoot $lang "$name" "$size" "$more" "$js" "$port" &
  done
done < <(pictures)
while [ "$(jobs -p | wc -l)" -gt 0 ]; do wait -n || failed=1; jobs > /dev/null; done
[ $failed = 0 ] || { echo "nothing replaced in docs/img" >&2; exit 1; }
mkdir -p "$root/docs/img"; cp "$tmp"/img/*.webp "$root/docs/img/"
ls -l "$root/docs/img"
