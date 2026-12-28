#!/usr/bin/env bash
# Install PenPal for the current user (no root) + menu entry.
#   ./install.sh                → asks where (default ~/.local/share/penpal-app)
#   ./install.sh /path/folder   → installs there without asking
# Where your data, the AI models and the AI engine go is chosen in PenPal's own setup on first start.
#
# On Linux PenPal runs on the system's own Python with the system's GTK + WebKit: WebKit cannot be bundled
# reliably (it starts helper programs from system folders and must match the system's GLib – a bundled copy
# left the window blank on newer distributions). So this script checks those, sets up a private Python
# environment in the install folder and downloads PenPal's libraries into it (internet needed once).
# PENPAL_PYTHON=/path/to/python3 picks another Python (3.11 or newer).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
py="${PENPAL_PYTHON:-python3}"

# ---- prerequisites: Python ≥ 3.11 with venv, PyGObject, GTK 3, WebKit2GTK 4.1 (all from the distribution)
hint() {
  local id=""; [ -r /etc/os-release ] && id="$(. /etc/os-release; echo "${ID:-} ${ID_LIKE:-}")"
  case " $id " in
    *" arch "*)           echo "sudo pacman -S --needed python python-gobject gtk3 webkit2gtk-4.1" ;;
    *" fedora "*|*" rhel "*) echo "sudo dnf install python3 python3-gobject gtk3 webkit2gtk4.1" ;;
    *" suse "*|*" opensuse "*) echo "sudo zypper install python3 python3-gobject python3-gobject-Gdk typelib-1_0-Gtk-3_0 typelib-1_0-WebKit2-4_1" ;;
    *" debian "*|*" ubuntu "*) echo "sudo apt install python3 python3-venv python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1" ;;
    *)                    echo "Python 3.11+ mit venv, PyGObject, GTK 3 und WebKit2GTK 4.1 über die Paketverwaltung" ;;
  esac
}
if ! command -v "$py" >/dev/null 2>&1 || ! "$py" - >/dev/null 2>&1 <<'PY'
import sys
assert sys.version_info >= (3, 11)
import ensurepip, venv  # noqa: F401  (Debian/Ubuntu: python3-venv)
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2  # noqa: F401
PY
then
  echo "PenPal braucht ein paar Teile deines Linux, die noch fehlen (Python, GTK, WebKit)." >&2
  echo "Bitte im Terminal installieren und dieses Skript dann nochmal starten:" >&2
  echo "  $(hint)" >&2
  exit 1
