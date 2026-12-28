"""Small JSON settings file in the usual per-user config location – and next to it a copy of the last good state."""

import contextlib
import copy
import hashlib
import json
import logging
import os
import sys
import threading
from pathlib import Path

log = logging.getLogger("penpal")

DEFAULTS = {
    "language": "en",
    "setup_done": False,
    "engine": "ollama",     # the program that runs the AI: "ollama" | a key of engines.ENGINES
    "engine_models": {},    # {engine: {catalog key: the name the engine gave the model}} (not for Ollama)
    "model": None,          # name of the model PenPal uses, as the engine knows it
    "model_key": None,      # key in catalog.MODELS
    "model_mode": None,     # "single" (one model for everything) | "multi" (own reading models); None = multi if one is set
    "read_model": None,     # reads handwriting when language IS assessed (None = the assessing model)
    "read_model_key": None,
    "read_model_fix": None,  # reads when language is NOT assessed (None = like read_model)
    "read_model_fix_key": None,
    "chat_model": None,     # the assistant (None = the assessing model) – may be a text-only model like gpt-oss
    "chat_model_key": None,
    "opinion_model": None,   # the second opinion (#167): None = switched off
    "opinion_model_key": None,
    "apple_reader": True,   # Mac: Apple's text recognition reads first (seconds per page, shown at once)
    "ai_recheck": True,     # … and the AI model checks it afterwards (offers words it reads differently)
    "recheck_scope": "uncertain",  # … only the lines Apple was unsure about ("all": every page completely)
    "turbo_dir": None,      # Handschrift-Turbo (optional add-on): its folder, if not next to PenPal
    "turbo_use": True,      # … read with it when installed (else the AI reads)
    "turbo_model": None,    # … the model trained on this teacher's confirmed lines (None = the base model)
    "turbo_accuracy": None,
    "turbo_trained_lines": 0,
    "turbo_history": [],
    "turbo_held_kept": False,  # a model was kept after a fair measurement on held lines (#147): from then on strict
    "turbo_engine": "fast",  # how the Turbo reads: "fast" (Kraken model, learns along) | "party" (more accurate, slow)
    "party_dir": None,      # … party's model folder, if not inside the Turbo
    "party_learn": True,    # Grafikkarten-Lernpaket: party learns from confirmed pages on the graphics card
    "party_model": None,    # … what it learned (kept only if at least as accurate as before)
    "party_accuracy": None,
    "party_trained_lines": 0,
    "ai_idle_unload": 10,   # minutes without AI work after which the model leaves the graphics memory (0 = never)
    "print_ocr": True,      # printed text on scans/photos (worksheets, schemes, curricula, lists): the computer's own
                            # text recognition first (Apple / Windows / Tesseract), the AI only where that is not enough
    "name_strip": True,     # without Apple: the AI first reads only the top of every page → sorting after a minute
    "ui_zoom": 100,         # size of the interface in percent (80–150), for small or very large screens
    "queue_small_first": True,  # waiting AI jobs: small ones before large ones (the teacher can still move any)
    "assess_thinking": "auto",  # how much the AI thinks before it assesses: "none" | "medium" | "auto" | "high" (plan.LEVELS)
    "output_dir": None,     # feedback sheets, Excel, texts, prints – None = inside each assignment's folder
    "models_dir": None,     # where the AI models are stored (OLLAMA_MODELS) – None = Ollama's own folder
    "engine_dirs": {},      # … of the other engines: {engine: folder}, each its own (taken over with the engine)
    "strata_accelerator": False,  # Strata guesses ahead with DFlash2: a little faster, more answers in the wrong form
    "ollama_dir": None,     # where PenPal installed the AI engine – None = the system's program folder
    "keep_mistakes": True,  # transcribe exactly, do not fix spelling
}


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "PenPal"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "PenPal"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "penpal"


def _file() -> Path:
    return config_dir() / "settings.json"


def _good_copy() -> Path:
    return config_dir() / "settings-kopie.json"


