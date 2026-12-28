#!/usr/bin/env bash
# Handschrift-Turbo on this Linux computer – the same steps as .github/workflows/build-turbo.yml, for when the GitHub
# build minutes are used up or a graphics-card build must be tested right away.
#   tools/build_turbo_local.sh <cpu|cu128|rocm7.0> [build folder]
# Result: <build folder>/dist/turbo (and PenPal-Handschrift-Turbo-<kind>.zip next to it).
set -euo pipefail
torch="${1:?cpu, cu128 or rocm7.0}"
kind=$(case "$torch" in cpu) echo linux;; cu*) echo linux-nvidia;; rocm*) echo linux-amd;; *) echo "unknown: $torch" >&2; exit 1;; esac)
repo="$(cd "$(dirname "$0")/.." && pwd)"
b="${2:-$repo/build/turbo-$kind}"
mkdir -p "$b" && b="$(cd "$b" && pwd)" && cd "$b"   # absolute: PATH and VIRTUAL_ENV below need it

# Python 3.12 (Kraken needs 3.10–3.13) through uv, without administrator rights
if [ ! -x venv/bin/python ]; then
  [ -x boot/bin/uv ] || { python3 -m venv boot && boot/bin/pip -q install "uv==0.13.8"; }  # pinned: later uv dropped --no-build-package
  boot/bin/uv python install 3.12
  boot/bin/uv venv -q -p 3.12 venv
fi
# scipy and numpy only as ready-made packages (no compiler needed); skipped when everything is there already
if ! venv/bin/python -c "import kraken, party, torch, PyInstaller" 2>/dev/null; then
  VIRTUAL_ENV="$b/venv" boot/bin/uv pip install "kraken==7.0.3" "torch==2.10.*" torchvision pyinstaller \
    "party @ git+https://github.com/mittagessen/party@c2589b1" --only-binary scipy --only-binary numpy \
    --index-strategy unsafe-best-match --extra-index-url "https://download.pytorch.org/whl/$torch"
fi
export PATH="$b/venv/bin:$PATH"
# without the JPEG XL reader (GPL-3.0): party works without it, PenPal never sends JPEG XL (#314)
VIRTUAL_ENV="$b/venv" boot/bin/uv pip uninstall -q pillow-jxl-plugin 2>/dev/null || true

# base model (McCATMuS, CC-BY-4.0)
mkdir -p "$repo/packaging/turbo/models"
if [ ! -f "$repo/packaging/turbo/models/McCATMuS_nfd_nofix_V1.mlmodel" ]; then
  kraken get 10.5281/zenodo.13788177
  find ~ -name "McCATMuS_nfd_nofix_V1.mlmodel" -not -path "$repo/*" -exec cp {} "$repo/packaging/turbo/models/" \; -quit
fi

# package (one folder)
rm -rf dist build
python -m PyInstaller "$repo/packaging/turbo/penpal_turbo.py" --name penpal-turbo --onedir --console --noconfirm \
  --distpath dist --workpath build --specpath build \
  --add-data "$repo/packaging/turbo/models:models" \
  --collect-all kraken --collect-all htrmopo --collect-data lightning --collect-data lightning_fabric \
  --copy-metadata kraken --copy-metadata torch --copy-metadata lightning --copy-metadata torchmetrics \
  --copy-metadata lightning_utilities --copy-metadata htrmopo \
  --copy-metadata rich --copy-metadata torchvision --copy-metadata numpy \
  --collect-all party --copy-metadata party --collect-submodules timm --copy-metadata timm \
  --exclude-module readline   # GPL-3.0 on Linux; only for typing into a Python prompt (#314)
mv dist/penpal-turbo dist/turbo
python "$repo/tools/collect_licences.py" dist/turbo/LICENCES.txt --turbo --package dist/turbo   # licence texts of everything in it (#314)

# self-test: start, answer, read a page
python - <<'EOF'
from PIL import Image, ImageDraw
im = Image.new("RGB", (1240, 1754), "white")   # a page, as PenPal sends it (#252)
for i, text in enumerate(["Klimadiagramm Palermo", "Der Mittelmeerraum hat", "heisse Sommer"]):
    ImageDraw.Draw(im).text((100, 150 + 120 * i), text, fill="black", font_size=52)
im.save("probe.png")
EOF
timeout 600 ./dist/turbo/penpal-turbo '{"cmd":"ping"}' '{"cmd":"read","image":"probe.png"}' | tee selftest.json
if command -v zip >/dev/null; then (cd dist && zip -qry "../PenPal-Handschrift-Turbo-$kind.zip" turbo); fi
echo "fertig: $b/dist/turbo"
