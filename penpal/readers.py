"""Fast readers next to the AI model – each gives the same thing: text, lines with their place on the page (0..1)
and how sure it is. On a Mac, Apple's own text recognition (Vision, the same as Live Text) runs on the Neural Engine:
a page in about a second, the result is shown at once; the AI model can check it afterwards (recheck_fixes).
On every system the optional add-on "Handschrift-Turbo" (Kraken) can be the fast reader instead – it gets more
accurate with every checked piece of work. Later readers (Android/iOS) get the same interface."""
from __future__ import annotations

import difflib
import logging
import re
import sys
from pathlib import Path

log = logging.getLogger("penpal")


# ------------------------------------------------------------------ Apple Vision (macOS)

def apple_available() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        import Vision  # noqa: F401  (pyobjc-framework-Vision)
        return True
    except ImportError:
        return False


def apple_read(jpeg: bytes, lang: str = "de", keep: bool = True) -> dict:
    """Read one page with Apple's text recognition. keep=True: no language correction – the pupil's spelling stays
    as written (Apple would otherwise 'fix' words like a spell checker). Returns {text, lines, conf}."""
    import Foundation
    import Vision
    data = Foundation.NSData.dataWithBytes_length_(jpeg, len(jpeg))
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, None)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setUsesLanguageCorrection_(not keep)
    langs = ["de-DE", "en-GB", "fr-FR"] if lang == "de" else ["en-GB", "de-DE", "fr-FR"]
    req.setRecognitionLanguages_(langs)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        raise RuntimeError(f"Vision: {err}")
    lines = []
    for obs in req.results() or []:
        cands = obs.topCandidates_(1)
        if not cands:
            continue
        c = cands[0]
        bb = obs.boundingBox()  # 0..1, origin bottom left
        x1, w = bb.origin.x, bb.size.width
        y1 = 1 - bb.origin.y - bb.size.height
        box = [round(max(0.0, x1), 4), round(max(0.0, y1), 4), round(min(1.0, x1 + w), 4), round(min(1.0, y1 + bb.size.height), 4)]
        lines.append({"text": str(c.string()), "box": box, "conf": round(float(c.confidence()), 3)})
    return finish(lines)


# ------------------------------------------------------------------ Handschrift-Turbo (optional add-on, any system)
# A separate program (packaging/turbo/penpal_turbo.py, built per system) with Kraken: reads on the processor and gets
# more accurate with the teacher's confirmed lines. PenPal starts it once and keeps it running while it is needed.

TURBO_EXE = {"win32": "penpal-turbo.exe"}.get(sys.platform, "penpal-turbo")


def turbo_dir() -> Path | None:
    """Where the add-on is: the folder chosen in setup/settings, else next to PenPal."""

    from . import config, storage
    # next to the program: the packaged app's executable, or the install folder (Linux runs from source in a venv);
    # Mac: Contents/Resources inside the app, where its signature covers it (#311)
    beside = Path(sys.executable).parent
    for d in (config.load().get("turbo_dir"), beside / "turbo", beside.parent / "Resources" / "turbo", storage.app_dir() / "turbo"):
        if d and (Path(d) / TURBO_EXE).is_file():
            return Path(d)
    return None


def party_model() -> Path | None:
    """party's model file (optional part of the Turbo, ~1 GB): in the Turbo's models/party folder, a "party" folder
    next to PenPal, or the folder chosen in the settings."""
    from . import config, storage
    d = turbo_dir()
    for cand in (config.load().get("party_dir"), d / "models" / "party" if d else None, Path(sys.executable).parent / "party",
                 storage.app_dir() / "party"):
        if cand and (Path(cand) / "model.safetensors").is_file():
            return Path(cand) / "model.safetensors"
    return None


def reading_model() -> str | None:
    """What the Turbo reads with: party if the teacher chose it (and it is there), else the model trained on the
    teacher's confirmed lines (None = the base model)."""
    from . import config
    s = config.load()
    if s.get("turbo_engine") == "party":
        f = party_model()
        if f:
            return f"party:{f}"
    return s.get("turbo_model")


