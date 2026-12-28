"""Checks of the window (#22): what the teacher types, draws and clicks – each scenario of window_checks.js in the real
window code and the real program, invisible, with its own copy of an invented library and no AI.
    .venv/bin/python tools/ui/window_checks.py [scenario …]
Needs chromium; without names all scenarios, a few at a time (about 40 s). Ends with 1 on a fault that is not KNOWN."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from walk import free_port, rows  # noqa: E402

AT_ONCE, LIMIT = 4, 60  # scenarios at the same time; seconds for one
KNOWN = {}  # open faults, {issue: "scenario …"}: shown, but no failure – take a name out once it works

# the invented library: two classes, two tests with a read photo and an assessment per pupil
SEED = r'''
import io, json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])
lib = Path(sys.argv[1])
from PIL import Image, ImageDraw
from penpal import library
from penpal.app import Api
api = Api()
c = api.create_class("History S5", "history", "S5", "es-s4-6", "Anna Berg\nBen Kaya\nCem Demir", color="#2F6FDE", system="es", level="s4-5", school_type="europaeisch", text_language="de")
c2 = api.create_class("Leer 8b", "history", "S5", "es-s4-6", "Dora Falk\nEmil Gross", system="es", level="s4-5", school_type="europaeisch", text_language="de")
ids = {s["name"]: s["id"] for s in library.get_class(c["id"])["students"]}
out = {"cls": c["id"], "cls2": c2["id"], "ids": ids, "a": []}
for k in (1, 2):
    a = api.create_assignment(c["id"], f"Arbeit {k}", "2026-11-24")
    a = library.get_assignment(a["id"])
    b = a["template"]["blocks"][0]
    b["parts"] = b["parts"][:2]
    b["parts"][0].update(id="A1", title="Ursachen", max=10, task="Nenne Gründe.", expectations="Dampfmaschine")
    b["parts"][1].update(id="A2", title="Quelle", max=10, task="Quelle.", expectations="Fabrik")
    a["template"]["teacher_focus"] = "Inhalt zählt."
    a["template"].setdefault("language", {})["categories"] = [{"id": "c1", "de": "Satzbau", "en": "Syntax"}, {"id": "c2", "de": "Wortwahl", "en": "Words"}]
    for name, sid in ids.items():
        img = Image.new("L", (600, 800), 250); ImageDraw.Draw(img).text((60, 60), name, fill=0)
        buf = io.BytesIO(); img.save(buf, "JPEG")
        p = library.add_page(a, Path(f"{name.split()[0]}-{k}.jpg"), buf.getvalue())
        lines = [{"text": f"Zeile eins {name.split()[0]}", "ai": f"Zeile eins {name.split()[0]}", "box": [.1, .1, .8, .15]}, {"text": "Zeile zwei", "ai": "Zeile zwei", "box": [.1, .2, .8, .25]}]
        p.update(student_id=sid, status="read", lines=lines, text="\n".join(l["text"] for l in lines))
        s = library.submission(a, sid)
        s.update(pages=[p["id"]], transcript=p["text"], transcript_status="auto")
        s["assessment"] = {"parts": {t: {"points": 5, "ai_points": 5, "comment": "", "positives": [], "negatives": []} for t in ("A1", "A2")},
                           "feedback": {"overall": "Gut.", "strengths": [], "development": [], "language": {"c1": "alt eins", "c2": "alt zwei"}}, "text_hash": library.text_hash(p["text"])}
        s["teacher_first"] = {"grade": None, "note": f"Erste Notiz Arbeit {k}", "at": 1}
    library.save_assignment(a)
    out["a"].append(a["id"])
print(json.dumps(out))
'''


def env_for(tmp: Path, **extra) -> dict:
    return {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")} | {"TMPDIR": str(tmp)} | extra


def seed(tmp: Path) -> tuple[Path, dict]:
    lib, cfg = tmp / "seed", tmp / "cfg"
    lib.mkdir()
    (cfg / "penpal").mkdir(parents=True)
    (cfg / "penpal/settings.json").write_text(json.dumps({"library": str(lib), "language": "de", "setup_done": True}))
    r = subprocess.run([sys.executable, "-c", SEED, str(lib), str(HERE.parents[1])],
                       env=env_for(tmp, XDG_CONFIG_HOME=str(cfg)), capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr)
    return lib, json.loads(r.stdout.strip().splitlines()[-1])


def run(tmp: Path, base: Path, info: dict, name: str) -> dict:
    """One scenario → {"name", "result": ok | FAULT | BROKEN, "expected", "got", …}"""
    d = tmp / name
    d.mkdir()
    shutil.copytree(base, d / "lib")
    port, report, ps = free_port(), d / "report.jsonl", []
    env = env_for(d, PORT=str(port), PP_REPORT=str(report), PP_FAKE_AI="[]",
                  PP_SETTINGS=json.dumps({"library": str(d / "lib"), "output_dir": str(d / "out")}))
    try:
        with open(d / "bridge.log", "w") as log:
            ps.append(subprocess.Popen([sys.executable, str(HERE / "bridge.py")], stdout=log, stderr=log, env=env))
        for _ in range(200):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).close()
                break
            except OSError:
                time.sleep(.1)
        q = urllib.parse.urlencode({"run": 'import("/__x/window_checks.js")', "sc": name, "info": json.dumps(info)}, quote_via=urllib.parse.quote)
        ps.append(subprocess.Popen(["chromium", "--headless=new", "--ozone-platform=headless", "--no-sandbox", "--disable-gpu",
                                    f"--user-data-dir={d / 'chromium'}", "--remote-debugging-port=0", "--window-size=1400,1000",
                                    f"http://127.0.0.1:{port}/?{q}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env))
        end = time.time() + LIMIT
        while time.time() < end:
            if got := rows(report):
                return got[-1]
            time.sleep(.1)
        return {"name": name, "result": "BROKEN", "error": f"not finished within {LIMIT} s"}
    finally:
        for p in ps[::-1]:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()


def main(wanted: list[str]) -> int:
    names = re.findall(r"^SC\.(\w+) =", (HERE / "window_checks.js").read_text(), re.M)
    if unknown := set(wanted) - set(names):
        print(f"no such scenario: {', '.join(sorted(unknown))}")
        return 1
    known, faults = {n: issue for issue, ns in KNOWN.items() for n in ns.split()}, 0
    tmp = Path(tempfile.mkdtemp(prefix="ppwindow-"))
    try:
        base, info = seed(tmp)
        with ThreadPoolExecutor(AT_ONCE) as pool:
            for r in pool.map(lambda n: run(tmp, base, info, n), wanted or names):
                name, ok = r["name"], r["result"] == "ok"
                faults += not ok and name not in known
                more = " – no longer a fault: take it out of KNOWN" if ok and name in known else f" (known, #{known[name]})" if name in known else ""
                print(f"{r['result']:6} {name}{more}", "" if ok else json.dumps(r, ensure_ascii=False), flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{faults} fault(s)" if faults else "The window kept everything (known faults aside).")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