fi
default="$HOME/.local/share/penpal-app"
if [ $# -ge 1 ]; then
  dest="$1"
elif [ -t 0 ]; then
  read -r -p "Wohin soll PenPal installiert werden? [$default] " dest
  dest="${dest:-$default}"
else
  dest="$default"
fi
dest="${dest/#\~/$HOME}"
mkdir -p "$dest" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/256x256/apps"
dest="$(cd "$dest" && pwd)"
# What is in the folder is replaced, so only accept an empty folder or an earlier PenPal install:
# our marker file, or (installs before the marker existed) the PenPal program file next to _internal.
# A directory that merely happens to be called "PenPal" (e.g. the library in ~/Documents) does not count.
marker=".penpal-install"
# (installs before the switch to the system's Python had _internal; they are replaced the same way. PenPal beside penpal/
# without the marker: an update of an earlier installer that broke off)
is_install() { [ -f "$dest/$marker" ] || { [ -f "$dest/PenPal" ] && { [ -d "$dest/_internal" ] || [ -d "$dest/penpal" ]; }; }; }
if [ "$dest" = "/" ] || [ "$dest" = "$HOME" ] || [ "$dest" = "$here" ] || [ "$dest" -ef "$here/PenPal" ] || [[ "$dest/" == "$here/PenPal/"* ]]; then  # (nor the unpacked archive itself)
  echo "In $dest kann PenPal nicht installiert werden – bitte einen eigenen Ordner wählen." >&2; exit 1
fi
if [ -n "$(ls -A "$dest" 2>/dev/null)" ] && ! is_install; then
  echo "Der Ordner $dest ist nicht leer und enthält kein PenPal – bitte einen anderen wählen." >&2; exit 1
fi
# optional parts – asked with a short explanation (without a terminal: the Turbo yes, party no)
ask() {  # ask "question" default(j/n) → 0 = yes
  local a; if [ -t 0 ]; then read -r -p "$1 " a; else a=""; fi
  a="${a:-$2}"; [[ "$a" =~ ^[jJyY] ]]
}
turbo=0; party=0
if [ -d "$here/PenPal/turbo" ]; then
  echo
  echo "Handschrift-Turbo (ca. 1,2 GB): liest Handschrift auf dem Prozessor in wenigen Sekunden pro Seite –"
  echo "für Rechner ohne starke Grafikkarte. Anfangs ungenau, lernt aus jeder bestätigten Arbeit dazu."
  ask "Mitinstallieren? [J/n]" j && turbo=1
fi
# Grafikkarten-Lernpaket: the Turbo built for this computer's graphics card (NVIDIA: CUDA, AMD: ROCm) – only offered
# when the card is there and the matching folder lies next to this script
gpu=""
if [ "$turbo" = 1 ]; then
  card=""
  command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1 && card=nvidia
  [ -z "$card" ] && [ -e /dev/kfd ] && card=amd
  if [ -n "$card" ] && [ -d "$here/Grafikkarten-Lernpaket-$card/turbo" ]; then
    echo
    echo "Grafikkarten-Lernpaket ($card, mehrere GB – AMD etwa 13 GB): der Turbo für deine Grafikkarte. Damit liest party als"
    echo "zweiter Leser mit („Vielleicht übersehen?“) und lernt aus deinen bestätigten Seiten (etwa 15 Minuten,"
    echo "nur wenn die KI gerade nicht gebraucht wird). Braucht das party-Modell."
    ask "Mitinstallieren? [J/n]" j && gpu="$here/Grafikkarten-Lernpaket-$card/turbo"
  fi
fi
if [ "$turbo" = 1 ] && [ -d "$here/party-model" ]; then
  echo
  if [ -n "$gpu" ]; then
    echo "party-Modell (ca. 1 GB): kennt moderne Handschrift von Anfang an – für das Grafikkarten-Lernpaket nötig."
    ask "Mitinstallieren? [J/n]" j && party=1
  else
    echo "party-Modell (ca. 1 GB): eine zweite Lesart für den Turbo – kennt moderne Handschrift von Anfang an"
    echo "besser, braucht aber eine bis mehrere Minuten pro Seite und lernt ohne Grafikkarten-Lernpaket nicht dazu."
    echo "Später in PenPal wählbar."
    ask "Mitinstallieren? [j/N]" n && party=1
  fi
fi
# ---- the new version is built and tested beside the old one and takes its place at the end: until then the old one stays
# as it is (no internet, disk full, cancelled). Both folders lie inside $dest, so the exchange only renames.
new="$dest/.penpal-new"; old="$dest/.penpal-old"
version_files() { find "$dest" -mindepth 1 -maxdepth 1 ! -name "$marker" ! -name .penpal-new ! -name .penpal-old "$@"; }
put_back() {  # an exchange that was cut off: what was set aside comes back
  [ -d "$old" ] || return 0
  local f
  if [ -e "$old/.all" ]; then version_files -exec rm -rf {} +; rm "$old/.all"; fi  # all of it: what is here now is new
  while IFS= read -r -d '' f; do rm -rf "${dest:?}/$(basename "$f")"; mv "$f" "$dest/"; done < <(find "$old" -mindepth 1 -maxdepth 1 -print0)
  rmdir "$old"
}
broke_off() {
  put_back; rm -rf "$new"
  if [ -f "$dest/PenPal" ]; then echo "Die Installation wurde nicht abgeschlossen. Das bisherige PenPal in $dest ist unverändert." >&2
  else rm -f "$dest/$marker"; echo "Die Installation wurde nicht abgeschlossen. Du kannst sie jederzeit neu starten." >&2; fi
}
trap broke_off EXIT
put_back
touch "$dest/$marker"
rm -rf "$new"; mkdir "$new"
if [ "$turbo" = 1 ] && [ -z "$gpu" ]; then cp -r "$here/PenPal/." "$new/"
else (cd "$here/PenPal" && find . -mindepth 1 -maxdepth 1 ! -name turbo -exec cp -r -t "$new" {} +); fi
if [ -n "$gpu" ]; then cp -r "$gpu" "$new/turbo"; fi
if [ "$party" = 1 ]; then mkdir -p "$new/turbo/models" && cp -r "$here/party-model" "$new/turbo/models/party"; fi
# ---- Python environment: the system's PyGObject (matches its GTK/WebKit) + PenPal's libraries from PyPI
echo
echo "Richte PenPals Python-Umgebung ein und lade die Bibliotheken (einmalig, ca. 90 MB) …"
"$py" -m venv --system-site-packages "$new/.venv"  # it may be renamed: PenPal only calls .venv/bin/python
"$new/.venv/bin/python" -m pip install --disable-pip-version-check -q -r "$new/requirements.txt"
chmod +x "$new/PenPal"
# the same self-test the builds run – including the window toolkit
if ! report="$("$new/PenPal" --self-test 2>&1)"; then
  echo "$report" >&2
  echo "Der Selbsttest der neuen Version ist fehlgeschlagen (siehe oben)." >&2
  echo "Fehlt etwas von deinem Linux? $(hint)" >&2
  exit 1
fi
mkdir "$old"
version_files -exec mv -t "$old" {} +
touch "$old/.all"
find "$new" -mindepth 1 -maxdepth 1 -exec mv -t "$dest" {} +
mv "$old" "$new/"  # from here on the new version counts
trap - EXIT
rm -rf "$new"
cp "$here/penpal.png" "$HOME/.local/share/icons/hicolor/256x256/apps/penpal.png"
cat > "$HOME/.local/share/applications/penpal.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=PenPal
Comment=Handschrift → Text → Bewertung
Exec="$dest/PenPal"
Icon=penpal
Categories=Education;Office;
StartupWMClass=penpal
DESK
echo "PenPal installiert in $dest – im Startmenü unter „PenPal“."