def turbo_available() -> bool:
    return turbo_dir() is not None


_info: dict = {}


def turbo_info(wait: bool = True) -> dict:
    """What the installed Turbo says about itself (version, party, graphics card) – asked once, then remembered.
    Never waits for a Turbo that is busy learning: then whatever is known so far. wait=False: only what is known
    (the window must not wait for the Turbo to start)."""
    d = str(turbo_dir() or "")
    if _info.get("dir") != d:  # another Turbo than the one asked before (installed or chosen meanwhile)
        _info.clear()
    if wait and not _info and d and not turbo.lock.locked():
        try:
            _info.update(turbo.ask({"cmd": "ping"}), dir=d)
        except Exception:  # noqa: BLE001 – a Turbo that does not start has nothing to say
            return {}
    return _info


def turbo_gpu(wait: bool = True) -> dict | None:
    """The graphics card the Turbo reads and learns on – only with the Grafikkarten-Lernpaket installed."""
    return turbo_info(wait).get("gpu") if turbo_available() else None


def gpu_can_learn(wait: bool = True) -> bool:
    """Enough graphics memory for party to learn (from 6.5 GB) – below, it only reads along."""
    return bool(turbo_info(wait).get("learn_batch")) if turbo_gpu(wait) else False


def second_reader(wait: bool = True) -> str | None:
    """'Maybe overlooked?': party on the graphics card, with what it learned from the teacher's pages if it has
    (else its base model). None if the Lernpaket or party's model is missing."""
    from . import config
    f = party_model()
    if not (f and turbo_gpu(wait)):
        return None
    learned = config.load().get("party_model")
    return f"party:{learned if learned and Path(learned).is_file() else f}"


def turbo_free() -> None:
    """party leaves the graphics card again – the AI model needs the memory."""
    if turbo.proc is None or turbo.proc.poll() is not None:
        return  # not running (stopped, or ended with a Stop): nothing to free – and it is not started for this
    try:
        turbo.ask({"cmd": "free"})
    except Exception:  # noqa: BLE001 – a Turbo that ended has freed everything anyway
        pass