def sync_dir(folder: Path) -> None:
    """A renamed file has its new name on the disk, too (Windows does this itself and cannot open folders)."""
    with contextlib.suppress(OSError):
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write_safely(path, data: bytes, part: str = ".tmp", private: bool = False) -> None:
    """Whole or not at all: written next to the file, through to the disk, then put in its place – a power cut leaves
    either the old or the new file, never half of one (#240). private: only for this user account."""
    path = Path(path)
    tmp = path.with_name(path.name + part)
    try:
        with open(tmp, "wb") as f:
            if private:
                with contextlib.suppress(OSError):
                    os.chmod(tmp, 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    except OSError:  # disk full, busy: no half file stays behind
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise
    sync_dir(path.parent)


_lock = threading.RLock()
_cache: dict = {"stamp": None, "data": None}  # read again only when the file changed (it is asked for very often)
_unread: OSError | None = None  # the file is there but could not be read just now – nothing is written over it
_problem: dict | None = None    # what the teacher must know about the settings file
_shown: dict | None = None      # … and has been told


def problem() -> dict | None:
    """{'key', 'file'}: the settings file was damaged, gone or not readable – until the window has shown it."""
    return _problem if _problem != _shown else None


def problem_shown() -> None:
    global _shown
    _shown = _problem


def _parse(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("no settings")
    return data


def _last_good() -> dict | None:
    try:
        return _parse(_good_copy())
    except (OSError, ValueError):
        return None


def _stored() -> dict:
    """The settings on the disk. Damaged → set aside, the last good copy takes its place; the teacher is told."""
    global _unread, _problem
    was_unread, _unread = _unread, None
    f = _file()
    try:
        return _parse(f)
    except FileNotFoundError:
        good = _last_good()
        if good is None:
            return {}  # the very first start
        _problem = {"key": "err_settings_gone", "file": f.name}
        with contextlib.suppress(OSError):  # disk full: the copy is used all the same, and stays
            write_safely(f, _good_copy().read_bytes())
        return good
    except OSError as e:  # busy or no rights: it may be fine – what was known is used, nothing is written over it
        _unread = e
        if not was_unread:
            log.error("settings not readable: %s", e)
            _problem = {"key": "err_settings_unread", "file": f.name}
        known = _cache["data"] if _cache.get("path") == str(f) else None
        return known or _last_good() or {}
    except ValueError as e:
        good, aside = _last_good(), None
        try:  # a copy first: whatever happens in between, the damaged file or the good one is in place
            raw = f.read_bytes()
            aside = f.with_name(f"settings-defekt-{hashlib.sha256(raw).hexdigest()[:8]}.json")  # each damage once (#240)
            if not aside.exists():
                log.error("settings damaged (%s), set aside as %s, good copy: %s", type(e).__name__, aside.name, good is not None)
                write_safely(aside, raw)
            write_safely(f, _good_copy().read_bytes() if good is not None else b"{}")
        except OSError as e2:
            _unread = e2
            aside = f if not aside or not aside.exists() else aside
        _problem = {"key": "err_settings_damaged" if good is not None else "err_settings_defaults", "file": aside.name}
        return good or {}


def load() -> dict:
    try:
        st = _file().stat()
        stamp = (str(_file()), st.st_mtime_ns, st.st_size)  # the path too: another config folder is another file
    except OSError:
        stamp = None
    with _lock:
        if stamp is None or _unread or _cache["stamp"] != stamp:
            data = {**DEFAULTS, **_stored()}
            _cache.update(stamp=stamp, data=data, path=str(_file()))
        return copy.deepcopy(_cache["data"])


def save(data: dict) -> None:
    with _lock:
        load()  # a damaged file is set aside before anything takes its place
        if _unread:
            raise _unread
        config_dir().mkdir(parents=True, exist_ok=True)
        raw = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        write_safely(_file(), raw)
        _cache["stamp"] = None
        with contextlib.suppress(OSError):  # only once the file itself is safe: one of the two is always whole
            write_safely(_good_copy(), raw)


def update(**changes) -> dict:
    """Change some settings and keep everything else as it is on disk (e.g. a PIN set meanwhile)."""
    with _lock:
        data = load()
        data.update(changes)
        save(data)
        return data


ROLES = ("assess", "read", "read_fix")
ROLE_FIELDS = {"assess": ("model", "model_key"), "read": ("read_model", "read_model_key"),
               "read_fix": ("read_model_fix", "read_model_fix_key"), "chat": ("chat_model", "chat_model_key"),
               "opinion": ("opinion_model", "opinion_model_key")}


def effective_models(s: dict | None = None) -> dict:
    """Which model actually does which job: {role: (ollama name, catalog key)}. In single mode – or when no own
    reading model is set – the assessing model does everything."""
    s = s if s is not None else load()
    main = (s.get("model"), s.get("model_key"))
    multi = s.get("model_mode") != "single"
    read = (s.get("read_model"), s.get("read_model_key")) if multi and s.get("read_model") else main
    fix = (s.get("read_model_fix"), s.get("read_model_fix_key")) if multi and s.get("read_model_fix") else read
    chat = (s.get("chat_model"), s.get("chat_model_key")) if s.get("chat_model") else main  # independent of the mode
    return {"assess": main, "read": read, "read_fix": fix, "chat": chat,
            "opinion": (s.get("opinion_model"), s.get("opinion_model_key"))}  # (None, None) = switched off


def log_file() -> Path:
    config_dir().mkdir(parents=True, exist_ok=True)
    return config_dir() / "penpal.log"
