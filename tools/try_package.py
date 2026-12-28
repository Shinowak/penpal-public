"""Try a finished package the way a colleague has it after installing (build.yml, before anything is published):
PenPal passes its self-test, finds the Handschrift-Turbo and the party model, and both read a page (#306, #311).

    python tools/try_package.py <installed PenPal program>"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

LINE = "Klimadiagramm Palermo"


def answers(turbo: str, *asked: dict) -> list[dict]:
    """What the Turbo answers – libraries print warnings in between."""
    done = subprocess.run([turbo, *map(json.dumps, asked)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=900)
    got = [json.loads(x) for x in done.stdout.splitlines() if x.startswith("{")]
    if len(got) != len(asked):
        raise SystemExit(f"The Handschrift-Turbo did not answer (exit {done.returncode}): {done.stderr[-2000:]}")
    return got


def try_package(program: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "selftest.json"
        subprocess.run([program, f"--self-test={report}"], timeout=300)
        said = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
        print(json.dumps(said, indent=1))
        if not said.get("ok"):
            raise SystemExit("PenPal's self-test failed.")
        info = said["info"]
        if not info["turbo"]:
            raise SystemExit("PenPal does not find the Handschrift-Turbo in this package.")
        if not info["party"]:
            raise SystemExit("PenPal does not find the party model in this package.")
        for of, said in (("penpal", "PenPal's parts"), ("turbo", "the Handschrift-Turbo")):  # LICENCES.txt (#314)
            if of not in info["licences"]:
                raise SystemExit(f"The licence texts of {said} are not in this package.")
        page = Path(tmp) / "page.png"
        im = Image.new("RGB", (1240, 1754), "white")
        ImageDraw.Draw(im).text((100, 150), LINE, fill="black", font_size=52)
        im.save(page)
        read = {"cmd": "read", "image": str(page)}
        for name, got in zip(("Handschrift-Turbo", "party"), answers(info["turbo"], read, read | {"model": "party"})):
            text = " ".join(x["text"] for x in got.get("lines") or [])
            print(f"{name} read: {text}")
            if "Palermo" not in text:
                raise SystemExit(f"{name} did not read the page: {got}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    try_package(sys.argv[1])