class _Turbo:
    """The running add-on: one request at a time (a lock), answers as JSON lines."""

    def __init__(self):
        import threading
        self.proc, self.lock = None, threading.Lock()

    def _start(self):
        import subprocess
        d = turbo_dir()
        if not d:
            raise RuntimeError("Handschrift-Turbo is not installed")
        import os
        pm = party_model()  # where party's parts lie (its model folder) – the Turbo never fetches anything
        env = os.environ | ({"PENPAL_PARTY_DIR": str(pm.parent)} if pm else {})
        self.proc = subprocess.Popen([str(d / TURBO_EXE), "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1, env=env,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ready = self.proc.stdout.readline()
        if '"ready"' not in ready:
            self.stop()
            raise RuntimeError(f"Handschrift-Turbo did not start: {ready[:200]}")

    def ask(self, msg: dict, on_progress=None) -> dict:
        import json
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                self._start()
            self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    self.stop()
                    raise RuntimeError("Handschrift-Turbo ended unexpectedly")
                res = json.loads(line)
                if "progress" in res:
                    if on_progress:
                        on_progress(res)
                    continue
                return res

    def stop(self):
        """End the add-on – a training it runs ends with it (its learning process watches the add-on)."""
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc = None


turbo = _Turbo()


def turbo_read(jpeg: bytes, model: str | None = None) -> dict:
    """Read one page with the add-on (the teacher's trained model if there is one). Returns {text, lines, conf}."""
    import base64
    res = turbo.ask({"cmd": "read", "image_b64": base64.b64encode(jpeg).decode(), "model": model})
    if not res.get("ok"):
        raise RuntimeError(res.get("error", "read failed"))
    return finish(res["lines"])


def finish(lines: list[dict]) -> dict:
    """Reading order, the same fields as the AI's lines (ai = what the machine read)."""
    from .transcribe import lines_to_text
    lines.sort(key=lambda l: (round(l["box"][1] * 50), l["box"][0]))
    for l in lines:
        l["ai"] = l["text"]
    conf = round(sum(l.get("conf", 1) for l in lines) / len(lines), 3) if lines else 0.0
    return {"text": lines_to_text(lines), "lines": lines, "conf": conf}


# ------------------------------------------------------------------ the AI checks a fast reader's text

_PUNCT = re.compile(r"[^\w]+", re.UNICODE)


def recheck_fixes(fast_text: str, ai_text: str, keep: bool, limit: int = 30) -> list[dict]:
    """Where the AI model reads a word differently than the fast reader: one suggestion each, in the form of the
    context fixes ({wrong, right, why, applied}) – shown and applied the same way. Only replaced words count (no
    whole lines the AI added or left out), at most three words at a time. keep=True (spelling is assessed): a
    difference only in punctuation or capitals is not offered – the AI tends to 'tidy up' there, the fast reader
    reads what is written – and nothing is applied by itself."""
    spans = [m.span() for m in re.finditer(r"\S+", fast_text)]  # where every word of the first text stands
    a, b = [fast_text[s:e] for s, e in spans], ai_text.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "replace" or i2 - i1 > 3 or j2 - j1 > 3:
            continue
        wrong, right = " ".join(a[i1:i2]), " ".join(b[j1:j2])
        if keep and _PUNCT.sub("", wrong).casefold() == _PUNCT.sub("", right).casefold():
            continue
        # "at": the place of THIS occurrence in the first text – a word that comes several times is changed where
        # the readers differ, not at its first occurrence
        out.append({"wrong": wrong, "right": right, "why": "", "applied": False, "by": "recheck", "at": spans[i1][0]})
        if len(out) >= limit:
            break
    return out


# ------------------------------------------------------------------ which reader reads better (measured)
# Every reader's own text of a page is kept (page["readings"]); once the teacher has confirmed the page, each one is
# compared with the confirmed text. The readers learn ONLY from the teacher's confirmed lines – this measurement
# decides who checks whom: the better reader checks the weaker one, and only the better one's corrections are
# applied by themselves (the weaker one's stay suggestions).

MIN_PAGES = 8  # confirmed pages per reader before its measurement counts
WINDOW = 20  # only each reader's latest confirmed pages count: the Turbo gets better with every training, and pages
#              an older Turbo read would hold it back long after it reads better than the AI


def accuracy(machine: str, confirmed: str) -> float:
    """Share of the confirmed text the reader got right (character level, spacing ignored)."""
    a, b = " ".join((machine or "").split()), " ".join((confirmed or "").split())
    if not b:
        return 1.0 if not a else 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def scoreboard(pages, window: int = WINDOW) -> dict:
    """{reader: {"pages", "accuracy"}} over confirmed pages (an iterable of page dicts with "readings", "read_at" and
    "text") – per reader only its `window` most recently read pages (pages from before "read_at" count as oldest)."""
    acc: dict[str, list[tuple[float, float]]] = {}
    for p in pages:
        at = p.get("read_at") or {}
        for who, txt in (p.get("readings") or {}).items():
            acc.setdefault(who, []).append((at.get(who) or 0, accuracy(txt, p.get("text") or "")))
    out = {}
    for w, v in acc.items():
        recent = [x for _, x in sorted(v, key=lambda e: e[0])[-window:]]
        out[w] = {"pages": len(recent), "accuracy": round(sum(recent) / len(recent), 4)}
    return out


def better(board: dict, a: str, b: str) -> str | None:
    """The measured better of two readers – None while either has too few confirmed pages (or they are level)."""
    x, y = board.get(a), board.get(b)
    if not x or not y or x["pages"] < MIN_PAGES or y["pages"] < MIN_PAGES:
        return None
    if abs(x["accuracy"] - y["accuracy"]) < 0.005:
        return None
    return a if x["accuracy"] > y["accuracy"] else b
