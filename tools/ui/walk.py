"""The walk through the app before a pull request (#29): class → test → photos → texts → assess → hand out, in the real
window code and the real program, invisible, with invented pupils and a stand-in for the AI (fake_ai.py).
    .venv/bin/python tools/ui/walk.py
Needs chromium; a few seconds. Ends with 0 when every step worked and the files handed out hold what was confirmed."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import docx
import fake_ai
import openpyxl
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
LIMIT = 300  # seconds for everything


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rows(report: Path) -> list[dict]:
    return [json.loads(x) for x in report.read_text().splitlines()] if report.exists() else []


def walk(tmp: Path) -> str | None:
    """None when everything worked, else what went wrong."""
    photos, lib, report = [], tmp / "lib", tmp / "report.jsonl"
    lib.mkdir()
    for i, grey in enumerate(fake_ai.PAPER.values()):
        img = Image.new("L", (900, 1200), grey)
        ImageDraw.Draw(img).text((100, 100), f"Seite {i + 1}", fill=0)
        photos.append(str(tmp / f"IMG_{i + 1}.jpg"))
        img.save(photos[-1])
    port = free_port()
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")} | {
        "PORT": str(port), "PP_FAKE_AI": json.dumps(photos), "PP_REPORT": str(report), "TMPDIR": str(tmp),
        "PP_SETTINGS": json.dumps({"library": str(lib), "output_dir": str(tmp / "out")})}
    with open(tmp / "bridge.log", "w") as log:
        bridge = subprocess.Popen([sys.executable, str(HERE / "bridge.py")], stdout=log, stderr=log, env=env)
    chrome = None
    try:
        for _ in range(200):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).close()
                break
            except OSError:
                if bridge.poll() is not None:
                    return "the bridge did not start"
                time.sleep(0.1)
        told = {"guidance": fake_ai.GUIDANCE, "thinking": fake_ai.THINKING}
        query = urllib.parse.urlencode({"run": 'import("/__x/walk.js")', "walk": json.dumps(told)}, quote_via=urllib.parse.quote)
        chrome = subprocess.Popen(["chromium", "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={tmp / 'chromium'}",
                                   "--remote-debugging-port=0", "--window-size=1280,900", f"http://127.0.0.1:{port}/?{query}"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        end, shown = time.time() + LIMIT, 0
        while time.time() < end:
            got = rows(report)
            for r in got[shown:]:
                print("  ", r["state"], *(f"{k}: {v}" for k, v in r.items() if k != "state" and v), flush=True)
            shown = len(got)
            last = next((r for r in got if r["state"] in ("DONE", "FAILED")), None)
            if last:
                wrong = [last.get("error"), *(last.get("errors") or [])]
                return "; ".join(filter(None, wrong)) or handed_out(tmp)
            if bridge.poll() is not None or chrome.poll() is not None:
                return "bridge or browser ended early"
            time.sleep(0.2)
        return f"not finished within {LIMIT} s"
    finally:
        for p in (chrome, bridge):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()


def _words(f: Path) -> str:
    d = docx.Document(str(f))
    return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


def handed_out(tmp: Path) -> str | None:
    """Every pupil's files hold their own text, points and feedback – and nothing of the other's."""
    files = {f.name: f for f in (tmp / "out").rglob("*") if f.is_file()}
    table = next((f for name, f in files.items() if name.endswith(".xlsx")), None)
    if not table:
        return "no spreadsheet"
    rows = {r[0]: r for r in openpyxl.load_workbook(table).worksheets[0].iter_rows(min_row=3, values_only=True)}
    for name, text in fake_ai.PUPILS.items():
        points, others = 5 * fake_ai.MET[name], [x for who, x in fake_ai.PUPILS.items() if who != name]
        for kind, wanted in (("Feedback", [f"{points} / 10", f"Kommentar: {text}", f"Rückmeldung: {text}"]), ("Text", [text])):
            f = files.get(f"{name} – {kind}.docx")
            if not f:
                return f"no {kind} for {name}: {sorted(files)}"
            body = _words(f)
            if missing := [x for x in wanted if x not in body]:
                return f"{f.name} lacks {missing}"
            if any(x in body for x in others) or "noch nicht bestätigt" in body:
                return f"{f.name} holds another pupil's text or is marked as not confirmed"
        if name not in rows or points not in rows[name] or rows[name][-1] != "ja":
            return f"spreadsheet, {name}: {rows.get(name)}"
    return None


if __name__ == "__main__":
    folder = Path(tempfile.mkdtemp(prefix="ppwalk-"))
    trouble = walk(folder)
    if trouble:
        print(f"FAILED – {trouble}\nFiles kept: {folder}")
        sys.exit(1)
    shutil.rmtree(folder, ignore_errors=True)
    print("The walk through the app worked: class, test, photos, texts, assessing, handing out.")
