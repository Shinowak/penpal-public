"""Bridge between the window (HTML/JS) and the Python side.

Every public method of `Api` is callable from JavaScript as `pywebview.api.<name>(...)`.
Long-running work goes through the pipeline Runner and reports back via
`PenPal.onEvents([...])`, so the user always sees what is happening.
"""

import base64
import collections
import contextlib
import copy
import io
import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path

from PIL import Image

from . import (APP_NAME, AUTHOR_NAME, BUILT_WITH, LICENSE, VERSION, catalog, config, consistency, edits, grading, hardware, jobs, language, opinion, proposals,
               engines, instance, library, notices, ollama, pageorder, plan, privacy, readers, scales, session, subjects, vault)


# file-type filters of the dialogs (pywebview allows only letters, digits and spaces before the brackets)
CLASS_LIST_TYPES = ("Class lists (*.xlsx;*.xls;*.csv;*.docx;*.pdf;*.txt;*.jpg;*.jpeg;*.png;*.heic)", "All files (*.*)")
DOCUMENT_TYPES = ("Documents (*.pdf;*.docx;*.pptx;*.txt;*.md;*.jpg;*.jpeg;*.png;*.heic)", "All files (*.*)")
QUICK_TYPES = ("Photos scans and documents (*.jpg;*.jpeg;*.png;*.heic;*.heif;*.webp;*.tif;*.tiff;*.pdf;*.docx;*.pptx;*.txt)", "All files (*.*)")


def _safe(fn, *args):
    try:
        return fn(*args)
    except Exception:
        log.exception("background step failed")


def _plain_lines(state: dict) -> dict:
    """Without the window's mark for lines that hold a name – it is worked out anew each time, never stored."""
    return dict(state, lines=[{k: v for k, v in x.items() if k != "has_name"} for x in state["lines"]]) if state.get("lines") else state


class Locked(Exception):
    """Raised when something needs private mode (PIN) – the window then asks for the PIN."""
from .documents import DOC_TYPES
from . import pipeline
from .pipeline import Runner, finish_move
from . import transcribe
from .transcribe import IMAGE_TYPES, find_images

log = logging.getLogger("penpal")


class Emitter:
    """Collects events and hands them to the page ~10× per second (keeps the UI smooth)."""

    def __init__(self):
        self.window = None
        self.scrub = lambda events: events  # set by the Api: hides names while they are hidden
        self.tap = lambda event: None  # set by the Api: notices and log (#191)
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()

    def __call__(self, event: dict):
        try:
            self.tap(event)
        except Exception as e:  # the log never stops the work
            log.warning("event not logged: %s", e)
        self.q.put(event)

    def _pump(self):
        while True:
            batch = [self.q.get()]
            time.sleep(0.08)
            while not self.q.empty():
                batch.append(self.q.get_nowait())
            merged: list[dict] = []
            for ev in batch:  # glue consecutive text pieces of the same page together
                last = merged[-1] if merged else None
                if last and ev.get("type") == "trace" and ev.get("ev") == "text" and last.get("type") == "trace" \
                        and last.get("ev") == "text" and last.get("id") == ev.get("id"):
                    last["text"] += ev["text"]
                    last["think"] += ev["think"]
                elif last and ((ev.get("step") == "token" and last.get("step") == "token" and last.get("page") == ev.get("page"))
                             or (ev.get("type") == "chat" and ev.get("state") == "delta" and last.get("type") == "chat"
                                 and last.get("state") == "delta" and last.get("aid") == ev.get("aid"))):
                    last["text"] += ev["text"]
                else:
                    merged.append(dict(ev))
            try:
                merged = self.scrub(merged)
            except Exception as e:  # never send unscrubbed: drop the batch, the next state refresh shows it
                log.warning("events not sent (names could not be hidden): %s", e)
                continue
            if self.window:
                try:
                    self.window.evaluate_js(f"window.PenPal && PenPal.onEvents({json.dumps(merged)})")
                except Exception as e:
                    log.debug("emit failed: %s", e)


class Api:
    def __init__(self):
        self._moved = finish_move()  # first of all: only then the library is whole (#240)
        self._emit = Emitter()
        self._chat_gate = threading.Lock()  # held while the chat answers, and by the setup while it tries another AI engine
        ollama.set_trace(lambda ev: self._emit({"type": "trace", **ev}))  # live view "What is the AI doing?"
        shutil.rmtree(transcribe.pdf_temp_dir(), ignore_errors=True)  # pages of an import that was interrupted
        shutil.rmtree(library.root() / ".plain-temp", ignore_errors=True)  # plain copies left by a crash (#34)
        self._runner = Runner(self._emit)
        self._setup_thread = None
        self._loads: dict[str, threading.Thread] = {}  # what the switch loads right now, outside the queue: {part: thread}
        self._hw = None
        self._window = None
        self._session = privacy.Session()
        self._shown: dict[tuple, collections.deque] = {}  # what the window was shown with ▇▇▇, with its original (undo, #241)
        self._emit.scrub = self._scrub_events
        self._emit.tap = self._note_event
        engines.tell = self.add_notice
        self._parts_cache = (None, [])
        # what the Handschrift-Turbo can do (graphics card?) – asked once in the background, the window does not wait
        threading.Thread(target=readers.turbo_info, daemon=True, name="penpal-turbo-info").start()

    # ================================================================= notices to look up, the log (#191)

    def _note_event(self, ev: dict) -> None:
        job = self._runner._running.get(threading.get_ident())  # only this thread's own job – never the AI's by default
        if notices.watch(ev, job):
            self._emit.q.put({"type": "notices"})
        if job and ev.get("type") == "task":  # the window keeps some results as notices: for this assignment
            ev.setdefault("aid", job["about"]["aid"] or job["about"]["cid"])

    def notices(self) -> dict:
        """What the teacher must know, by session, newest first – with the assignment each one leads to."""
        out = notices.sessions()
        where = {a["id"]: (a["title"], c["name"]) for c in self._classes() for a in c["assignments"]}
        classes = {c["id"]: c["name"] for c in self._classes()}
        items = [i for s in out["sessions"] for i in s["items"]]
        anonymous = {aid for aid in {i["aid"] for i in items if i["who"]} if aid in where and library.get_assignment(aid).get("anonymous")}
        for i in items:
            i["title"], i["class"] = where.get(i["aid"]) or ("", classes.get(i["aid"], ""))
            if i["aid"] in anonymous:
                i["who"] = ""
            if i["aid"] not in where:
                i["aid"] = None  # a class, or deleted since
        if not self._session.names_visible():
            out = privacy.mask_shown_all(out, self._all_name_parts())
        return out

    def notices_seen(self) -> bool:
        notices.seen()
        return True

    def add_notice(self, key: str, p: dict | None = None, aid: str | None = None, tab: str = "") -> bool:
        """The window told the teacher something that can be looked up later."""
        notices.add(key, p, aid, tab)
        self._emit.q.put({"type": "notices"})
        return True

    def save_log(self, full: bool, texts: dict) -> str:
        """The complete log of the kept sessions as a text file in the output folder, names as short labels. full: with
        the requests to the AI and its answers (pupils' texts) – only in private mode. texts: the window's language."""
        if full:
            self._need_private()
        out = notices.export(library.out_dir("Protokoll"), texts, full, f"{APP_NAME} {VERSION}")
        self.open_path(str(out.parent))
        return str(out)

    @property
    def _settings(self) -> dict:
        """Always the current settings on disk (cached) – never an old copy that could undo a PIN change."""
        return config.load()

    # ================================================================= private / public mode

    def _need_private(self):
        if not self._session.names_visible():
            raise Locked("locked")
        self._session.touch()

    def _remember_shown(self, place: tuple, original: dict, shown: dict) -> None:
        """An undo step is the state the window was shown: with ▇▇▇ in it, only its original can say who that was."""
        if not privacy.has_mask(shown):
            return
        seen = self._shown.setdefault(place, collections.deque(maxlen=100))  # as many as the window keeps steps
        if not any(o == original and sh == shown for o, sh in reversed(seen)):
            seen.append((copy.deepcopy(original), copy.deepcopy(shown)))

    PAGE_KEYS = ("lines", "text", "context_fixes")
    MASKED_FIELDS = ("title", "consistency", "scheme_draft", "refs_dismissed")  # of an assignment, sent back as shown

    def _remember_assignment(self, a: dict, shown: dict) -> None:
        pick = lambda x, keys: {k: x.get(k) for k in keys}  # noqa: E731
        for p, sh in zip(a["pages"], shown["pages"]):
            self._remember_shown(("page", a["id"], p["id"]), pick(p, self.PAGE_KEYS), _plain_lines(pick(sh, self.PAGE_KEYS)))
        for sid, sub in a["submissions"].items():
            self._remember_shown(("sub", a["id"], sid), pick(sub, self.UNDO_KEYS), pick(shown["submissions"][sid], self.UNDO_KEYS))
        self._remember_shown(("assignment", a["id"]), pick(a, self.MASKED_FIELDS), pick(shown, self.MASKED_FIELDS))

    def _names_back(self, new, current, parts: list[str], place: tuple | None = None):
        """An edit made while names were hidden, with the names again; place: an undo step, which comes from any state
        shown before. Also with names visible: the step may be older. Raises privacy.MaskUnmatched."""
        if not privacy.has_mask(new):
            return new
        masked = [(current, privacy.mask_all(current, parts))]
        sources = [list(self._shown.get(place) or [])] if place else []
        return privacy.unmask(new, sources + ([[(current, current)]] if self._session.names_visible() else []) + [masked], parts)

    def _shown_texts(self, x):
        """The teacher's own texts that belong to no class (rules, comment bank): with names hidden, those of every class."""
        return x if self._session.names_visible() else privacy.mask_all(x, self._all_name_parts())

    def _no_mask(self, text: str) -> None:
        """A new text taken from what is shown while names are hidden: whom its ▇▇▇ means is not known – refused, the
        window says so (#242)."""
        if not self._session.names_visible() and privacy.has_mask(text):
            raise privacy.MaskUnmatched("a new text holds a masked name")

    def privacy_state(self) -> dict:
        return self._session.state()

    def unlock(self, pin: str) -> dict:
        return self._session.unlock(pin)

    def teacher_active(self) -> bool:
        """The teacher typed, clicked or scrolled: names stay visible for the time set. Nothing the window fetches by
        itself counts – while the AI works nobody may be there (#242)."""
        self._session.touch()
        return True

    def lock(self) -> bool:
        self._session.lock()
        return True

    def set_pin(self, new: str, old: str = "") -> dict:
        if privacy.has_pin():
            r = self._session.verify(old)  # the same slowing down as unlocking
            if not r["ok"]:
                return {"ok": False, "key": "pin_wrong", "wait": r.get("wait")}
        try:
            ok = privacy.set_pin(new, old)
        except ValueError:
            return {"ok": False, "key": "pin_format"}
        if ok:
            self._session.lock()
        return {"ok": ok, "key": None if ok else "pin_wrong"}

    def remove_pin(self, old: str) -> dict:
        r = self._session.verify(old)
        return {"ok": r["ok"] and privacy.remove_pin(old), "wait": r.get("wait")}

    def _with_pseudonyms(self, c: dict) -> dict:
        before = dict(c.get("pseudonyms") or {})
        privacy.pseudonyms(c)
        if c.get("pseudonyms", {}) != before:
            with library._lock:
                raw = library.get_class(c["id"])
                raw["pseudonyms"] = c.get("pseudonyms", {})
                library.save_class(raw)
        return c

    def _attach(self, window):
        self._window = window
        self._emit.window = window

    def _lang(self):
        return self._settings.get("language", "en")

    # ================================================================= basics

    def get_state(self) -> dict:
        return {
            "app": APP_NAME, "version": VERSION, "author": AUTHOR_NAME, "built_with": BUILT_WITH,
            "undo_keys": list(self.UNDO_KEYS),  # what undo remembers per pupil (one list for both sides)
            "license": LICENSE, "settings": {k: v for k, v in self._settings.items() if k not in ("pin_hash", "pin_salt")},
            "os": {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux"),
            "model_info": catalog.localize(catalog.BY_KEY[k]) if (k := self._settings.get("model_key")) in catalog.BY_KEY else None,
            # which model does which job (one model: all three the same)
            "jobs": {r: (catalog.localize(catalog.BY_KEY[k]) if k in catalog.BY_KEY else ({"name": n} if n else None))
                     for r, (n, k) in config.effective_models(self._settings).items()},
            "ai_active": self._runner.active,  # which model works right now, for what
            "library": str(library.root()), "busy": self._runner.busy(), "paused": self._runner.paused_info(),
            "paused_problem": self._runner.take_paused_problem(),  # damaged pause list set aside (#31)
            "settings_problem": config.problem(),  # settings file damaged: set aside, last good copy or defaults (#240)
            "queue": self._scrub_events(self._runner.queue_info()),
            "apple_reader": readers.apple_available(),  # Mac: Apple's text recognition can read first
            # 'Maybe overlooked?': why it is (not) there – no Turbo · no Lernpaket · no party model · ready
            "second_reader": ("ready" if readers.second_reader(wait=False) else "none" if not readers.turbo_available()
                              else "wait" if not readers.turbo_info(wait=False)
                              else "noparty" if readers.turbo_gpu(wait=False) else "nogpu"),
            "party_accuracy": self._settings.get("party_accuracy"),
            "lost_jobs": self._runner.lost_at_exit(),  # what the last closing had to drop (told once)
            "print_ocr": __import__("penpal.printocr", fromlist=["engine"]).engine(),  # printed text: the system's recognition
            # encrypted data but no key on this computer (new installation, other computer) → ask for the saved key
            "key_missing": vault.key_missing(library.root()),
        }

    def settings_problem_shown(self) -> bool:
        config.problem_shown()
        return True

    # places on disk: where the data goes, and folders whose programs PenPal starts – only with names visible (PIN),
    # like set_places; otherwise a locked window could point the Turbo at any program or the library elsewhere
    PLACE_KEYS = ("library", "output_dir", "turbo_dir", "party_dir", "models_dir", "ollama_dir")

    def set_setting(self, key: str, value):
        if key in self.PLACE_KEYS:
            self._need_private()
        if key in config.DEFAULTS or key in ("theme", "style", "accent", "variant", "last_seen", "library", "custom_scales", "lock_minutes", "auto_rules", "hidden_tips", "class_defaults", "explain_mode", "tutorial_mode"):  # (encryption: own switch)
            config.update(**{key: value})
            if key == "queue_small_first":
                self._runner.resort()
            if key == "strata_accelerator" and engines.name() == "strata":
                threading.Thread(target=self._restart_strata, daemon=True, name="penpal-accelerator").start()
        return self._settings

    def _restart_strata(self) -> None:
        """The job that runs and the chat's answer end first – then Strata ends and starts as chosen with the next work."""
        with self._runner.ai_gate, self._chat_gate:
            engines.ENGINES["strata"].settings_changed()

    # ================================================================= setup

    def detect_hardware(self) -> dict:
        self._hw = None
        log.info("hardware: %s", json.dumps(self._computer()))
        return self._offer(self._first_engine())

    def _first_engine(self) -> str:
        """The engine ticked at first: in the first setup the one proposed for this computer (#308), later the one in use."""
        if self._settings.get("setup_done"):
            return engines.name()
        return next((k for k, a in catalog.engine_advice(self._hw).items() if a["recommended"]), engines.name())

    def _models_folder(self, engine: str, chosen: str | None = None) -> dict:
        """Where this engine keeps its models. chosen: in the setup, not saved yet ("" = the default folder)."""
        from . import storage
        with engines.using(engine, chosen):
            if other := engines.current():
                return {"path": str(other.models_dir()), "changeable": not other.find_binary()}
        own = self._settings.get("models_dir") if chosen is None else chosen
        return {"path": str(own or hardware.ollama_models_dir()), "changeable": not storage.system_service()}

    def _computer(self, engine: str | None = None, chosen: str | None = None) -> dict:
        """What this computer can do – the free space is that of the folder where the engine keeps its models (#249)."""
        folder = self._models_folder(engine or engines.name(), chosen)["path"]
        self._hw = (self._hw or hardware.detect()) | {"disk_free_gb": hardware.free_disk_gb(Path(folder))}
        return self._hw

    def _offer(self, engine: str, chosen: str | None = None) -> dict:
        """What the setup shows for one engine on this computer."""
        return {"hw": self._computer(engine, chosen), "models_folder": self._models_folder(engine, chosen), "engine": engine, "engines": engines.NAMES, "engine_now": engines.name(),
                "advice": catalog.engine_advice(self._hw),
                "models": catalog.recommend(self._hw, engine=engine), "plan": catalog.plan(self._hw, engine)}

    def recommend_for(self, overrides: dict, engine: str | None = None, models_dir: str | None = None) -> dict:
        """engine: the one the teacher ticked (None: the one to start with); models_dir: the folder for the models as chosen in the setup so far (see _models_folder)."""
        hw = dict(self._hw or hardware.detect())
        hw.update({k: v for k, v in overrides.items() if v is not None})
        self._hw = hw
        return self._offer(engine if engine in engines.NAMES else self._first_engine(), models_dir)

    def models_overview(self) -> dict:
        """'Change model' in Settings: this computer, every model with how well it fits here and what we know about
        it, which model does which job now, and our suggestion for this computer (with reasons)."""
        self._computer()
        try:
            have = set(ollama.installed_models()) if ollama.is_running() else set()
        except Exception:
            have = set()
        s = self._settings
        eff = config.effective_models(s)
        out = []
        for m in catalog.recommend(self._hw):
            names = self._names(m)
            installed = any(n in have or f"{n}:latest" in have for n in names)
            out.append(m | {"installed": installed, "jobs": [r for r in (*config.ROLES, "opinion") if eff[r][1] == m["key"] or eff[r][0] in names],
                            "current": eff["assess"][1] == m["key"] or eff["assess"][0] in names})
        b = catalog.budget(self._hw)
        multi = s.get("model_mode") != "single" and bool(s.get("read_model") or s.get("read_model_fix"))
        now = {"mode": "multi" if multi else "single", "assess": s.get("model_key"),
               "read": s.get("read_model_key") if s.get("read_model") else None,
               "read_fix": s.get("read_model_fix_key") if s.get("read_model_fix") else None,
               "chat": s.get("chat_model_key") if s.get("chat_model") else None,
               "opinion": s.get("opinion_model_key") if s.get("opinion_model") else None,
               "mem": catalog.memory_gb(self._hw), "accel": self._hw.get("accel")}
        return {"hw": self._hw, "engine": engines.name(), "models": out, "now": now, "plan": catalog.plan(self._hw),
                "cap_gb": b["fast_gb"] if b["fast_gb"] > 0 else b["slow_gb"]}

    @staticmethod
    def _names(m: dict) -> list[str]:
        return catalog.names(m)

    def _have(self, key: str | None) -> str | None:
        """The Ollama name of an already downloaded catalogue model (None = not on this computer)."""
        if not key or not ollama.is_running():
            return None
        return next((n for n in self._names(catalog.BY_KEY[key]) if ollama.has_model(n)), None)

    def set_models(self, mode: str, assess: str, read: str | None = None, read_fix: str | None = None,
                   chat: str | None = None, opinion_key: str | None = None) -> dict:
        """Which model does which job ('single': one model for everything). Applied at once for downloaded models;
        missing ones are downloaded in the background first – until then everything stays as it is."""
        want = {"assess": assess, "read": read if mode == "multi" else None, "read_fix": read_fix if mode == "multi" else None,
                "chat": chat, "opinion": opinion_key if opinion_key != assess else None}  # the same model again is no second opinion
        if mode == "multi" and not any(want[r] and want[r] != assess for r in ("read", "read_fix")):
            mode = "single"  # 'several models' with no other model is one model – say so, do not store a contradiction
        missing = [(k, r) for r, k in want.items() if k and not self._have(k)]
        if missing:
            return {"ok": self.start_setup_jobs(missing, mode, want), "switched": False}
        self._apply_models(mode, want)
        return {"ok": True, "switched": True}

    def _apply_models(self, mode: str, want: dict, names: dict | None = None):
        fields = {"model_mode": mode, "engine": engines.name()}
        for role, key in want.items():
            name_f, key_f = config.ROLE_FIELDS[role]
            if role != "assess" and (not key or key == want["assess"]):
                fields.update({name_f: None, key_f: None})  # the assessing model does this job itself
            elif key:
                fields.update({name_f: (names or {}).get(key) or self._have(key), key_f: key})
        config.update(**fields)
        if want.get("assess"):  # the main model is used next – load it in the background
            m = fields.get("model")
            self._load_ai("model:" + ollama._norm(m), lambda: ollama.warm_up(m))

    def use_plan(self) -> dict:
        """'Take the suggestion' – mode and all models as suggested for this computer."""
        pl = catalog.plan(self._computer())
        return self.set_models(pl["mode"], pl["assess"], pl["read"], pl["read_fix"])

    def use_model(self, model_key: str | None, role: str = "assess") -> dict:
        """One job → one model (None for a reading job = the assessing model reads)."""
        s = self._settings
        eff = config.effective_models(s)
        want = {r: (eff[r][1] if s.get(config.ROLE_FIELDS[r][0]) or r == "assess" else None) for r in config.ROLES}
        want[role] = model_key
        mode = "multi" if (want["read"] and want["read"] != want["assess"]) or (want["read_fix"] and want["read_fix"] != want["assess"]) else "single"
        return self.set_models(mode, want["assess"], want["read"], want["read_fix"])

    def start_setup(self, model_key: str, role: str = "assess", read_key: str | None = None) -> bool:
        """First setup / 'set up again' with one model (the reading jobs are left as they are)."""
        return self.start_setup_jobs([(model_key, role)], None, None)

    def cancel_setup(self) -> bool:
        """Stop a running download / setup. What is already downloaded stays on disk – a later download goes on from
        there; the models in use stay as they are."""
        th = self._setup_thread
        if not (th and th.is_alive()):
            return False
        self._setup_cancel = True
        ollama.abort(th.ident)
        return True

    def start_setup_jobs(self, jobs: list, mode: str | None, want: dict | None) -> bool:
        """Download (if needed) and try the models in jobs [(key, role)]; afterwards apply `want` (all jobs) –
        or, without want, just the one model for its job."""
        if self._setup_thread and self._setup_thread.is_alive():
            return False
        self._setup_cancel = False
        self._setup_thread = threading.Thread(target=self._setup, args=([tuple(j) for j in jobs], mode, want), daemon=True)
        self._setup_thread.start()
        return True

    def setup_models(self, mode: str, assess: str, read: str | None = None, read_fix: str | None = None,
                     places: dict | None = None, chat: str | None = None, engine: str | None = None) -> bool:
        """The setup wizard: storage places, then everything that is chosen, downloaded and tried in one go.
        engine: the program that shall run the AI – taken over only when its models have passed the test."""
        if self._setup_thread and self._setup_thread.is_alive():
            return False
        self._places = places or {}
        self._engine = engine if engine in engines.NAMES else None
        want = {"assess": assess, "read": read if mode == "multi" else None, "read_fix": read_fix if mode == "multi" else None,
                "chat": chat}
        jobs, seen = [], set()
        for role, key in want.items():
            if key and key not in seen:
                jobs.append((key, role))
                seen.add(key)
        return self.start_setup_jobs(jobs, mode, want)

    def _fetch(self, m: dict, i: int, n: int, role: str) -> str:
        """One model: found on this computer or downloaded (progress as setup events). Returns its name."""
        e = self._emit
        e({"type": "setup", "info": "dl_which", "vars": {"i": i, "n": n, "name": m["name"], "role": role}})
        name = f"penpal-{m['key']}" if m.get("create") else m["pull"]
        other = engines.current()
        existing = next((x for x in (catalog.names(m) if other else [name, *m.get("aliases", [])]) if ollama.has_model(x)), None)
        if existing:
            e({"type": "setup", "info": "model_found", "vars": {"name": m["name"]}})
            return existing
        t0, last = time.time(), [0.0, 0]

        def prog(done, total, status):
            if getattr(self, "_setup_cancel", False):
                raise ollama.Cancelled()
            now = time.time()
            if now - last[0] < 0.5 and done < total:
                return
            speed = (done - last[1]) / max(now - last[0], 0.1) if last[0] else 0
            last[0], last[1] = now, done
            e({"type": "setup", "progress": 2, "done": done, "total": total, "speed": speed,
               "status": status, "elapsed": now - t0, "which": m["name"]})
        got = ollama.pull(m["pull"], prog, log.info, create=m.get("create"), alias=name)
        if other:  # this engine gives its models names of its own: remembered under the catalogue's
            known = config.load().get("engine_models") or {}
            known[engines.name()] = {**known.get(engines.name(), {}), m["key"]: got}
            config.update(engine_models=known)
        return got

    def _setup(self, jobs: list, mode: str | None = None, want: dict | None = None):
        old, new = engines.name(), getattr(self, "_engine", None) or engines.name()
        self._engine = None
        folder = (getattr(self, "_places", None) or {}).get("models") if new != "ollama" else None
        with engines.using(new, folder):  # this thread only: until the test is passed, everything else keeps the engine in use
            self._setup_with(old, new, jobs, mode, want, folder)

    @contextlib.contextmanager
    def _ai_to_itself(self, old: str):
        """While another engine is tried and taken over: the job that runs and the chat's answer end first, the next ones
        wait (and then use the engine that is in use), the old engine frees the graphics memory."""
        told, held = False, []
        try:
            for gate in (self._runner.ai_gate, self._chat_gate):
                while not gate.acquire(timeout=0.3):
                    if getattr(self, "_setup_cancel", False):
                        raise ollama.Cancelled()
                    if not told:
                        self._emit({"type": "setup", "info": "st3_wait"})
                        told = True
                held.append(gate)
            with engines.using(old):
                ollama.unload_used()
            yield
        finally:
            for gate in held:
                gate.release()

    def _setup_with(self, old: str, new: str, jobs: list, mode: str | None, want: dict | None, folder: str | None):
        tried, gate = [], contextlib.ExitStack()
        e = self._emit
        here = {m["key"]: m for m in catalog.offered(new)}
        models = [(catalog.localize(here.get(k) or catalog.BY_KEY[k]), r) for k, r in jobs]
        label = getattr(engines.current(), "label", "Ollama")
        os_name = (self._hw or hardware.detect())["os"]
        places, self._places = getattr(self, "_places", {}) or {}, {}
        try:
            if new != "ollama":  # Ollama's folders stay as they are; the other engine makes its own in the chosen one
                places.pop("ollama", None)
                places.pop("models", None)
            if places:  # chosen in the wizard – applied before anything is downloaded
                e({"type": "setup", "step": 1, "state": "active"})
                def moved(**kw):
                    if kw.get("step") == "move":
                        e({"type": "setup", "info": "pl_moving", "vars": {"what": kw["what"], "pct": round(100 * kw["done"] / max(kw["total"], 1))}})
                self._runner.apply_places(moved, places, True)
            e({"type": "setup", "step": 1, "state": "active"})
            if ollama.is_running():
                e({"type": "setup", "info": "inst_found", "vars": {"v": ollama.version(), "engine": label}})
            elif ollama.find_binary():
                e({"type": "setup", "info": "inst_starting", "vars": {"engine": label}})
                ollama.start(log.info)
            else:
                ollama.install(os_name, step=lambda k: e({"type": "setup", "info": k, "vars": {"engine": label}}),
                               progress=lambda d, t, s: e({"type": "setup", "progress": 1, "done": d, "total": t, "speed": s}),
                               log=log.info, target_dir=self._settings.get("ollama_dir"))
            ollama.ensure_models_dir(log.info)
            e({"type": "setup", "step": 1, "state": "done", "vars": {"v": ollama.version(), "engine": label}})

            e({"type": "setup", "step": 2, "state": "active"})
            names = {m["key"]: self._fetch(m, i + 1, len(models), r) for i, (m, r) in enumerate(models)}
            e({"type": "setup", "step": 2, "state": "done"})

            e({"type": "setup", "step": 3, "state": "active"})
            if new != old:
                gate.enter_context(self._ai_to_itself(old))
                tried = list(names.values())
            # readers are tried first, the assessing model last – so the one that is used next stays loaded
            order = sorted(models, key=lambda mr: mr[1] == "assess")
            secs = 0.0
            for m, r in order:
                e({"type": "setup", "info": "st3_which", "vars": {"name": m["name"], "role": r}})
                secs = ollama.warm_up(names[m["key"]])
            share = ollama.gpu_share(names[order[-1][0]["key"]])
            e({"type": "setup", "step": 3, "state": "done",
               "vars": {"s": round(secs), "gpu": None if share is None else round(share * 100), "other": new != "ollama"}})
            if folder:
                config.update(engine_dirs={**(config.load().get("engine_dirs") or {}), new: folder})
            if want is not None:
                full = {r: k for r, k in want.items()}
                if not full.get("assess"):
                    full["assess"] = self._settings.get("model_key")
                self._apply_models(mode or "single", full, names)
            else:  # one model for one job
                (m, role), = models
                name_f, key_f = config.ROLE_FIELDS[role]
                config.update(engine=new, **{name_f: names[m["key"]], key_f: m["key"]}, **({"model_mode": "multi"} if role != "assess" else {}))
            if any(r == "assess" for _, r in models):
                config.update(setup_done=True)
            tried = []
            e({"type": "setup", "finished": True, "model": next(iter(names.values())), "role": models[0][1]})
        except ollama.Cancelled:
            log.info("setup cancelled by the teacher")
            e({"type": "setup", "cancelled": True})
        except ollama.OllamaError as err:
            if getattr(self, "_setup_cancel", False):  # the cut connection shows up as an error of the engine
                log.info("setup cancelled by the teacher (%s)", err)
                e({"type": "setup", "cancelled": True})
            else:
                log.error("setup failed: %s", err)
                e({"type": "setup", "error": err.key, "detail": err.detail})
        except Exception as err:
            if getattr(self, "_setup_cancel", False):
                e({"type": "setup", "cancelled": True})
            else:
                log.exception("setup crashed")
                e({"type": "setup", "error": "err_unexpected", "detail": repr(err)})
        finally:
            ollama.clear_abort(threading.get_ident())
            for m in tried:  # not taken over: it must not stay in the memory beside the engine in use
                ollama.unload(m)
            gate.close()

    # ================================================================= reference data

    def reference(self) -> dict:
        return {
            "subjects": [{"id": k, "name": v["name"], "short": v.get("short", v["name"]), "marks": v["marks"], "text_language": v["text_language"],
                          "text_languages": v.get("text_languages", [v["text_language"]]),
                          "marks_by_lang": {l: subjects.marks_for(k, l) for l in v.get("text_languages", [v["text_language"]])},
                          "defaults": v.get("defaults", {}), "criteria": v.get("criteria", []),
                          "criteria_ready": subjects.criteria_ready(k),
                          "aliases": v.get("aliases", []), "group": v.get("group", "general"), "language_subject": bool(v.get("language_subject")), "in_group": v.get("in_group", v["name"]),
                          "descriptors": {c["id"]: {l: {b[0]: subjects.descriptor(k, c["id"], b[0], l) for b in scales._ES_BANDS}
                                                    for l in ("en", "de")} for c in v.get("criteria", [])}}
                         for k, v in subjects.SUBJECTS.items()],
            "scales": scales.all_scales(self._settings.get("custom_scales")),
            "scale_groups": scales.GROUPS,
        }

    # ================================================================= classes

    @staticmethod
    def _add_years(c: dict) -> dict:
        """Curricula read before year groups were known: work them out once from the stored pages (no AI)."""
        from . import documents
        if not any("year" not in it for cu in c.get("curricula", []) for it in cu.get("items") or []):
            return c
        with library._lock:  # into the class as it is now, not as the overview read it (#244)
            now, changed = library.get_class(c["id"]), False
            for cu in now.get("curricula", []):
                f = library.class_dir(c["id"]) / "curriculum" / (cu["file"] + ".pages.json")
                if any("year" not in it for it in cu.get("items") or []) and f.exists():
                    pages = json.loads(vault.read_text(f))
                    marks = documents.year_marks(pages)
                    for it in cu["items"]:
                        it["year"] = documents.year_of(pages, marks, it.get("quote", ""), it.get("page", 0))
                    changed = True
            if changed:
                library.save_class(now)
                c["curricula"] = now["curricula"]
        return c

    def _shown_class(self, c: dict) -> dict:
        """A class as the window may see it: with names hidden, the pupils carry their pseudonyms."""
        return c if self._session.names_visible() else privacy.public_class(c)

    def list_classes(self) -> list[dict]:
        out = [self._with_pseudonyms(self._add_years(c)) | {"text_language_eff": subjects.text_language(c)} for c in library.list_classes()]
        if not self._session.names_visible():
            parts = self._all_name_parts()  # a title copied from another class may name a pupil of that one (#260)
            out = [privacy.public_class(c) | {"assignments": privacy.mask_all(c["assignments"], parts)} for c in out]
        return out

    def broken_files(self) -> list[str]:
        """Files the class overview or the photo inbox could not read (#31) – the window names them; untouched."""
        from . import photos
        photos.inbox_shown()  # notes a damaged inbox list
        return library.broken_files()

    def create_class(self, name: str, subject: str, year: str, scale_id: str, students_text: str,
                     color: str | None = None, system: str = "", level: str = "", school_type: str = "",
                     text_language: str = "", rounding: str = "") -> dict:
        names = [n for n in students_text.replace(";", "\n").splitlines() if n.strip()]
        c = library.create_class(name.strip() or "Class", subject, year.strip(), scale_id, names)
        c.update({k: v for k, v in (("color", color), ("system", system), ("level", level), ("school_type", school_type),
                                    ("text_language", text_language), ("rounding", rounding)) if v})
        library.save_class(c)
        return self._shown_class(c)

    def update_class(self, class_id: str, fields: dict) -> dict:
        if "students_text" in fields or "name" in fields:
            self._need_private()
        c = library.get_class(class_id)
        old_scale = scales.for_class(c, self._settings.get("custom_scales"))
        for k in ("name", "subject", "year", "scale_id", "color", "system", "level", "school_type", "delete_after",
                  "text_language", "rounding"):
            if k in fields:
                c[k] = fields[k]
        checks = self._recheck_grades(c, old_scale)
        if "students_text" in fields:
            library.save_class(c)
            old = {s["id"] for s in c["students"]}
            names_before = {s["id"]: s["name"] for s in c["students"]}
            notices.flush()  # with pseudonyms while every pupil is still in the list
            work = library.student_work(class_id)
            new = library.set_students(class_id, fields["students_text"].replace(";", "\n").splitlines(), work)
            valid = {s["id"] for s in new["students"]}
            gone = old - valid
            if gone & work.keys():
                library.snapshot("pupils_removed")
            by_name = {s["name"]: s["id"] for s in reversed(new["students"])}  # first pupil with that name
            transfer = {k: by_name[v] for k, v in (fields.get("transfer") or {}).items() if k in gone and v in by_name}
            added = valid - old
            if gone:  # parts of a name that another pupil still has stay
                left = set(privacy._name_parts(new))
                notices.forget([p for p in privacy.name_parts(names_before[i] for i in gone) if p not in left],
                               {class_id} | {a["id"] for a in library.class_assignments(class_id)})
            for a in library.class_assignments(class_id):
                changed = library.release_pupils(a, valid, gone, transfer)
                if added and self._sort_new_pupils(a, new["students"], added):
                    changed = True
                if changed:
                    self._runner._rebuild_transcripts(a)
                    library.save_assignment(a)
            return self._shown_class(new) | {"works_to_check": checks}
        return self._shown_class(library.save_class(c)) | {"works_to_check": checks}

    def _recheck_grades(self, c: dict, old: dict) -> int:
        """The class got another scale (#236): an own grade that does not mean the same there stays, a language grade
        no longer counts (or counts again); such a work is to be checked once more (#151) – told per assignment.
        Returns how many works."""
        from . import learning
        custom = self._settings.get("custom_scales")
        new, total = scales.for_class(c, custom), 0
        if new["id"] == old["id"]:
            return 0
        for aid in [a["id"] for a in library.class_assignments(c["id"])]:
            n = 0
            with library._lock:  # a running job must not save in between
                a = library.get_assignment(aid)
                for sub in a["submissions"].values():
                    own = sub.get("final_override")
                    other = bool(own) and not scales.keeps(own, old, new)
                    for score in ((sub.get("assessment") or {}).get("language_scores") or {}).values():
                        counted = grading.language_given(score, old) is not None
                        grading.language_moves(score, scales.get(score["scale"], custom) if score.get("scale") else old, new)
                        other |= counted != (grading.language_given(score, new) is not None)
                    if other:
                        sub.update(confirmed=False, override_unchecked=bool(own))
                        n += 1
                library.save_assignment(a)
            if n:
                learning.follow_all(a, c)
                self.add_notice("act_scale_check", {"n": n}, aid, "assess")
            total += n
        return total

    @staticmethod
    def _sort_new_pupils(a: dict, students: list[dict], added: set[str]) -> bool:
        """A pupil added to the list afterwards gets their pages at once: open pages that carry the new name are
        assigned by the name on the sheet (no AI, no waiting) – the rest of a handwriting group follows."""
        from .assess import match_student
        from .handwriting import propagate
        hit = False
        for p in sorted(a.get("pages", []), key=lambda p: p.get("order", 0)):
            if p.get("student_id") or not p.get("text") or p.get("doc_page"):  # a typed file: its first page names it
                continue
            sid, conf = match_student(p["text"], students)  # against the whole list: a similar name stays apart
            if sid in added:
                p.update(student_id=sid, sorted_by="name", confidence=conf, match=None, taken_off=False)
                propagate(a["pages"], p["id"], sid)
                hit = True
        return hit

    def students_preview(self, class_id: str, students_text: str) -> dict:
        """What saving this class list would do with the work: pupils removed (with their pages/assessments and a
        similar remaining name to hand the work to) and names that count as corrected (work stays)."""
        self._need_private()
        c = library.get_class(class_id)
        work = library.student_work(class_id)
        names = students_text.replace(";", "\n").splitlines()
        new, removed, renamed = library.match_students(c["students"], names, work)
        out = []
        for s in removed:
            w = work.get(s["id"])
            if not w:
                continue
            best = max(new, key=lambda n: library.similar(n["name"], s["name"]), default=None)
            out.append(dict(w, id=s["id"], name=s["name"],
                            suggest=best["name"] if best and library.similar(best["name"], s["name"]) >= library.SUGGEST_SIMILAR else None))
        return {"removed": out, "renamed": [r for r in renamed if r["id"] in work]}

    def delete_class(self, class_id: str) -> bool:
        self._need_private()
        c = library.get_class(class_id)
        aids = {class_id} | {a["id"] for a in library.class_assignments(class_id)}
        notices.flush()  # with pseudonyms while the class is known
        kept = library.delete_class(class_id)
        notices.forget(privacy._name_parts(c), aids)
        if kept:
            notices.add("nt_states_kept", {"n": kept})
        return True

    def _file_dialog(self, kind, **kw):
        """Open a file dialog. If a filter label is not accepted by pywebview (only letters, digits and
        spaces are allowed before the brackets), open it without filters instead of failing."""
        try:
            return self._window.create_file_dialog(kind, **kw)
        except ValueError as e:
            log.warning("file filter rejected, dialog without filter: %s", e)
            kw.pop("file_types", None)
            return self._window.create_file_dialog(kind, **kw)

    def pick_class_lists(self) -> list[str]:
        self._need_private()
        import webview
        res = self._file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=CLASS_LIST_TYPES)
        return [str(p) for p in res or []]

    def read_students(self, path: str) -> dict:
        """Class list file → names (runs while the dialog shows a spinner)."""
        self._need_private()
        from . import students
        try:
            names, notes = students.read_with_notes(path, config.effective_models(self._settings)["read_fix"][0] or "")
            return {"ok": True, "names": names, "notes": notes, "same": students.same_names(names)}  # same name twice: said (#33)
        except students.ProtectedList as e:
            return {"ok": False, "key": "err_list_password", "detail": str(e)}
        except students.UnsupportedList as e:
            return {"ok": False, "key": "err_list_format", "detail": str(e)}
        except ollama.OllamaError as e:
            return {"ok": False, "key": e.key, "detail": e.detail}
        except Exception as e:
            log.exception("reading class list failed")
            return {"ok": False, "key": "err_unexpected", "detail": repr(e)}

    def syllabus_options(self) -> dict:
        from . import syllabi
        return {"systems": syllabi.SYSTEMS, "groups": syllabi.SYSTEM_GROUPS, "school_types": syllabi.SCHOOL_TYPES,
                "catalog": [{k: e[k] for k in ("system", "level", "subject", "title", "langs") if k in e} for e in syllabi.CATALOG]}

    def fetch_curriculum(self, class_id: str) -> str:
        c = library.get_class(class_id)
        return self._runner.submit("curriculum", "curriculum", self._runner.fetch_curriculum, class_id,
                                   c.get("system", ""), c.get("level", ""), c["subject"], subjects.text_language(c))

    def curriculum_items(self, class_id: str, cur_id: str) -> list[dict]:
        c = library.get_class(class_id)
        return next(x for x in c["curricula"] if x["id"] == cur_id)["items"]

    def save_curriculum_items(self, class_id: str, cur_id: str, items: list[dict]) -> dict:
        """Teacher corrected the list of competences (edit titles/codes, delete, add)."""
        c = library.get_class(class_id)
        cur = next(x for x in c["curricula"] if x["id"] == cur_id)
        from . import curriculum
        for it in items:  # new entries get their id; their kind is decided the next time the list is put in order
            it.setdefault("uid", curriculum.uid(it))
        cur["items"] = items
        cur["edited"] = True
        return self._shown_class(library.save_class(c))

    def check_quote(self, class_id: str, cur_id: str, quote: str) -> int | None:
        """Is this sentence really in the curriculum? Returns the page or None (no invented references)."""
        import json as _json
        from . import documents
        c = library.get_class(class_id)
        cur = next(x for x in c["curricula"] if x["id"] == cur_id)
        f = library.class_dir(class_id) / "curriculum" / (cur["file"] + ".pages.json")
        pages = _json.loads(vault.read_text(f)) if f.exists() else []
        return documents.find_quote(pages, quote, min_len=8)

    def pseudonym_table(self, class_id: str) -> list[dict]:
        """Pseudonym ↔ name – the link that makes anonymised marking traceable (private mode only)."""
        self._need_private()
        c = self._with_pseudonyms(library.get_class(class_id))
        return sorted(({"label": privacy.label(c["pseudonyms"][s["id"]]), "name": s["name"], "id": s["id"]}
                       for s in c["students"]), key=lambda r: r["label"])

    GRADING_V = 1  # raise when curriculum.grading_sections changes: the parts are found again

    def curriculum_grading(self, class_id: str) -> dict:
        """The assessment parts of each curriculum of the class (descriptor tables, grading scales, marking sheets,
        operators) – found once by the document's headings and remembered. {cur_id: {"sections", "doc"}}"""
        from . import curriculum
        out, changed = {}, False
        with library._lock:
            c = library.get_class(class_id)
            for cu in c.get("curricula", []):
                g = cu.get("grading")
                if not g or g.get("v") != self.GRADING_V:
                    try:
                        pages = json.loads(vault.read_text(library.class_dir(class_id) / "curriculum" / (cu["file"] + ".pages.json")))
                    except (OSError, ValueError):
                        pages = []
                    g = {"v": self.GRADING_V, "sections": curriculum.grading_sections(pages),
                         "doc": curriculum.grading_document(pages, cu.get("title", ""))}
                    cu["grading"], changed = g, True
                out[cu["id"]] = {"sections": g["sections"], "doc": g["doc"]}
            if changed:
                library.save_class(c)
        return out

    def curriculum_page(self, class_id: str, cur_id: str, page: int, width: int = 2400) -> str | None:
        """One page of a stored curriculum as a picture (data URL) – tables shown exactly as printed, sharp enough
        to zoom in on small print (#67)."""
        import base64
        import io
        from . import documents
        c = library.get_class(class_id)
        cu = next((x for x in c.get("curricula", []) if x["id"] == cur_id), None)
        if not cu:
            return None
        f = library.class_dir(class_id) / "curriculum" / cu["file"]
        ext = f.suffix.lower()
        try:
            if ext == ".pdf":
                jpeg = documents._pdf_page_png(f, int(page) - 1, scale=3)
            elif ext in (".docx", ".pptx"):
                pdf = documents._office_pdf(f)
                if not pdf:
                    return None
                try:
                    jpeg = documents._pdf_page_png(pdf, int(page) - 1, scale=3)
                finally:
                    pdf.unlink(missing_ok=True)
            else:
                jpeg = vault.read_bytes(f)
            from PIL import Image
            im = Image.open(io.BytesIO(jpeg)).convert("RGB")
            im.thumbnail((width, width * 2))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        except Exception as e:  # noqa: BLE001 – a page that cannot be shown: the text view still works
            log.warning("curriculum page %s/%s: %s", cur_id, page, e)
            return None

    def descriptor_bands(self, class_id: str) -> dict:
        """How the rows of a descriptor table are named for this class: 'B' in S1–S3, '8,0–8,9 Sehr gut' from S4."""
        c = library.get_class(class_id)
        scale = scales.for_class(c, self._settings.get("custom_scales"))
        from .syllabus_tables import BANDS
        return {b: grading.band_label(b, scale, self._lang()) for b in BANDS}

    def suggested_curriculum_tables(self, class_id: str, cur_id: str, newer: bool = False) -> list[int]:
        """The tables ticked before the teacher has chosen: the class's cycle where the syllabus has one table per cycle."""
        from . import subjects
        c = library.get_class(class_id)
        cur = next(x for x in c["curricula"] if x["id"] == cur_id)
        return subjects.suggested_tables(newer and cur.get("descriptor_tables_newer") or cur.get("descriptor_tables_found") or cur.get("descriptor_tables") or [], c.get("level", ""))

    def official_grids(self, class_id: str) -> dict:
        """The official grids with points the teacher can choose for an assignment of this class (#135): the one PenPal brings along and
        those in the class's syllabuses, read word for word once and kept. unread: a syllabus that could not be read."""
        from . import official_grids, subjects
        c = library.get_class(class_id)
        if not subjects.SUBJECTS.get(c["subject"], {}).get("language_subject"):
            return {"grids": [], "unread": []}
        own = next((b for b in subjects.template_for(c["subject"], subjects.text_language(c))["blocks"] if b.get("grid")), None)
        out = [{"key": "builtin", "title": own["name"][self._lang()], "total": sum(p["max"] for p in own["parts"]),
                "parts": own["parts"]}] if own else []
        unread, found = [], {}
        for cu in c.get("curricula") or []:
            if not str(cu.get("file", "")).lower().endswith(".pdf"):
                continue
            grids = cu.get("grids")
            if grids is None:
                try:
                    grids = official_grids.find(vault.read_bytes(library.class_dir(c["id"]) / "curriculum" / cu["file"]))
                except Exception:  # a PDF PenPal cannot take apart: the teacher is told
                    unread.append(cu.get("title", ""))
                    continue
                found[cu["id"]] = grids
            out += [{"key": f"{cu['id']}:{g['page']}", "title": g["title"], "total": g["total"], "page": g["page"],
                     "source": cu.get("title", ""), "parts": subjects.grid_parts(g)} for g in grids]
        if found:
            with library._lock:
                c = library.get_class(c["id"])
                for cu in c["curricula"]:
                    if cu["id"] in found:
                        cu["grids"] = found[cu["id"]]
                library.save_class(c)
        return {"grids": out, "unread": unread}

    def read_curriculum_tables(self, class_id: str, cur_id: str) -> dict:
        """Read the descriptor tables of a curriculum added before PenPal could (#110) – or once more."""
        from .pipeline import read_descriptor_tables
        with library._lock:
            c = library.get_class(class_id)
            cur = next(x for x in c["curricula"] if x["id"] == cur_id)
            cur.update(read_descriptor_tables(library.class_dir(class_id) / "curriculum" / cur["file"]))
            cur.pop("descriptors_kept", None)  # read anew: the teacher looks again
            cur.pop("grids", None)
            cur.pop("descriptor_tables_newer", None)
            library.save_class(c)
        return self._shown_class(c)

    def check_curriculum_tables(self, class_id: str) -> dict:
        """Tables an older PenPal read are read again (#292). The same result: nothing happens. Another one: the teacher is
        told ('newer': titles); what is confirmed stays in use until the better reading is taken over."""
        from . import syllabus_tables
        from .pipeline import read_descriptor_tables
        old = [cu for cu in library.get_class(class_id)["curricula"] if cu.get("descriptors_state") and cu.get("file")
               and str(cu["file"]).lower().endswith(".pdf") and cu.get("descriptors_reader") != syllabus_tables.READER]
        read = {cu["id"]: read_descriptor_tables(library.class_dir(class_id) / "curriculum" / cu["file"]) for cu in old}  # takes seconds: no lock
        newer = []
        with library._lock:
            c = library.get_class(class_id)
            for cur in c["curricula"]:
                got = read.get(cur["id"])
                if not got or got["descriptors_state"] == "error" or cur.get("descriptors_reader") == syllabus_tables.READER:
                    continue
                cur["descriptors_reader"] = syllabus_tables.READER
                tables = got["descriptor_tables"]
                if not tables or tables == (cur.get("descriptor_tables_found") or cur.get("descriptor_tables")):
                    continue
                newer.append(cur.get("title", ""))
                if cur["descriptors_state"] in ("confirmed", "rejected"):  # the teacher has decided: she compares first
                    cur["descriptor_tables_newer"] = tables
                else:
                    cur.update(got)
                    cur.pop("descriptors_kept", None)
            if read:
                library.save_class(c)
        return {"newer": newer}

    def keep_curriculum_tables(self, class_id: str, cur_id: str) -> dict:
        """The teacher stays with the tables confirmed before, the better reading is dropped (#292)."""
        with library._lock:
            c = library.get_class(class_id)
            next(x for x in c["curricula"] if x["id"] == cur_id).pop("descriptor_tables_newer", None)
            library.save_class(c)
        return self._shown_class(c)

    def confirm_curriculum_tables(self, class_id: str, cur_id: str, keep: list[int], newer: bool = False) -> dict:
        """The teacher has looked at the tables found and keeps these (by position): from now on they count (#110).
        An empty choice means: none of them – the state says so, nothing is used. newer: of the better reading (#292)."""
        with library._lock:
            c = library.get_class(class_id)
            cur = next(x for x in c["curricula"] if x["id"] == cur_id)
            # every table found stays (descriptor_tables_found): a choice can be changed later (#110)
            if newer and cur.get("descriptor_tables_newer"):
                cur["descriptor_tables_found"] = cur.pop("descriptor_tables_newer")
            found = cur.setdefault("descriptor_tables_found", cur.get("descriptor_tables") or [])
            cur["descriptors_kept"] = sorted(i for i in set(keep) if 0 <= i < len(found))
            cur["descriptor_tables"] = [found[i] for i in cur["descriptors_kept"]]
            cur["descriptors_state"] = "confirmed" if cur["descriptor_tables"] else "rejected"
            library.save_class(c)
        return self._shown_class(c)

    def remove_curriculum(self, class_id: str, cur_id: str) -> dict:
        c = library.get_class(class_id)
        c["curricula"] = [x for x in c["curricula"] if x["id"] != cur_id]
        return self._shown_class(library.save_class(c))

    # ================================================================= assignments

    def create_assignment(self, class_id: str, title: str, date: str) -> dict:
        c = library.get_class(class_id)
        tpl = subjects.with_class_criteria(subjects.template_for(c["subject"], subjects.text_language(c)), c)
        return library.create_assignment(class_id, title.strip() or "Assignment", date, tpl)

    def _assess_speed(self) -> tuple[str | None, float | None]:
        """The assessing model and the seconds one step takes it on this computer (None = not measured yet)."""
        model = config.effective_models(self._settings)["assess"][0]
        return model, (self._settings.get("assess_step_secs") or {}).get(model)

    def get_assignment(self, assignment_id: str) -> dict:
        with library._lock:  # a template update must not overwrite what the background saves at that moment
            a = library.get_assignment(assignment_id)
            c = library.get_class(a["class_id"])
            # the bin empties itself: what was deleted more than TRASH_DAYS days ago goes for good
            if subjects.sync_template(a["template"], c["subject"]) | library.purge_trash(a) | library.heal_empty(a):
                library.save_assignment(a)
        listed = {s["id"] for s in c["students"]}  # work left behind by removed pupils stays saved, but counts nowhere
        a["submissions"] = {k: v for k, v in a["submissions"].items() if k in listed}
        for sub in a["submissions"].values():
            sub.pop("session", None)  # fetched on its own, for the submission that is open
        scale = scales.for_class(c, self._settings.get("custom_scales"), a)
        a["pass_mark"] = scales.offers_pass_mark(scale)
        a["language_labels"] = grading.language_labels(scale)  # language in the class's own grades (#44)
        a["language_range"] = grading.language_input(scale)  # … or in its numbers (#236)
        lang = self._lang()
        a["results"] = {sid: grading.shown_result(a, sub, scale, lang) for sid, sub in a["submissions"].items()}
        a["progress"] = library.progress(a)
        from . import assess
        # rough seconds for assessing each work, with the teacher's changes kept or everything anew (#165, #198)
        model, step = self._assess_speed()

        def secs(chosen=None):
            read = {sid: s for sid, s in a["submissions"].items() if s.get("transcript")}
            each = plan.seconds_each({(sid, k): plan.requests(language.for_ai(a, s), s, keep=k == "keep", model=model, chosen=chosen)
                                      for sid, s in read.items() for k in ("keep", "new")}, step)
            return {sid: {k: each[sid, k] for k in ("keep", "new")} for sid in read}
        a["assess_secs"] = secs()
        a["assess_thinking"] = plan.offer(model, step, secs)  # how much the AI thinks: each choice with its time (#217)
        a["opinion"] = opinion.view(a)  # where the second opinion differs (#168)
        for sub in a["submissions"].values():
            sub.pop("opinion", None)
        a["labels"] = edits.labels(a)  # the window's edits tell a renamed task from a new one by its key
        from .export import sheet_layout
        a["sheet_layout"] = sheet_layout(a["template"])
        parts_by_id = {p["id"]: p for b in a["template"].get("blocks") or [] if b["kind"] == "parts" for p in b["parts"]}
        for f in (a.get("consistency") or {}).get("flags") or []:  # the preview of each decision, from the core (#186)
            consistency.as_now(f, a)
            part = parts_by_id.get(f.get("part")) if f.get("closed") != "gone" else None
            f["preview"] = {x["sid"]: {st: assess.points_if(part, r, f["expectation"], st) for st in ("full", "partial", "missing")}
                            for x in (f.get("a") or {}, f.get("b") or {}) if x.get("sid") and part
                            and (r := ((a["submissions"].get(x["sid"]) or {}).get("assessment") or {}).get("parts", {}).get(f["part"]))
                            and r.get("checks")}
        a["edited"] = {sid: e for sid, s in a["submissions"].items() if (e := edits.of(s))}  # what the teacher changed (#190)
        a["criteria_changed"] = {sid: assess.stale_parts(a["template"], s["assessment"]) | {"confirmed": bool(s.get("confirmed"))}
                                 for sid, s in a["submissions"].items() if s.get("assessment")}
        a["criteria_changed"] = {k: v for k, v in a["criteria_changed"].items() if v["all"] or v["parts"] or v["points"]}
        # which parts are assessed with the photos of the pages (something drawn, labelled, filled in) – shown in setup
        a["photo_parts"] = [p["id"] for p in library.parts(a["template"]) if assess.part_needs_photo(p)] if a["template"].get("blocks") else []
        a["reread"] = {k: len(v) for k, v in self._rereadable(a).items() if k != "typed"}  # how many pages 'read again' would read (#214)
        # the text was corrected after it was assessed: the assessment still rests on the older text
        a["text_changed"] = [sid for sid, s in a["submissions"].items()
                             if (s.get("assessment") or {}).get("text_hash")
                             and s["assessment"]["text_hash"] != library.text_hash(s.get("transcript", ""))]
        c = self._with_pseudonyms(c)
        a["scale"] = scale
        if not self._session.names_visible():
            shown = privacy.public_assignment(a, c)
            shown["title"] = privacy.mask_text(shown["title"], self._all_name_parts())
            self._remember_assignment(a, shown)
            a, c = shown, privacy.public_class(c)
        else:
            self._remember_assignment(a, a)
        a["class"] = c | {"text_language_eff": subjects.text_language(c)}
        a["sheet_lang"] = subjects.feedback_language(a["template"], c)
        return a

    def update_assignment(self, assignment_id: str, fields: dict) -> dict:
        """fields may carry "template_base": the template as the window had it before the edit – then only the
        teacher's changes are applied, and what PenPal changed meanwhile in the background stays. A task keeps
        its "key" when the teacher changes its id (its label): its assessments follow (edits.settle)."""
        a = library.get_assignment(assignment_id)
        base = fields.pop("template_base", None)
        parts = privacy._name_parts(library.get_class(a["class_id"]))
        for k in self.MASKED_FIELDS:
            if k in fields:
                fields[k] = self._names_back({k: fields[k]}, {k: a.get(k)}, parts,
                                             ("assignment", assignment_id) if k != "title" else None)[k]  # (undo brings back the others)
        if "template" in fields:
            edits.settle(a)  # before the change: the assessments then follow from here (save_assignment)
            library.give_keys(fields["template"], a["labels"])
            if base is not None:
                fields["template"] = library.merge3(library.give_keys(base, a["labels"]), fields["template"], a["template"])
            edits.touch_tasks(a, fields["template"])
        if fields.get("title", a["title"]) != a["title"]:
            a.pop("title_auto", None)  # the teacher's own title: quick marking no longer replaces it (#244)
        for k in ("title", "date", "template", "curriculum_refs", "refs_dismissed", "grade_suggestion", "consistency", "scheme_draft"):
            if k in fields:
                a[k] = fields[k]
        if "template" in fields:
            a["template_saved_at"] = time.time()
        library.save_assignment(a)
        if "template" in fields and self._runner.stale_assessments(a):  # criteria changed after assessing
            self._runner.submit("refresh", "refresh", self._runner.refresh_assessments, assignment_id, background=True)
        return self.get_assignment(assignment_id)

    def export_sheet(self, assignment_id: str, student_id: str, fmt: str = "docx") -> dict:
        """One pupil's feedback sheet as Word or PDF, opened right away: {"file"}. No PDF: {"says", "p"}, what the
        teacher is told – also kept as a notice here, where the name is known."""
        self._need_private()
        from . import export
        a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        st = next(s for s in cls["students"] if s["id"] == student_id)
        scale = scales.for_class(cls, self._settings.get("custom_scales"), a)
        out = library.out_dir("results", assignment_id)
        f = export.feedback_doc(library.unique_path(out / f"{library._slug(st['name'])} – Feedback.docx"), cls, a, st,
                                a["submissions"][student_id],
                                scale, subjects.feedback_language(a["template"], cls))
        if fmt == "pdf":
            f = export.to_pdf(f)
            if not f:
                key, p = ("sf_pdf_missing", {"names": st["name"]}) if export.office() else ("sf_no_pdf", {})
                self.add_notice(key, p, assignment_id)
                return {"says": key, "p": p}
        self.open_path(str(f))
        return {"file": str(f)}

    def reassess_parts(self, assignment_id: str, student_id: str, parts: list[str]) -> str:
        """The teacher asks for a fresh proposal for parts whose criteria changed (their own edits there are replaced)."""
        if not self.has_guidance(library.get_assignment(assignment_id)):
            return None
        keys = edits.labels(library.get_assignment(assignment_id))
        return self._runner.submit("assess", "assess", self._runner.assess_students, assignment_id, [student_id],
                                   {student_id: [keys[p] for p in parts if p in keys]})

    def add_guidance(self, assignment_id: str, paths: list[str]) -> str | None:
        """Scanned or uploaded notes of the teacher → read and added to the guidance text."""
        return self._runner.submit("guidance", "guidance", self._runner.read_guidance, assignment_id, list(paths)) if paths else None

    def set_first_impression(self, assignment_id: str, student_id: str, grade: str | None, note: str) -> dict:
        """The teacher's own first judgement of a pupil, before PenPal's proposal is shown. A grade given here
        is the starting point for the final grade; PenPal then explains where its checklist differs."""
        grade = (str(grade).strip() if grade is not None else "") or None
        note = (note or "").strip()
        a = library.get_assignment(assignment_id)
        scale = scales.for_class(library.get_class(a["class_id"]), self._settings.get("custom_scales"), a)
        grade = grading.normalise_label(grade, scale)  # same spelling as PenPal's own result (7 → 07 NP, 7,5 → 7.5)
        sub = library.submission(a, student_id)
        old = sub.get("teacher_first") or {}
        note = self._names_back(note, old.get("note") or "", privacy._name_parts(library.get_class(a["class_id"])))
        if not grade and not note:
            return self.get_assignment(assignment_id)  # something has to be said – the hurdle is the point
        new = {"grade": grade, "note": note, "at": time.time()}
        if sub.get("final_override") in (None, old.get("grade")):  # the teacher's grade stays theirs
            sub["final_override"] = grade
            sub.pop("override_unchecked", None)  # a grade the teacher gives is the teacher's check (#151)
        sub["teacher_first"] = new
        library.save_assignment(a)
        if sub.get("assessment") and [grade, note] != (sub["assessment"].get("deviation") or {}).get("for"):
            self._runner.submit("deviation", "deviation", self._runner.explain_deviation, assignment_id, student_id,
                                unique=True)
        return self.get_assignment(assignment_id)

    def explain_deviation(self, assignment_id: str, student_id: str) -> str | None:
        """Compare again (e.g. after the teacher changed points, or a comparison was stopped)."""
        return self._runner.submit("deviation", "deviation", self._runner.explain_deviation, assignment_id, student_id,
                                   unique=True)

    def system_load(self) -> dict:
        """The top-bar meter: processor, memory, graphics card and what the AI holds right now (every few seconds)."""
        return hardware.live_load(ollama.loaded(timeout=1.5))

    def trace_live(self, on: bool) -> bool:
        """The live view is open: the model's answers are sent piece by piece while they are written."""
        ollama.set_live(on)
        return True

    def mark_opened(self, assignment_id: str) -> bool:
        """The teacher opened this assignment – the start screen offers it under 'Continue'."""
        a = library.get_assignment(assignment_id)
        a["opened_at"] = time.time()
        library.save_assignment(a)
        return True

    def delete_assignment(self, assignment_id: str) -> bool:
        self._need_private()  # like deleting a class: not possible while pupils may be watching
        library.delete_assignment(assignment_id)
        return True

    # ----------------------------------------------------------------- pages

    def page_image(self, assignment_id: str, page_id: str, size: int = 360) -> str:
        from . import photos
        _, path, _ = photos.resolve({"kind": "page", "aid": assignment_id, "pid": page_id})  # improved scan if chosen
        if not path.exists():  # photo deleted for data economy: grey placeholder
            img = Image.new("RGB", (300, 400), (232, 232, 232))
            buf = io.BytesIO()
            img.save(buf, "JPEG")
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        img = vault.open_image(path).convert("RGB")
        img.thumbnail((size, size * 2))
        if not self._session.names_visible():  # names hidden: covered here, not only blurred by the window
            a = library.get_assignment(assignment_id)
            page = next((p for p in a["pages"] if p["id"] == page_id), {})
            privacy.cover_shown(img, page, privacy._name_parts(library.get_class(a["class_id"])))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    def add_photos(self, assignment_id: str, paths: list[str], student_id: str | None = None,
                   assign: dict | None = None) -> str:
        """student_id: the files were dropped on this pupil – their pages are the pupil's, as if the teacher had
        assigned them (sorting leaves them there). assign = {file: pupil}: chosen file by file in the upload dialog."""
        assign = {str(k): v for k, v in (assign or {}).items() if v} or None
        if self._runner.fast_reader():  # Mac: photos in and read by Apple next to the AI, the AI's part queued after
            return self._runner.submit("photos", "photos", self._runner.import_fast, assignment_id, paths, student_id, assign, lane="fast")
        return self._runner.submit("photos", "photos", self._runner.import_photos, assignment_id, paths, student_id, assign)

    def upload_preview(self, assignment_id: str, paths: list[str]) -> list[dict]:
        """The files about to be taken over, in the order they will come – each with the pupil its file name points
        to (if any), so the teacher can assign them right at the upload. No AI, nothing is stored yet."""
        from . import typed
        from .assess import match_student
        a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        hide = None if self._session.names_visible() else privacy._name_parts(cls)
        out = []
        for f in map(Path, self._work_files(paths)):
            ext = f.suffix.lower()
            sid, conf = match_student(typed.name_hint(f), cls["students"])
            out.append({"path": str(f), "name": privacy.mask_filename(f.name, hide) if hide else f.name,
                        "kind": "photo" if ext in IMAGE_TYPES else "pdf" if ext == ".pdf" else "doc",
                        "guess": sid if sid and conf >= 0.6 else None})
        return out

    def file_thumb(self, path: str, size: int = 150) -> str | None:
        """A small picture of a photo that is about to be taken over (upload dialog) – to tell 'IMG_0412.jpg' from
        'IMG_0413.jpg'. Photos only; not in public mode (the pupil's name is usually on the sheet)."""
        from . import photos
        p = Path(path)
        if not self._session.names_visible() or p.suffix.lower() not in IMAGE_TYPES or not p.is_file():
            return None
        try:
            from PIL import ImageOps
            with Image.open(p) as im:
                img = ImageOps.exif_transpose(im).convert("RGB")
            img.thumbnail((size, size * 2))
            return photos.to_data_url(img, 70)
        except Exception as e:  # noqa: BLE001 – a picture PIL cannot open (HEIC without the add-on): no preview
            log.info("no preview for %s: %s", p.name, e)
            return None

    def assign_page(self, assignment_id: str, page_id: str, student_id: str | None) -> dict:
        a = library.get_assignment(assignment_id)
        p = next(p for p in a["pages"] if p["id"] == page_id)
        # taken off a pupil: sorting must not give it back – it stays off until the teacher assigns it (#233)
        off = not student_id and bool(p.get("student_id") or p.get("taken_off"))
        p.update(student_id=student_id or None, sorted_by="teacher" if student_id else None, taken_off=off)
        p.pop("pos", None), p.pop("pos_by", None)  # its place in the old pupil's order does not count for the new one
        if student_id or p.get("typed"):  # same handwriting group follows; a typed page: its whole file
            from .handwriting import propagate
            propagate(a["pages"], page_id, student_id)
        pageorder.apply(a["pages"])  # the pupil's pages in reading order again (page numbers, tasks – no AI)
        self._runner._rebuild_transcripts(a)
        library.save_assignment(a)
        return self.get_assignment(assignment_id)

    def move_page(self, assignment_id: str, page_id: str, delta: int) -> dict:
        """Page earlier (-1) or later (+1) in the pupil's work – the teacher's order, kept from then on. The text is put
        together in the new order (unless the whole text was typed in as free text)."""
        with library._lock:
            a = library.get_assignment(assignment_id)
            if pageorder.move(a["pages"], page_id, int(delta)):
                sid = next(p["student_id"] for p in a["pages"] if p["id"] == page_id)
                sub = library.submission(a, sid)
                if not sub.get("free_text"):
                    ids = [p["id"] for p in sorted(a["pages"], key=pageorder.key) if p.get("student_id") == sid]
                    sub["pages"] = ids
                    by = {p["id"]: p for p in a["pages"]}
                    sub["transcript"] = "\n\n".join(by[i].get("text", "") for i in ids if by[i].get("text"))
                self._runner._rebuild_transcripts(a)
                library.save_assignment(a)
        return self.get_assignment(assignment_id)

    def delete_page(self, assignment_id: str, page_id: str) -> dict:
        """Into the bin (kept TRASH_DAYS days, restore_trash brings it back) – and gone everywhere else at once."""
        from . import learning
        from .handwriting import doc_key
        with library.editing(assignment_id) as a:
            src = next(p for p in a["pages"] if p["id"] == page_id)
            k = doc_key(src)  # a typed file goes as a whole – it is shown as one document
            library.trash_pages(a, [p["id"] for p in a["pages"] if p["id"] == page_id or (k and doc_key(p) == k)])
            self._runner._rebuild_transcripts(a)
        learning.follow_all(a, library.get_class(a["class_id"]))
        return self.get_assignment(assignment_id)

    def restore_trash(self, assignment_id: str, entry_id: str) -> dict:
        from . import learning
        with library.editing(assignment_id) as a:
            if library.restore_pages(a, entry_id):
                pageorder.apply(a["pages"])
                self._runner._rebuild_transcripts(a)
        learning.follow_all(a, library.get_class(a["class_id"]))
        return self.get_assignment(assignment_id)

    def reread_page(self, assignment_id: str, page_id: str) -> str:
        a = library.get_assignment(assignment_id)
        page = next(p for p in a["pages"] if p["id"] == page_id)
        settled = library.settled(a["submissions"].get(page.get("student_id")) or {})
        seen = {page_id: [library.text_hash(page.get("text", "")), settled, True]}  # changed after this click: stays (#234)
        return self._runner.submit("read", "read", self._runner.transcribe_pages, assignment_id, [page_id], True, seen)

    @staticmethod
    def _rereadable(a: dict) -> dict[str, list[str]]:
        """The handwritten pages that can be read again (#214): 'open', and 'checked' where the teacher checked the text or
        confirmed the assessment. Never: typed files and texts the teacher typed in, as a whole or into one page ('typed')."""
        out = {"open": [], "checked": [], "typed": []}
        for p in a["pages"]:
            sub = a["submissions"].get(p.get("student_id")) or {}
            if not p.get("typed") and not sub.get("free_text"):
                out["typed" if p.get("read_by") == "teacher" else "checked" if library.settled(sub) else "open"].append(p["id"])
        return out

    def reread_all(self, assignment_id: str, include_checked: bool = False) -> dict:
        """Read the whole class again, e.g. with another AI model (#214). A saved state is taken before (class → saved
        states); assessments stay and are shown as made for the older text where it changed. What the teacher checks or
        corrects after this click stays – the job compares with the texts as they are now."""
        a = library.get_assignment(assignment_id)
        pages = self._rereadable(a)
        ids = pages["open"] + (pages["checked"] if include_checked else [])
        seen = {p["id"]: [library.text_hash(p.get("text", "")), p["id"] in pages["checked"]] for p in a["pages"] if p["id"] in ids}
        if not ids:
            return {"ok": False, "n": 0}
        library.snapshot("before-update")
        seen |= {pid: ["", False] for pid in pages["typed"]}  # never replaced – the job tells the teacher how many (#234)
        job = self._runner.submit("read", "read", self._runner.transcribe_pages, assignment_id, ids + pages["typed"], True, seen)
        return {"ok": bool(job), "n": len(ids)}

    # ----------------------------------------------------------------- texts

    def save_lines(self, assignment_id: str, page_id: str, lines: list[dict]) -> dict:
        """Teacher corrected lines of a page (side-by-side view)."""
        from .transcribe import lines_to_text
        a = library.get_assignment(assignment_id)
        page = next(p for p in a["pages"] if p["id"] == page_id)
        parts = privacy._name_parts(library.get_class(a["class_id"]))
        lines = self._names_back(_plain_lines({"lines": lines})["lines"], page.get("lines") or [], parts)
        page["lines"] = lines
        page["text"] = lines_to_text(lines)
        if page.get("student_id"):
            sub = library.submission(a, page["student_id"])
            sub["free_text"] = False
            sub["transcript"] = "\n\n".join(
                p.get("text", "") for p in sorted(a["pages"], key=pageorder.key)
                if p.get("student_id") == page["student_id"] and p.get("text"))
            if sub["transcript_status"] == "none":
                sub["transcript_status"] = "auto"
        library.save_assignment(a)
        return self.get_assignment(assignment_id)

    def restore_page(self, assignment_id: str, page_id: str, state: dict) -> dict:
        """Undo/redo while checking: put a page back to an earlier state (lines, text, pen, reading fixes, checked)."""
        from .transcribe import lines_to_text
        a = library.get_assignment(assignment_id)
        page = next(p for p in a["pages"] if p["id"] == page_id)
        state = state | self._page_names_back(page, state, assignment_id, privacy._name_parts(library.get_class(a["class_id"])))
        if "lines" in state:
            page["lines"] = state["lines"]
        page["text"] = lines_to_text(state["lines"]) if state.get("lines") else state.get("text", page.get("text", ""))
        for k in ("ink", "context_fixes"):
            if k in state:
                page[k] = state[k]
        if page.get("student_id"):
            sub = library.submission(a, page["student_id"])
            sub["transcript_status"] = "auto"
            sub["stale"] = True
            self._runner._rebuild_transcripts(a)
            if state.get("checked"):
                sub["transcript_status"] = "checked"
        library.save_assignment(a)
        return self.get_assignment(assignment_id)

    def _page_names_back(self, page: dict, step: dict, assignment_id: str, parts: list[str]) -> dict:
        """The texts of an undo step of the text check, with the names – raises privacy.MaskUnmatched."""
        texts = _plain_lines({k: step[k] for k in self.PAGE_KEYS if k in step and not (k == "text" and step.get("lines"))})
        out = self._names_back(texts, {k: page.get(k) for k in self.PAGE_KEYS}, parts, ("page", assignment_id, page["id"]))
        return out | {"text": transcribe.lines_to_text(out["lines"])} if out.get("lines") else out  # the text follows the lines

    @staticmethod
    def _read_history(f) -> dict:
        try:
            return json.loads(vault.read_text(f)) if f.exists() else {"undo": [], "redo": []}
        except ValueError:
            return {"undo": [], "redo": []}

    def get_history(self, assignment_id: str) -> dict:
        """Undo/redo steps of the text check – kept with the assignment, so work can be picked up later."""
        f = library.assignment_dir(assignment_id) / "history.json"
        hist = self._read_history(f)
        if self._session.names_visible():
            return hist
        shown = privacy.mask_all(hist, privacy._name_parts(library.get_class(library.get_assignment(assignment_id)["class_id"])))
        for k in ("undo", "redo"):
            for step, sh in zip(hist.get(k, []), shown.get(k, [])):
                if step.get("pid") and not privacy.has_mask(step):  # (steps from before #241 may hold ▇▇▇ for a name)
                    self._remember_shown(("page", assignment_id, step["pid"]), {x: step.get(x) for x in self.PAGE_KEYS},
                                         _plain_lines({x: sh.get(x) for x in self.PAGE_KEYS}))
        return shown

    def save_history(self, assignment_id: str, hist: dict) -> bool:
        """The window sends steps back as it holds them, with ▇▇▇ for names that were hidden (#60): the names go in here.
        Where that is not possible the step stays as it came – undoing it asks again (restore_page)."""
        f = library.assignment_dir(assignment_id) / "history.json"
        out = {k: hist.get(k, [])[-80:] for k in ("undo", "redo")}
        if privacy.has_mask(out):
            a = library.get_assignment(assignment_id)
            parts, stored = privacy._name_parts(library.get_class(a["class_id"])), self._read_history(f)

            def key(s):   # as in _page_names_back: the text follows the lines, the window's own marks do not count
                return json.dumps({k: v for k, v in _plain_lines(s).items() if k != "text" or not s.get("lines")}, sort_keys=True, ensure_ascii=False)
            originals: dict[str, list] = {}
            for s in stored.get("undo", []) + stored.get("redo", []):
                same = originals.setdefault(key(privacy.mask_all(s, parts)), [])
                if s not in same:
                    same.append(s)
            pages = {p["id"]: p for p in a["pages"]}

            def back(step):
                if not privacy.has_mask(step):
                    return step
                if len(same := originals.get(key(step), [])) == 1:  # a stored step, as it was shown
                    return same[0]
                try:
                    return step | self._page_names_back(pages[step["pid"]], step, assignment_id, parts)
                except (privacy.MaskUnmatched, KeyError):  # no clear name, or the page was deleted
                    return step
            out = {k: [back(s) for s in v] for k, v in out.items()}
        vault.write_text(f, json.dumps(out, ensure_ascii=False))
        return True

    def reread_line(self, assignment_id: str, page_id: str, index: int) -> str:
        """Read just one line again – from the frame the teacher adjusted."""
        page = next(p for p in library.get_assignment(assignment_id)["pages"] if p["id"] == page_id)
        line = page["lines"][int(index)]
        return self._runner.submit("read", "read", self._runner.read_line, assignment_id, page_id, int(index),
                                   [library.text_hash(line["text"]), line["box"]])

    def save_ink(self, assignment_id: str, page_id: str, strokes: list[dict]) -> bool:
        """Pen annotations on a page photo (stored as vectors, 0..1 coordinates)."""
        a = library.get_assignment(assignment_id)
        next(p for p in a["pages"] if p["id"] == page_id)["ink"] = strokes
        library.save_assignment(a)
        return True

    def set_checked(self, assignment_id: str, student_id: str, checked: bool) -> dict:
        a = library.get_assignment(assignment_id)
        sub = library.submission(a, student_id)
        sub["transcript_status"] = "checked" if checked else ("auto" if sub["transcript"] else "none")
        library.save_assignment(a)
        if checked:
            # Handschrift-Turbo learns from the corrected texts in the background: as soon as all texts of this
            # assignment are confirmed (the corrected set is complete) – or, on the way, after many new lines
            done = all(s.get("transcript_status") == "checked" for s in a["submissions"].values()
                       if s.get("pages") and s.get("transcript"))
            self._runner.start_turbo_training(every=pipeline.TURBO_TRAIN_CLASS if done else pipeline.TURBO_TRAIN_EVERY)
            # (party learns on the graphics card when the AI has been idle for a few minutes – see keep_ai_warm)
        return self.get_assignment(assignment_id)

    def turbo_state(self) -> dict:
        """Handschrift-Turbo for the settings and the setup: installed? in use? how trained?"""
        s = config.load()
        d = readers.turbo_dir()
        lines = len(self._runner.turbo_lines()) if d else 0
        return {"installed": bool(d), "dir": str(d) if d else None, "use": s.get("turbo_use", True),
                "accuracy": s.get("turbo_accuracy"), "trained_lines": s.get("turbo_trained_lines") or 0,
                "lines": lines, "every": pipeline.TURBO_TRAIN_EVERY,
                "training": bool(self._runner.turbo_thread and self._runner.turbo_thread.is_alive()),
                "apple": readers.apple_available(),
                "party": bool(d and readers.party_model()), "engine": s.get("turbo_engine", "fast"),
                # Grafikkarten-Lernpaket: party reads along on the graphics card ('Maybe overlooked?') and learns
                "gpu": readers.turbo_gpu() if d else None, "second": bool(d and readers.second_reader()),
                "can_learn": bool(d and readers.gpu_can_learn()),
                "party_learn": s.get("party_learn", True), "party_accuracy": s.get("party_accuracy"),
                "party_trained_lines": s.get("party_trained_lines") or 0, "party_every": pipeline.PARTY_LEARN_EVERY,
                "party_learning": (self._runner.busy() or {}).get("kind") == "party",
                # measured on the teacher's confirmed pages: which reader reads better – the better one checks
                "scores": self._runner.reader_scores(), "min_pages": readers.MIN_PAGES}

    def turbo_install(self, folder: str) -> dict:
        """The add-on folder (from the USB stick or a download) – checked and remembered."""
        from pathlib import Path as P
        if not (P(folder) / readers.TURBO_EXE).is_file():
            return {"ok": False, "key": "tb_not_found"}
        config.update(turbo_dir=folder, turbo_use=True)
        try:
            ok = readers.turbo.ask({"cmd": "ping"}).get("ok")
        except Exception:  # noqa: BLE001
            ok = False
        return {"ok": bool(ok), "key": None if ok else "tb_no_start", "state": self.turbo_state()}

    def write_feedback_blocks(self, assignment_id: str) -> str | None:
        """Fill in the building blocks added to the sheet for all pupils already assessed."""
        return self._runner.submit("blocks", "blocks", self._runner.write_feedback_blocks, assignment_id)

    # ----------------------------------------------------------------- feedback from testers

    def tf_notes(self) -> list[dict]:
        from . import testfeedback
        return testfeedback.notes()

    def tf_add(self, note: dict) -> list[dict]:
        """One note while testing; a screenshot chosen with it is copied next to the notes."""
        from . import testfeedback
        img = note.get("image")
        if img and Path(img).is_file():
            dest = library.unique_path(testfeedback._file().parent / Path(img).name)
            vault.copy_in(img, dest)  # encrypted like everything else when switched on
            note = dict(note, image=str(dest))
        return testfeedback.add(note)

    def tf_delete(self, note_id: str) -> list[dict]:
        from . import testfeedback
        return testfeedback.delete(note_id)

    def tf_pick_image(self) -> str | None:
        import webview
        res = self._file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                                file_types=("Pictures (*.png;*.jpg;*.jpeg;*.webp)", "All files (*.*)"))
        return str(res[0]) if res else None

    def tf_report(self) -> str:
        """The report as a Word file in the output folder, opened right away – names hidden throughout."""
        from . import testfeedback
        hw = self._hw or hardware.detect()
        models = {role: name for role, (name, _k) in config.effective_models(self._settings).items()}
        out = testfeedback.report(library.out_dir("Rueckmeldung"), self._lang(), hw, models)
        self.open_path(str(out.parent))
        return str(out)

    def tf_mail(self) -> dict:
        """The report, then the tester's mail program with the feedback address – they attach it and send it (#17)."""
        import webbrowser
        from . import testfeedback
        out = Path(self.tf_report())
        opened = webbrowser.open(testfeedback.mail_link(out.name, self._lang()))  # False: no mail program found
        return {"file": out.name, "mail": testfeedback.FEEDBACK_MAIL, "opened": bool(opened)}

    def turbo_train_now(self) -> bool:
        return self._runner.start_turbo_training(force=True)

    def party_learn_now(self) -> str | None:
        """The teacher pressed 'Learn now': party learns on the graphics card as a normal job (shown in the queue)."""
        return self._runner.start_party_learning(force=True)

    def second_read(self, assignment_id: str, student_id: str) -> str | None:
        """'Maybe overlooked?': party reads this pupil's pages once more – differences become suggestions."""
        return self._runner.submit("second", "second", self._runner.second_read, assignment_id, student_id)

    def toggle_fullscreen(self) -> bool:
        if self._window:
            self._window.toggle_fullscreen()
        return True

    def save_transcript(self, assignment_id: str, student_id: str, text: str, checked: bool) -> dict:
        self._need_private()
        a = library.get_assignment(assignment_id)
        sub = library.submission(a, student_id)
        sub["transcript"] = text
        sub["free_text"] = True  # edited as one text: line view no longer matches
        sub["transcript_status"] = "checked" if checked else ("auto" if text.strip() else "none")
        library.save_assignment(a)
        if checked:
            self._runner.start_turbo_training()
        return self.get_assignment(assignment_id)

    # ----------------------------------------------------------------- materials & curriculum

    def add_material(self, assignment_id: str, path) -> str:
        """Marking scheme from one or several files (read together, as one scheme)."""
        paths = path if isinstance(path, list) else [path]
        return self._runner.submit("material", "material", self._runner.read_material, assignment_id, paths)

    def add_task_sheet(self, assignment_id: str, path) -> str:
        """The test itself (task sheet): tasks and points are read from it – expectations stay as they are."""
        paths = path if isinstance(path, list) else [path]
        return self._runner.submit("material", "material", self._runner.read_material, assignment_id, paths, "tasks")

    def material_text(self, assignment_id: str, index: int) -> str:
        a = library.get_assignment(assignment_id)
        f = library.assignment_dir(assignment_id) / "material" / (a["materials"][index]["file"] + ".txt")
        return vault.read_text(f) if f.exists() else ""

    def reread_material(self, assignment_id: str, index: int, text: str) -> str:
        return self._runner.submit("material", "material", self._runner.understand_material, assignment_id, index, text)

    def draft_scheme(self, assignment_id: str, overwrite: bool = False) -> str:
        return self._runner.submit("scheme", "scheme", self._runner.draft_scheme, assignment_id, overwrite)

    def add_content(self, assignment_id: str, path) -> str | None:
        """Task material – one or several files, each kept as its own document."""
        tid = None
        for p in (path if isinstance(path, list) else [path]):
            tid = self._runner.submit("material", "material", self._runner.read_content, assignment_id, p)
        return tid

    def content_text(self, assignment_id: str, index: int) -> str:
        a = library.get_assignment(assignment_id)
        f = library.assignment_dir(assignment_id) / "content" / (a["content_docs"][index]["file"] + ".txt")
        return vault.read_text(f) if f.exists() else ""

    def save_content_text(self, assignment_id: str, index: int, text: str) -> bool:
        a = library.get_assignment(assignment_id)
        f = library.assignment_dir(assignment_id) / "content" / (a["content_docs"][index]["file"] + ".txt")
        vault.write_text(f, text)
        a["content_docs"][index]["chars"] = len(text)
        library.save_assignment(a)
        return True

    def remove_content(self, assignment_id: str, index: int) -> dict:
        a = library.get_assignment(assignment_id)
        a.get("content_docs", []).pop(index)
        library.save_assignment(a)
        return self.get_assignment(assignment_id)

    def add_curriculum(self, class_id: str, path: str, title: str) -> str:
        return self._runner.submit("curriculum", "curriculum", self._runner.add_curriculum, class_id, path, title)

    def organise_curriculum(self, class_id: str, cur_id: str) -> str | None:
        return self._runner.submit("curriculum", "curriculum", self._runner.organise_curriculum, class_id, cur_id, unique=True)

    def reindex_curriculum(self, class_id: str, cur_id: str) -> str:
        return self._runner.submit("curriculum", "curriculum", self._runner.reindex_curriculum, class_id, cur_id)

    # ================================================================= chat with the AI (one per submission, one per assignment)

    def session_events(self, assignment_id: str, student_id: str) -> list[dict]:
        """What happened to this submission, oldest first (ADR 0017)."""
        sub = library.get_assignment(assignment_id)["submissions"].get(student_id) or {}
        events = (sub.get("session") or {}).get("events") or []
        return events if self._session.names_visible() else privacy.mask_all(events, self._all_name_parts())

    def chat_history(self, assignment_id: str, student_id: str = "") -> list[dict]:
        """The conversation about the open submission, else the one about the assignment."""
        a = library.get_assignment(assignment_id)
        chat = session.conversation(a, student_id)
        cls = library.get_class(a["class_id"])
        if numbers := privacy.anonymous_numbers(a):  # also with names visible: marking anonymously means no names (#243)
            return privacy.anonymous_all(chat, cls, numbers)
        if self._session.names_visible():  # names visible: the model's pseudonyms (S-07) shown as the pupils' names
            return [dict(m, content=privacy.from_pseudonyms(m.get("content", ""), cls)) if m.get("role") == "assistant" else m
                    for m in chat]
        # names hidden: everywhere in an entry – also the pupil a tool looked up and a change's before/after
        return privacy.mask_all(chat, privacy._name_parts(cls))

    def chat_clear(self, assignment_id: str, student_id: str = "") -> bool:
        a = library.get_assignment(assignment_id)
        session.clear(a, student_id)
        library.save_assignment(a)
        return True

    def chat_send(self, assignment_id: str, text: str, tab: str = "", student_id: str = "") -> bool:
        """Answer in a thread of its own (not in the work queue – a question must not wait for a class set of photos)."""
        if not text.strip() or getattr(self, "_chatting", False):
            return False
        from . import chat
        self._chatting = True
        private = self._session.names_visible()

        def run():
            emit = lambda **kw: self._emit({"type": "chat", "aid": assignment_id, "sid": student_id, **kw})
            changes: list[dict] = []
            visible = lambda x: x  # noqa: E731 – what the window may show (below: anonymous marking)
            written, looked = [], []  # what the window has shown so far: kept when the answer breaks off (#243)
            asked_in = None
            self._chat_gate.acquire()  # waits only while another AI engine is tried
            try:
                with library.editing(assignment_id) as a:
                    cls, numbers = library.get_class(a["class_id"]), privacy.anonymous_numbers(a)
                    question = privacy.from_numbers(text.strip(), cls, numbers) if numbers else text.strip()
                    asked_in = session.say(a, student_id, {"role": "user", "content": question, "at": time.time()})
                visible = (lambda x: privacy.anonymous_all(x, cls, numbers)) if numbers else (lambda x: x)
                emit(state="start")
                ollama.start(log.info)
                m = config.effective_models(self._settings)["chat"][0]  # own assistant model, else the assessing one
                if not m:
                    raise ollama.OllamaError("err_not_installed", "no model configured")
                vision = config.effective_models(self._settings)["assess"][0]  # sees photos for a text-only assistant
                asked = edits.labels(a)

                def task_of(cur, name):
                    """The task the assistant means, None if there is none – or if its label means another one by now."""
                    pid, key = next(((p, k) for p, k in edits.labels(cur).items() if p.lower() == str(name).lower()), (None, None))
                    return pid if asked.get(pid, key) == key else None

                def act(name, sid, args):
                    """The assistant proposes a change – shown as a card in the chat; it takes effect only when the
                    teacher clicks 'Apply' (the teacher's decision, #53). Rule suggestions go to 'Learned' as before."""
                    from . import learning
                    cur = library.get_assignment(assignment_id)
                    if name == "remember_rule":
                        r = learning.suggest(args.get("rule", ""), args.get("area", "marking"), cls["subject"],
                                             names=[s["name"] for s in cls["students"]])
                        changes.append({"kind": "rule", "text": r["text"]})
                        return "Rule suggestion saved under 'Learned' – the teacher accepts it there."
                    if name in proposals.NAMES:
                        r = proposals.propose(name, args, cur, library.get_class(cur["class_id"]), sid)  # here sid finds a pupil
                        if isinstance(r, str):
                            return r
                        changes.append({"id": uuid.uuid4().hex[:8], "status": "open", "reason": (args.get("reason") or "").strip()} | r[0])
                        return f"Proposal shown: {r[1]} – it takes effect when the teacher clicks '{chat.APPLY[self._lang() == 'de']}'."
                    sub = cur["submissions"].get(sid) or {}
                    base = {"id": uuid.uuid4().hex[:8], "sid": sid, "status": "open", "reason": (args.get("reason") or "").strip(),
                            "confirmed": bool(sub.get("confirmed"))}
                    if name == "assess_again":
                        if not sub.get("transcript"):
                            return "This pupil has no text yet – nothing to assess."
                        if not self.has_guidance(cur):
                            return "Cannot assess yet: the teacher's guidance for this test is missing."
                        named = args.get("tasks") or []
                        named = named.replace(";", ",").split(",") if isinstance(named, str) else named  # "A1, A2" instead of a list
                        tasks = list(dict.fromkeys(task_of(cur, str(x).strip()) for x in named if x))
                        if None in tasks:  # as with the points: never a card for a task that does not exist (#243)
                            return f"No such task (any more) – nothing proposed. The tasks are: {', '.join(edits.labels(cur))}."
                        changes.append(base | {"kind": "assess", "tasks": tasks, "keys": [edits.labels(cur)[x] for x in tasks]})
                        return f"Proposal shown: assess again – it starts when the teacher clicks '{chat.APPLY[self._lang() == 'de']}'."
                    part = next((p for b in cur["template"]["blocks"] if b["kind"] == "parts" for p in b["parts"]
                                 if p["id"] == task_of(cur, args.get("task", ""))), None)
                    old = ((sub.get("assessment") or {}).get("parts") or {}).get(part["id"] if part else "", {})
                    if not part or not sub.get("assessment"):
                        return "This task or assessment does not exist yet."
                    if name == "change_points":
                        raw = float(str(args.get("points", 0)).replace(",", "."))  # "8,5" too
                        step = 1 if part.get("levels") else 2  # a grid criterion: whole points (#44)
                        pts = max(0.0, min(float(part["max"]), scales.round_half_up(raw * step) / step))  # as by hand
                        changes.append(base | {"kind": "points", "task": part["id"], "keys": [edits.labels(cur)[part["id"]]], "before": old.get("points"), "after": pts})
                        return f"Proposal shown: {part['id']} {old.get('points')} → {pts} points – the teacher applies it."
                    if name == "change_comment":
                        text = privacy.from_pseudonyms(args.get("comment", ""), cls)  # 'S-07' never reaches the sheet
                        changes.append(base | {"kind": "comment", "task": part["id"], "keys": [edits.labels(cur)[part["id"]]], "before": old.get("comment", ""), "after": text})
                        return f"Proposal shown: new comment for {part['id']} – the teacher applies it."
                    return "Unknown change."
                # the model writes pseudonyms; with names visible the teacher reads names – already while it writes
                shown = privacy.PseudoStream(cls, numbers) if private or numbers else None

                def load():
                    now = library.get_assignment(assignment_id)
                    return now, library.get_class(now["class_id"])

                def on_delta(piece):
                    written.append(piece)
                    emit(state="delta", text=shown.feed(piece) if shown else piece)

                def on_tool(name, args):
                    looked.append({"name": name, "args": args})
                    emit(state="tool", name=name, args=visible(args))
                live = chat.Live(load, lambda: self._jobs_now(assignment_id), lambda sid: self.busy_assessing(assignment_id, sid))
                reply = chat.answer(m, a, cls, question, self._lang(), private, tab, vision=vision, act=act, live=live,
                                    on_delta=on_delta, on_tool=on_tool, sid=student_id)
                if shown and shown.buf:
                    emit(state="delta", text=shown.flush())
                if not reply["content"] and not changes:
                    raise ollama.OllamaError("err_chat_empty")
                with library.editing(assignment_id) as a:  # other work may have saved meanwhile
                    session.say(a, student_id, reply | {"content": chat.clean_for_storage(reply["content"]), "changes": changes}, asked_in)
                emit(state="done", changes=visible(changes), trimmed=reply.get("trimmed"), limited=reply.get("limited"))
            except Exception as e:  # always inform – and keep what was proposed until then
                if not isinstance(e, ollama.OllamaError):
                    log.exception("chat failed")
                key, detail = (e.key, e.detail) if isinstance(e, ollama.OllamaError) else ("err_unexpected", repr(e))
                emit(state="error", key=key, detail=detail, changes=visible(changes))  # first: storing may be what fails
                with library.editing(assignment_id) as a:
                    session.say(a, student_id, {"role": "assistant", "content": chat.clean_for_storage("".join(written)),
                                                "error": {"key": key, "detail": detail}, "tools": looked, "changes": changes, "at": time.time()}, asked_in)
            finally:
                self._chat_gate.release()
                self._chatting = False
        threading.Thread(target=run, daemon=True).start()
        return True

    def busy_assessing(self, assignment_id: str, student_id: str) -> bool:
        """This pupil is being assessed or waits for it – an apply or undo now would collide with that result."""
        mine = [t["about"] for t in [self._runner.current, *list(self._runner.q.queue)] if t and t["about"]["aid"] == assignment_id
                and f"assess:{student_id}" not in t["done"]]  # finished already, though the job goes on with the others
        if any(b["assesses"] == "all" or b["assesses"] == "listed" and student_id in (b["pupils"] or ()) for b in mine):
            return True
        return any(b["assesses"] == "stale" for b in mine) \
            and student_id in self._runner.will_be_updated(library.get_assignment(assignment_id))

    def _jobs_now(self, assignment_id: str) -> list[str]:
        """What PenPal does, will do next and has set aside, for the assistant in the chat – pupils as pseudonyms."""
        r = self._runner
        rows = [(t["name"], t["about"], "running") for t in (r.current, r.fast_current) if t]
        rows += [(t["name"], t["about"], "waiting") for t in [*list(r.q.queue), *list(r.fast_q.queue)]]
        rows += [(j["fn"], jobs.describe(getattr(r, j["fn"], None), tuple(j["args"])), "paused") for j in r.paused]
        out = []
        for name, b, state in rows[:12]:
            whose = (b["who"] or {}).get("pseudonym") or (str(b["count"]) if b["count"] else "")
            detail = whose if b["aid"] == assignment_id else "not this assignment"
            out.append(name.replace("_", " ") + (f" ({detail})" if detail else "") + f" – {state}")
        if len(rows) > 12:
            out.append(f"and {len(rows) - 12} more")
        if r.turbo_thread and r.turbo_thread.is_alive():
            out.append("learning the handwriting – running")
        return out

    def _chat_change(self, assignment_id: str, change_id: str) -> dict:
        a = library.get_assignment(assignment_id)
        c = next((c for m in session.messages(a) for c in m.get("changes") or [] if c.get("id") == change_id), None)
        return c or {"status": "gone"}  # unknown (chat cleared meanwhile): handled like 'already dealt with'

    def _chat_mark(self, assignment_id: str, change_id: str, **fields) -> None:
        with library.editing(assignment_id) as a:
            for m in session.messages(a):
                for c in m.get("changes") or []:
                    if c.get("id") == change_id:
                        c.update(fields)

    def chat_apply(self, assignment_id: str, change_id: str, shown: dict | None = None) -> dict:
        """The teacher applies a proposal of the assistant. Refused (and said why) while the pupil is being
        assessed and when the value changed since the proposal (ADR 0010) – nothing is overwritten unseen. A confirmed pupil becomes a proposal again.
        shown: what the card warned of at the click ({confirmed, edits: [tasks]}) – anything since is said first (#243).
        PenPal learns from the change when the teacher confirms the work, like from any other."""
        c = self._chat_change(assignment_id, change_id)
        if c["status"] != "open":
            return {"ok": False, "key": "ch_not_open", "a": self.get_assignment(assignment_id)}
        a = library.get_assignment(assignment_id)
        if c["kind"] in proposals.KINDS:
            key = proposals.refused(a, library.get_class(a["class_id"]), c, shown or {}, lambda sid: self.busy_assessing(assignment_id, sid))
            if not key:
                done, kept = proposals.apply(self, a, c)
                key = None if done else "ch_not_started"
            if key:
                return {"ok": False, "key": key, "a": self.get_assignment(assignment_id)}
            self._chat_mark(assignment_id, change_id, status="applied", **kept)
            return {"ok": True, "a": self.get_assignment(assignment_id)}
        sub = library.submission(a, c["sid"])
        ass = sub.get("assessment") or {}
        shown = shown or {"confirmed": c.get("confirmed")}
        edited = set(edits.of(sub).get("parts") or {}) & set(c.get("tasks") or [])  # replaced by assessing these tasks anew
        if sub.get("confirmed") and not shown.get("confirmed") or edited - set(shown.get("edits", edited)):
            return {"ok": False, "key": "ch_card_old", "a": self.get_assignment(assignment_id)}
        if self.busy_assessing(assignment_id, c["sid"]):  # whatever the change: ADR 0010
            return {"ok": False, "key": "ch_busy", "a": self.get_assignment(assignment_id)}
        there = [k for k in c.get("keys") or [] if k in edits.labels(a).values()]  # a deleted task is not another's label (#237)
        if (c.get("task") or c.get("tasks")) and not there:
            return {"ok": False, "key": "ch_task_gone", "a": self.get_assignment(assignment_id)}
        if c["kind"] == "assess":
            library.snapshot("chat_assess")
            undo = {k: copy.deepcopy(sub.get(k)) for k in edits.UNDO_KEYS}
            if c.get("tasks") and ass:
                job = self._runner.submit("assess", "assess", self._runner.assess_students, assignment_id, [c["sid"]],
                                          {c["sid"]: there})
            else:  # the teacher's own edits stay (as in 'assess the class again')
                job = self._runner.submit("assess", "assess", self._runner.assess_students, assignment_id, [c["sid"]], None, True)
            if not job:
                return {"ok": False, "key": "ch_failed", "a": self.get_assignment(assignment_id)}
            self._chat_mark(assignment_id, change_id, status="applied", undo=undo)
            return {"ok": True, "a": self.get_assignment(assignment_id)}
        field = "points" if c["kind"] == "points" else "comment"
        now = ((ass.get("parts") or {}).get(c["task"]) or {}).get(field)
        if (now or "") != (c["before"] or "") if field == "comment" else now != c["before"]:
            return {"ok": False, "key": "ch_stale", "a": self.get_assignment(assignment_id)}
        patch = {"parts": {c["task"]: {field: c["after"]}}}
        if sub.get("confirmed"):
            patch["confirmed"] = False
        self.update_assessment(assignment_id, c["sid"], patch)
        self._chat_mark(assignment_id, change_id, status="applied", was_confirmed=bool(sub.get("confirmed")),
                        was_typed=bool(((ass.get("parts") or {}).get(c["task"]) or {}).get("typed")))
        return {"ok": True, "a": self.get_assignment(assignment_id)}

    def chat_discard(self, assignment_id: str, change_id: str) -> dict:
        if self._chat_change(assignment_id, change_id).get("status") == "open":
            self._chat_mark(assignment_id, change_id, status="discarded")
        return {"ok": True, "a": self.get_assignment(assignment_id)}

    def chat_undo(self, assignment_id: str, change_id: str) -> dict:
        """Back to the state before the teacher applied it – only while nothing else changed that value since, and not
        while the pupil is being assessed."""
        c = self._chat_change(assignment_id, change_id)
        if c["status"] != "applied":
            return {"ok": False, "key": "ch_not_open", "a": self.get_assignment(assignment_id)}
        a = library.get_assignment(assignment_id)
        if c["kind"] in proposals.KINDS:
            key = "ch_busy" if any(self.busy_assessing(assignment_id, s) for s in proposals.about(a, c)) else proposals.undo(self, a, c)
            if not key:
                self._chat_mark(assignment_id, change_id, status="undone")
            return {"ok": not key, "key": key, "a": self.get_assignment(assignment_id)}
        sub = library.submission(a, c["sid"])
        if self.busy_assessing(assignment_id, c["sid"]):
            return {"ok": False, "key": "ch_busy", "a": self.get_assignment(assignment_id)}
        if c["kind"] == "assess":
            u = c.get("undo") or {}
            if "removed_errors" in u:  # only this assessing lies between then and now (or it never ran)
                same = edits.state(sub) == edits.state(u) or sub.get("made") == {"from": edits.state(u), "state": edits.state(sub)}
            else:  # applied before #190: no fingerprint – only if the teacher has done nothing with it
                same = not edits.of(sub) and not sub.get("confirmed")
            if not same:
                return {"ok": False, "key": "ch_stale_undo_work", "a": self.get_assignment(assignment_id)}
            if c.get("aside"):  # of tasks deleted since: as it was before, should they come back
                sub["aside"] = (sub.get("aside") or {}) | c["aside"]
            self._put_state(a, c["sid"], u)
            self._chat_mark(assignment_id, change_id, status="undone")
            return {"ok": True, "a": self.get_assignment(assignment_id)}
        if sub.get("confirmed"):  # the teacher has had the final word since
            return {"ok": False, "key": "ch_stale_undo_work", "a": self.get_assignment(assignment_id)}
        if not any(k in edits.labels(a).values() for k in c.get("keys") or []):
            return {"ok": False, "key": "ch_task_gone", "a": self.get_assignment(assignment_id)}
        field = "points" if c["kind"] == "points" else "comment"
        now = (((sub.get("assessment") or {}).get("parts") or {}).get(c["task"]) or {}).get(field)
        if now != c["after"]:
            return {"ok": False, "key": "ch_stale_undo", "a": self.get_assignment(assignment_id)}
        patch = {"parts": {c["task"]: {field: c["before"]} | ({"typed": bool(c.get("was_typed"))} if field == "points" else {})}}
        if c.get("was_confirmed"):
            patch["confirmed"] = True
        self.update_assessment(assignment_id, c["sid"], patch)
        self._chat_mark(assignment_id, change_id, status="undone")
        return {"ok": True, "a": self.get_assignment(assignment_id)}

    def daily_snapshot(self) -> bool:
        """Safety net: one saved state per day (runs in the background at start)."""
        threading.Thread(target=lambda: _safe(library.snapshot_daily), daemon=True).start()
        return True

    def ollama_update_check(self) -> dict | None:
        """Linux with Ollama from the official script (nothing else updates it): a newer version? Asked at most once
        a week, and only then – an Ollama from the distribution's packages is updated by the system, never asked."""
        import time
        if not ollama.from_official_script():
            return None
        if time.time() - float(config.load().get("ollama_update_checked") or 0) < 7 * 86400:
            return None
        config.update(ollama_update_checked=time.time())
        try:
            return ollama.update_available()
        except Exception:
            log.exception("Ollama update check failed")
            return None

    def ollama_update(self) -> dict:
        """Update a script-installed Ollama (password prompt). Runs in pywebview's call thread – the window stays usable."""
        if self._runner.busy():
            return {"ok": False, "key": "ou_busy"}
        try:
            ollama.update_linux(log.info)
            return {"ok": True, "v": ollama.version()}
        except ollama.OllamaError as e:
            return {"ok": False, "key": e.key, "detail": e.detail}
        except Exception as e:
            log.exception("Ollama update failed")
            return {"ok": False, "key": "err_unexpected", "detail": repr(e)}

    def prepare_ai(self) -> str | None:
        if not self._settings.get("setup_done") or not self._settings.get("model"):
            return None
        if self._runner.paused:  # the teacher paused the AI: PenPal does not load a model by itself at start
            return None
        return self._runner.submit("ai", "ai", self._runner.prepare_ai)

    def keep_ai_warm(self) -> dict:
        """Heartbeat from the window (every minute): the AI stays in the graphics memory while it is used; after
        the minutes set in the settings without use (ai_idle_unload, 0 = never) it is let go – the memory is free
        for other programs, the next AI job loads it again. Returns whether it is loaded (the switch at the top)."""
        m = self._settings.get("model")
        if not m:
            return {"loaded": False}
        limit = float(self._settings.get("ai_idle_unload", 10) or 0)
        if not self._runner.busy() and limit and ollama.idle_minutes() >= limit:
            if ollama.unload_used():
                log.info("AI unloaded after %.0f idle minutes", ollama.idle_minutes())
        elif not self._runner.busy() and not self._runner.paused:
            ollama.keep_warm(m)
        if not self._runner.busy():  # a quiet moment: learning that is due (or gave way before) may start
            self._runner.learn_when_idle(ollama.idle_minutes())
        return {"loaded": ollama.is_loaded(m)}

    def ai_load(self, on: bool) -> dict:
        """The switch at the top: load the AI now (it is ready when work starts) or let it go at once."""
        m = self._settings.get("model")
        if on:
            ollama._LAST["use"] = __import__("time").time()  # loading counts as use: the idle clock starts now
            self.prepare_ai()
        elif not self._runner.busy():
            ollama.unload_used()
        return {"loaded": bool(m) and ollama.is_loaded(m), "busy": self._runner.busy()}

    # ----------------------------------------------------------------- the modules (panel behind the AI switch)

    MODULE_JOBS = {"turbo": {"turbo"}, "party": {"party", "second"}}  # jobs that run on these modules

    def _job_info(self, t: dict | None) -> dict | None:
        return t and {"kind": t["kind"], "name": t.get("name"), "who": (t.get("who") or {}).get(
            "pseudonym" if not self._session.names_visible() else "name"), "count": t.get("count")}

    def modules(self) -> dict:
        """Every part that can work, whether it is on, and what it does right now – for the panel behind the switch
        at the top. Cheap: no model is loaded, the Turbo is not started for this."""
        from . import printocr, storage
        s = self._settings
        cur, fast, act = self._runner.current, self._runner.fast_current, self._runner.active
        other = engines.current()
        engine = bool(s.get("model")) and (other.serving() if other else ollama.is_running())
        starts = not engine and (self._is_loading("engine") or bool(other and other.loading()))
        rows = [{"id": "engine", "on": engine, "loading": starts, "can": bool(engines.current()) or not storage.system_service(),
                 "label": getattr(engines.current(), "label", "Ollama"),
                 "doing": self._job_info(cur) if (engine or starts) and cur and cur.get("kind") not in self.MODULE_JOBS["party"] else None}]
        loaded = {ollama._norm(m.get("name", "")) for m in ollama.loaded()} if engine else set()
        models: dict[str, dict] = {}
        for role, (name, key) in config.effective_models(s).items():
            if name:
                models.setdefault(ollama._norm(name), {"name": catalog.name_of(key, name), "roles": []})["roles"].append(role)
        for m, info in models.items():
            working = bool(cur and act and act.get("roles") and set(act["roles"]) <= set(info["roles"]))
            rows.append({"id": "model:" + m, "name": info["name"], "roles": info["roles"], "on": m in loaded,
                         "loading": m not in loaded and (working or self._is_loading("model:" + m)), "can": engine or starts,
                         "doing": self._job_info(cur) if working else None})
        if readers.turbo_available():
            training = bool(self._runner.turbo_thread and self._runner.turbo_thread.is_alive())
            party_job = bool(cur and cur.get("kind") in self.MODULE_JOBS["party"])
            reading = readers.turbo.lock.locked() and not training and not party_job  # reading pages, in either lane
            # "blocks": switching off would end this work (asked first). Reading does not block: the pages the Turbo
            # has not read yet go to the AI model
            rows.append({"id": "turbo", "on": s.get("turbo_use", True), "can": True, "running": readers.turbo.proc is not None,
                         "doing": {"kind": "turbo_train"} if training else self._job_info(fast or cur) if reading else None,
                         "blocks": training})
            gpu = readers.turbo_gpu(wait=False)
            if gpu:  # the switch is about learning: a second reading that runs is shown, but not ended by it
                rows.append({"id": "party", "on": s.get("party_learn", True), "can": readers.gpu_can_learn(wait=False),
                             "gpu": gpu["name"], "doing": self._job_info(cur) if party_job else None,
                             "blocks": bool(cur and cur.get("kind") == "party")})
        rows.append({"id": "ocr", "engine": printocr.engine(), "on": bool(printocr.engine()), "can": False, "doing": None})
        return {"rows": rows, "paused": bool(self._runner.paused)}

    def _is_loading(self, part: str) -> bool:
        return part in self._loads and self._loads[part].is_alive()

    def _load_ai(self, part: str, load) -> None:
        """Start the AI in the background, outside the queue. Where it cannot, the window says why and keeps it as a notice."""
        def run():
            try:
                load()
            except Exception as e:
                if ollama.aborted() or isinstance(e, ollama.Cancelled):  # switched off or stopped by the teacher – whatever it ended with
                    return
                log.exception("the AI was not started")
                known = isinstance(e, ollama.OllamaError)
                self._emit({"type": "ai_failed", "key": e.key if known else "err_unexpected", "why": e.why if known else ""})
            finally:
                ollama.clear_abort(threading.get_ident())
        if not self._is_loading(part):
            self._loads[part] = threading.Thread(target=run, daemon=True, name="penpal-warm")
            self._loads[part].start()

    def _stop_loading(self, part: str = "engine", wait: float = 0) -> None:
        """End what the switch loads: one model, or all of it with the engine."""
        threads = [t for p, t in self._loads.items() if part in ("engine", p) and t.is_alive()]
        for t in threads:
            ollama.abort(t.ident)
        for t in threads:
            t.join(wait)

    def module_set(self, module: str, on: bool, force: bool = False) -> dict:
        """A switch in the panel. Switching off what a running job needs asks first ({"ask": …}); with force the
        job is paused (if it can be) or ended – what is finished stays saved."""
        rows = {r["id"]: r for r in self.modules()["rows"]}
        row = rows.get(module)
        if not row or not row.get("can"):
            return {"ok": False, "modules": self.modules()}
        blocks = row.get("blocks", bool(row.get("doing")))
        if not on and blocks and not force:
            cur = self._runner.current
            pausable = module not in ("turbo", "party") and bool(cur and cur.get("resume"))
            return {"ask": {"module": module, "job": row["doing"], "pausable": pausable}}
        if not on and blocks:
            if module == "turbo":  # a training: ended (it starts again when it is due and the Turbo is on)
                self._runner.turbo_cancel.set()
                readers.turbo.stop()
            elif module == "party":
                self._runner.stop_current()
            else:  # engine or model: the job is paused (or ended) and the waiting ones are set aside with it
                self._runner.halt()
        if module == "engine":
            if on:
                name = self._settings.get("model")
                if engines.current():  # the same as its model's switch
                    self._load_ai("model:" + ollama._norm(name), lambda: ollama.warm_up(name))
                else:
                    self._load_ai("engine", ollama.start)
            else:
                self._stop_loading(wait=10)
                ollama.unload_used()
                ollama.stop()
        elif module.startswith("model:"):
            name = module.split(":", 1)[1]
            if on:
                ollama._LAST["use"] = time.time()  # loading counts as use: the idle clock starts now
                self._load_ai(module, lambda: ollama.warm_up(name))
            else:
                self._stop_loading(module, wait=10)
                ollama.unload(name)
        elif module == "turbo":
            config.update(turbo_use=bool(on))  # a reading that runs notices and hands the rest to the AI model
        elif module == "party":
            config.update(party_learn=bool(on))
        return {"ok": True, "modules": self.modules()}

    def prepare_assignment(self, assignment_id: str) -> str | None:
        """Work ahead in the background. Never queued twice; it stops as soon as the teacher asks for something
        else (Runner.cancelled) and simply continues the next time an assignment is opened."""
        if not self._runner.work_due(assignment_id):  # nothing to do → no job, no refresh
            return None
        return self._runner.submit("prepare", "prepare", self._runner.prepare_assignment, assignment_id, background=True)

    def suggest_refs(self, assignment_id: str) -> str:
        return self._runner.submit("refs", "refs", self._runner.suggest_refs, assignment_id)

    # ----------------------------------------------------------------- assessment

    @staticmethod
    def _quick_template(c: dict) -> dict:
        return subjects.with_class_criteria(subjects.template_for(c["subject"], subjects.text_language(c)), c)

    def thinking_for_new(self, class_id: str) -> dict | None:
        """The thinking choice before quick marking starts: the time for ONE work, as nothing is read yet (#219)."""
        tpl, (model, step) = self._quick_template(library.get_class(class_id)), self._assess_speed()
        for p in (p for b in tpl["blocks"] if b["kind"] == "parts" and not b.get("grid") for p in b["parts"]):
            p["expectations"] = p.get("expectations") or "• drafted 1\n• drafted 2"  # quick marking drafts them before it assesses
        return plan.offer(model, step, lambda x: plan.seconds(plan.requests(tpl, {}, model=model, chosen=x), step))

    def quickcheck(self, class_id: str, paths: list[str], guidance: str) -> dict:
        """Photos (and optionally scheme/material) in, feedback proposals out. The teacher's sentence is required."""
        if not guidance.strip() or not paths:
            return {"ok": False}
        c = library.get_class(class_id)
        tpl = self._quick_template(c)
        tpl["teacher_focus"] = guidance.strip()
        a = library.create_assignment(class_id, "Quickcheck " + time.strftime("%d.%m.%Y"), time.strftime("%Y-%m-%d"), tpl)
        a["title_auto"] = True  # the AI may give it a better title from the sheets
        a["quick"] = True  # quick feedback: the one sentence is the guidance, no first impression per pupil needed
        library.save_assignment(a)
        self._runner.submit("quickcheck", "quickcheck", self._runner.quickcheck, a["id"], paths)
        return {"ok": True, "assignment_id": a["id"]}

    def pick_any(self) -> list[str]:
        """Quickcheck: photos, scans and documents in one dialog."""
        import webview
        res = self._file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=QUICK_TYPES)
        return [str(p) for p in res or []]

    @staticmethod
    def has_guidance(a: dict) -> bool:
        """Marking starts from the teacher: without their own guidance for the test, no AI assessment."""
        return bool((a["template"].get("teacher_focus") or "").strip())

    def assess(self, assignment_id: str, student_ids: list[str] | None = None, keep_edits: bool = True) -> str | None:
        """keep_edits: what the teacher changed stays (edits.of) – the window asks before replacing it."""
        a = library.get_assignment(assignment_id)
        if not self.has_guidance(a):
            return None
        # without a list: only pupils without a proposal yet – existing proposals (perhaps edited) stay
        ids = student_ids or [sid for sid, s in a["submissions"].items()
                              if s.get("transcript") and not s.get("assessment") and not s.get("confirmed")]
        return self._runner.submit("assess", "assess", self._runner.assess_students, assignment_id, ids, None, keep_edits)

    def reassess_all(self, assignment_id: str, include_confirmed: bool = False, keep_edits: bool = True) -> dict:
        """Assess the whole class again with the guidance and criteria as they are now – without having to change
        anything first. keep_edits: what the teacher changed stays (edits.of).
        include_confirmed: confirmed assessments too (they become proposals again). A saved state is taken before
        (class → saved states), and the window remembers every assessment for Undo."""
        a = library.get_assignment(assignment_id)
        if not self.has_guidance(a):
            return {"ok": False, "n": 0}
        subs = {sid: s for sid, s in a["submissions"].items()
                if s.get("transcript") and (include_confirmed or not s.get("confirmed"))}
        if not subs:
            return {"ok": False, "n": 0}
        if any(s.get("assessment") for s in subs.values()):
            library.snapshot("before-update")
        job = self._runner.submit("assess", "assess", self._runner.assess_students, assignment_id, list(subs), None, keep_edits)
        return {"ok": bool(job), "n": len(subs)}

    def keep_assessment(self, assignment_id: str, student_ids: list[str]) -> dict:
        """'The text changed after assessing' – the teacher looked and keeps the assessment as it is (e.g. only a
        typing error was corrected): from now on it counts as made for the present text."""
        a = library.get_assignment(assignment_id)
        for sid in student_ids:
            sub = a["submissions"].get(sid) or {}
            if sub.get("assessment"):
                sub["assessment"]["text_hash"] = library.text_hash(sub.get("transcript", ""))
        library.save_assignment(a)
        return self.get_assignment(assignment_id)

    def set_check_status(self, assignment_id: str, student_id: str, part_id: str, index: int, status: str) -> dict:
        """A click on ✓ ½ ✗ – in a checklist (#186): the core derives points and ✓/✗ lists and stores them like any
        teacher edit (undo included). 'replaced': (typed, new) when points the teacher typed were recalculated."""
        from . import assess, learning
        a = library.get_assignment(assignment_id)
        part = next(p for b in a["template"]["blocks"] if b["kind"] == "parts" for p in b["parts"] if p["id"] == part_id)
        sub = library.submission(a, student_id)
        edits.touch(sub, {"parts": {part_id: 1}})
        r = sub["assessment"]["parts"][part_id]
        new = assess.set_check_status(part, r, index, status)
        replaced = assess.typed_points_replaced(part, r, new)
        # stored as derived: the texts come from the library, not from the window – there is nothing to unmask
        r.update({k: new[k] for k in ("checks", "points", "positives", "negatives")})
        r.pop("typed", None)
        library.save_assignment(a)
        learning.follow(a, library.get_class(a["class_id"]), student_id)
        return {"a": self.get_assignment(assignment_id), "replaced": list(replaced) if replaced else None}

    def keep_first_opinion(self, assignment_id: str, student_id: str, part_id: str, index: int) -> dict:
        """'Keep' at an expectation the second opinion judges differently: the note goes away, nothing else changes."""
        with library.editing(assignment_id) as a:
            opinion.keep_first(a, student_id, part_id, index)
        return self.get_assignment(assignment_id)

    def second_opinion(self, assignment_id: str) -> str | None:
        """Ask for it by hand, e.g. for a class that was assessed before it was switched on."""
        a = library.get_assignment(assignment_id)
        ids = opinion.due(a, list(a["submissions"])) if opinion.model() else []
        return self._runner.submit("opinion", "opinion", self._runner.second_opinion, assignment_id, ids) if ids else None

    def update_assessment(self, assignment_id: str, student_id: str, patch: dict) -> dict:
        """Teacher edits: {"parts": {"A1": {"points": 23, "comment": …}}, "language_scores": …, "feedback": …}"""
        a = library.get_assignment(assignment_id)
        sub = library.submission(a, student_id)
        edits.touch(sub, patch)
        ass = sub.get("assessment") or {"parts": {}}
        scale = scales.for_class(library.get_class(a["class_id"]), self._settings.get("custom_scales"), a)
        patch = self._names_back(patch, ass, privacy._name_parts(library.get_class(a["class_id"])))
        for key in ("parts", "language_scores"):
            for pid, vals in (patch.get(key) or {}).items():
                if key == "language_scores" and "grade" in vals:
                    vals = vals | {"grade": grading.typed_language_grade(vals["grade"], scale)}
                    ((ass.get(key) or {}).get(pid) or {}).pop("scale", None)  # given on the scale of now
                r = ass.setdefault(key, {}).setdefault(pid, {})
                r.update(({"typed": True} if key == "parts" and "points" in vals else {}) | vals)
                if r.get("typed") is False:
                    del r["typed"]
        if "feedback" in patch:
            fb = ass.setdefault("feedback", {})
            language = patch["feedback"].get("language")  # one field per category: only the ones typed in are sent (#246)
            fb.update(patch["feedback"], **({"language": {**(fb.get("language") or {}), **language}} if language else {}))
        if ("feedback" in patch or patch.get("confirmed")) and ass.get("feedback"):
            ass["feedback"].pop("check", None)  # a kept text was looked at (#190)
        sub["assessment"] = ass
        if "deduction" in patch:
            ass["deduction"] = patch["deduction"]
        if patch.get("final_override"):  # typed by hand: onto the steps of the class's scale (#30)
            patch = dict(patch, final_override=grading.normalise_label(patch["final_override"], scale))
        for k in ("confirmed", "final_override"):
            if k in patch:
                sub[k] = patch[k]
        if patch.get("confirmed") or patch.get("final_override"):  # the teacher looked at it again (#151)
            sub.pop("override_unchecked", None)
        library.save_assignment(a)
        if sub.get("confirmed") or "confirmed" in patch:  # the teacher's final word: learn from the differences to the AI proposal
            from . import learning
            n = learning.follow(a, library.get_class(a["class_id"]), student_id)
            if n and patch.get("confirmed") and learning.due() and not self._runner.busy():
                self._runner.submit("learn", "learn", self._runner.learn)
        return self.get_assignment(assignment_id)

    UNDO_KEYS = edits.UNDO_KEYS

    def restore_assessment(self, assignment_id: str, student_id: str, state: dict, keys: dict[str, str] | None = None) -> dict:
        """Undo/redo while assessing: put one pupil's assessment back to an earlier state. keys: {label: key} of the
        tasks when the window kept it – tasks may have other labels, be new or be deleted since (#237)."""
        a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        sub = library.submission(a, student_id)
        state = {k: state[k] for k in self.UNDO_KEYS if k in state}
        state = self._names_back(state, {k: sub.get(k) for k in state}, privacy._name_parts(cls), ("sub", assignment_id, student_id))
        now = edits.labels(a)
        if keys and state.get("assessment"):
            edits.follow(state, keys, now, sub)
            live = sub.get("assessment") or {}
            for pid in (p for p, key in now.items() if key not in keys.values()):  # the step does not know this task
                for d, k in ((d, k) for d in ("parts", "basis") for k in (pid, pid + "#max") if k in (live.get(d) or {})):
                    state["assessment"].setdefault(d, {})[k] = live[d][k]
        self._put_state(a, student_id, state)
        return self.get_assignment(assignment_id)

    def _put_state(self, a: dict, student_id: str, state: dict) -> None:
        """Write an earlier state of one pupil's assessment back (undo, also in the chat) and save."""
        from . import learning
        sub, cls = library.submission(a, student_id), library.get_class(a["class_id"])
        before, after = ((s.get("assessment") or {}).get("parts") or {} for s in (sub, state))
        edits.touch(sub, {"parts": {p: 1 for p in {*before, *after} if before.get(p) != after.get(p)}})
        for k, v in state.items():
            if k in ("errors", "removed_errors"):
                sub[k] = v or []  # lists stay lists (removing an error appends to them)
            elif k == "confirmed":
                sub[k] = bool(v)
            elif k == "assessment" and v is None:
                sub.pop("assessment", None)
            else:
                sub[k] = v
        library.save_assignment(a)
        learning.follow(a, cls, student_id)  # confirming or a correction taken back / brought back

    def remove_error(self, assignment_id: str, student_id: str, index: int) -> dict:
        """Teacher: 'that's not an error' – removed from the list and remembered for learning. 'deduction_changed':
        [before, now] when the proposed deduction followed – the grade may have changed, the teacher is told (#237)."""
        from . import learning
        told = None
        a = library.get_assignment(assignment_id)
        sub = library.submission(a, student_id)
        if 0 <= index < len(sub.get("errors") or []):
            e = sub["errors"].pop(index)
            sub["removed_errors"] = (sub.get("removed_errors") or []) + [e]
            edits.touch(sub, {"errors": True})
            st = (sub.get("assessment") or {})
            if st:
                from . import assess
                before = st.get("deduction")
                assess.follow_errors(a["template"], sub["transcript"], sub["errors"], st)
                told = [before, st["deduction"]] if before != st.get("deduction") else None
        library.save_assignment(a)
        learning.follow(a, library.get_class(a["class_id"]), student_id)
        return self.get_assignment(assignment_id) | {"deduction_changed": told}

    # ----------------------------------------------------------------- what PenPal has learned

    def learning_state(self) -> dict:
        from . import learning
        return self._shown_texts({"rules": learning.marked_refined(learning.rules()), "pending": learning.pending(), "observations": len(learning.observations()),
                "log": learning.changelog()[-300:][::-1], "every": learning.LEARN_EVERY,
                "auto": bool(config.load().get("auto_rules", False)), "min": learning.MIN_EVIDENCE})

    def save_rule(self, rule: dict) -> list[dict]:
        from . import learning
        old = next((r for r in learning.marked_refined(learning.rules()) if r["id"] == rule.get("id")), None)
        if old and "text" in rule:
            parts, before = self._all_name_parts(), old.get("before") or ""   # ('before': going back to the wording before)
            back = privacy.mask_text(before, parts) == rule["text"]
            rule = rule | {"text": self._names_back(rule["text"], before if back else old["text"], parts)}
        elif not old:
            self._no_mask(rule.get("text", ""))
        return self._shown_texts(learning.save_rule(rule))

    def delete_rule(self, rule_id: str) -> list[dict]:
        from . import learning
        return self._shown_texts(learning.delete_rule(rule_id))

    def rule_seen(self, rule_id: str) -> bool:
        from . import learning
        learning.seen(rule_id)
        return True

    def learn_now(self) -> str:
        return self._runner.submit("learn", "learn", self._runner.learn)

    def forget_observations(self) -> bool:
        from . import learning
        learning.forget_observations()
        return True

    # ----------------------------------------------------------------- photos: quick scan, all photos, document view

    def _classes(self) -> list[dict]:
        """All classes, read once and kept until anything in the library changes (lists ask per photo)."""
        if getattr(self, "_cls_cache", (None,))[0] != library.version:
            self._cls_cache = (library.version, library.list_classes())
        return self._cls_cache[1]

    def _roster(self):
        return {s["id"]: (s, c) for c in self._classes() for s in c["students"]}

    def _who(self, student_id, roster: dict | None = None):
        """Name (private) or pseudonym (public) of a pupil, plus class info. A list asks with one roster for all."""
        r = (self._roster() if roster is None else roster).get(student_id or "")
        if not r:
            return None
        s, c = r
        c = self._with_pseudonyms(c)
        name = s["name"] if self._session.names_visible() else privacy.label(c["pseudonyms"].get(s["id"], 0))
        return {"name": name, "class_id": c["id"], "class": c["name"], "color": c.get("color"), "year": c.get("year", ""),
                "subject": c["subject"]}

    def _scrub_events(self, events: list[dict]) -> list[dict]:
        """Names hidden: every name in every event (progress with file names, the queue's 'who', the live view of
        the AI) is hidden here, where everything leaves Python – not only by the window."""
        if self._session.names_visible():
            return events
        if self._parts_cache[0] != library.version:   # the class lists are read again only after a change
            self._parts_cache = (library.version, self._all_name_parts())
        return privacy.mask_shown_all(events, self._parts_cache[1])

    def _all_name_parts(self):
        return privacy.name_parts(s["name"] for c in self._classes() for s in c["students"])

    def quick_add(self, paths: list[str]) -> dict:
        from . import photos
        added = photos.add_photos(paths)
        parts = [] if self._session.names_visible() else self._all_name_parts()
        return {"added": len([a for a in added if not a.get("error")]),
                "failed": [privacy.mask_filename(a["original"], parts) for a in added if a.get("error")],
                "issues": sum(1 for a in added if a.get("quality") and not a["quality"]["ok"]),
                "duplicates": sum(1 for a in added if a.get("duplicate"))}

    def inbox_list(self) -> list[dict]:
        from . import photos
        out = []
        parts = None if self._session.names_visible() else self._all_name_parts()
        roster = self._roster()
        for it in photos.inbox_shown():
            it = dict(it)
            if parts:
                for l in it.get("lines") or []:
                    if privacy.contains_name(l.get("text", ""), parts):
                        l["has_name"] = True
                it = privacy.mask_all(it, parts) | {"original": privacy.mask_filename(it["original"], parts)}
            g = it.get("guess")
            it["who"] = self._who(g["student_id"], roster) if g else None
            out.append(it)
        return out

    def all_photos(self) -> list[dict]:
        from . import photos
        rows = photos.all_photos()
        parts = None if self._session.names_visible() else self._all_name_parts()
        roster, who = self._roster(), {}
        for r in rows:
            sid = r.get("student_id") or (r.get("guess") or {}).get("student_id")
            if parts:
                r.update(privacy.mask_all(r, parts) | {"original": privacy.mask_filename(r.get("original", ""), parts)})
            if sid not in who:  # once per pupil, not per photo
                who[sid] = self._who(sid, roster)
            r["who"] = who[sid]
        return rows

    def read_inbox(self, ids: list[str] | None = None) -> str:
        """Read these photos, picked by the teacher – or (None) all of them, except those whose text she typed or corrected
        (#234). What she corrects after this click stays either way: the job compares with the texts as they are now."""
        from . import photos
        items = [i for i in photos.inbox() if ids is None or i["id"] in ids]
        seen = {i["id"]: library.text_hash(i.get("text", "")) if ids is not None or i.get("read_by") != "teacher" else ""
                for i in items}
        return self._runner.submit("read", "read", self._runner.read_inbox, [i["id"] for i in items], seen)

    def attach_photos(self, ids: list[str], assignment_id: str) -> int:
        from . import photos
        n = photos.attach(ids, assignment_id)
        self._runner.submit("read", "read", self._runner.transcribe_pages, assignment_id)  # reads what's still unread, then sorts
        return n

    def delete_inbox(self, ids: list[str]) -> int:
        from . import photos
        return photos.delete_inbox(ids)

    def photo_thumb(self, ref: dict, size: int = 360) -> str:
        """Small preview; in public mode name lines are covered like everywhere else."""
        from . import photos
        rec, path, _ = photos.resolve(ref)
        img = vault.open_image(path).convert("RGB") if path.exists() else Image.new("RGB", (300, 400), (232, 232, 232))
        img.thumbnail((size, size * 2))
        if not self._session.names_visible():
            privacy.cover_shown(img, rec, self._all_name_parts())
        return photos.to_data_url(img, 78)

    def doc_get(self, ref: dict) -> dict:
        """Everything the document view needs: photo, text sheet, both ink layers, text, note."""
        from . import photos
        rec, path, _ = photos.resolve(ref)
        parts = None if self._session.names_visible() else self._all_name_parts()
        img = vault.open_image(path).convert("RGB") if path.exists() else Image.new("RGB", (900, 1200), (232, 232, 232))
        img.thumbnail((1800, 1800))
        text, note = rec.get("text", ""), rec.get("note", "")
        if parts:  # cover name lines on the photo, mask names in the text
            privacy.cover_shown(img, rec, parts)
            text, note = privacy.mask_text(text, parts), privacy.mask_text(note, parts)
        who = self._who(rec.get("student_id") or (rec.get("guess") or {}).get("student_id"))
        header = " · ".join(x for x in [(who or {}).get("name", ""), (who or {}).get("class", ""), rec.get("original", "") if not parts else ""] if x)
        sheet = photos.to_data_url(photos.text_sheet(text, header, note)) if (text or note) else None
        return {"image": photos.to_data_url(img), "sheet": sheet, "ink": rec.get("ink") or [], "text_ink": rec.get("text_ink") or [],
                "text": text, "note": note, "who": who,
                "original": privacy.mask_filename(rec.get("original") or "", parts) if parts else rec.get("original"),
                "quality": rec.get("quality"), "masked": bool(parts), "editable": not parts,
                "enhanced": bool(rec.get("enhanced")), "use_enhanced": bool(rec.get("enhanced")) and rec.get("use_enhanced", True)}

    def doc_save(self, ref: dict, fields: dict) -> dict:
        """Pen, note or text of one photo. whole_text_kept: the pupil's text was typed in as a whole and stays – the
        changed page is not part of it, and the teacher is told (#234)."""
        from . import photos
        kept = False
        rec, _, save = photos.resolve(ref)
        allowed = {k: v for k, v in fields.items() if k in ("ink", "text_ink", "note", "text")}
        if "text" in allowed:
            self._need_private()  # the text may contain names – only edit it unmasked
            if allowed["text"] != (rec.get("text") or ""):
                allowed["lines"] = None  # the text no longer fits its lines
                if not allowed["text"].strip():
                    if rec.get("read_by") == "teacher":  # emptied again: still to be read
                        allowed.update(status="new", read_by=None)
                elif ref["kind"] == "inbox" or rec.get("status") != "read":  # typed in: no reading goes over it (#234)
                    allowed.update(status="read", read_by="teacher")
        if "note" in allowed:
            allowed["note"] = self._names_back(allowed["note"] or "", rec.get("note") or "", self._all_name_parts())
        save(**allowed)
        if ref["kind"] == "page" and "text" in allowed:  # keep the pupil's transcript in step
            with library.editing(ref["aid"]) as a:
                sid = next((p.get("student_id") for p in a["pages"] if p["id"] == ref["pid"]), None)
                if sid:
                    self._runner._text_follows(a, sid)
                    self._runner._rebuild_transcripts(a)
                    kept = "lines" in allowed and bool(library.submission(a, sid).get("free_text"))
        return {"ok": True, "whole_text_kept": kept}

    def doc_word(self, ref: dict) -> str:
        """The transcript as a Word file (to use it right away)."""
        self._need_private()
        from docx import Document
        from . import documents, photos
        rec, _, _ = photos.resolve(ref)
        out = library.out_dir("Texte")
        name = library._slug((rec.get("original") or "Text").rsplit(".", 1)[0])
        doc = Document()
        for line in documents.clean(rec.get("text") or "").splitlines():
            doc.add_paragraph(line)
        if rec.get("note"):
            doc.add_paragraph("")
            doc.add_paragraph(documents.clean(rec["note"]))
        f = library.unique_path(out / f"{name}.docx")  # many photos are called IMG_0001.jpg
        doc.save(f)
        return str(f)

    def doc_enhance(self, ref: dict, straighten: bool = True, crop: bool = True) -> dict:
        """Improve the scan (cut away background, shadows, paper, contrast, sharpness, tilt).
        The original stays; one click goes back. Geometry only changes while there are no marks yet."""
        from . import photos
        photos.use_enhanced(ref, False)  # pen marks and line positions are those of the original from here on
        rec, _, save = photos.resolve(ref)
        src = photos.original_path(ref)
        has_marks = bool(rec.get("ink")) or bool(rec.get("lines"))
        img, angle = photos.enhance(src, straighten=straighten and not has_marks, crop=crop and not has_marks)
        name = src.stem + "_enh.jpg"
        vault.save_image(img, src.with_name(name), "JPEG", quality=90)
        save(enhanced=name, use_enhanced=True, enhance_angle=angle)
        return {"angle": angle, "straightened": bool(angle), "kept_geometry": has_marks}

    def context_fix(self, assignment_id: str, page_id: str, index: int, apply: bool) -> dict:
        self._runner.set_context_fix(assignment_id, page_id, int(index), bool(apply))
        return self.get_assignment(assignment_id)

    def context_fix_page(self, assignment_id: str, page_id: str, apply: bool) -> dict:
        """All words PenPal filled in from the context on one page – on or off at once (instant, no AI)."""
        self._runner.set_context_fix(assignment_id, page_id, None, bool(apply))
        return self.get_assignment(assignment_id)

    def context_fix_mode(self, assignment_id: str, mode: str) -> dict:
        """Switch automatic ↔ manual: automatic applies all open proposals, manual turns applied fixes back
        into proposals – only on texts the teacher has not checked yet."""
        a = library.get_assignment(assignment_id)
        a["template"]["context_fix_mode"] = "manual" if mode == "manual" else "auto"
        library.save_assignment(a)
        self._runner.set_context_fix(assignment_id, None, None, mode != "manual")
        return self.get_assignment(assignment_id)

    def doc_rotate(self, ref: dict, deg: int) -> dict:
        from . import photos
        return photos.rotate(ref, int(deg))

    def doc_use_enhanced(self, ref: dict, on: bool) -> bool:
        from . import photos
        photos.use_enhanced(ref, bool(on))
        return True

    def print_photos(self, refs: list[dict], layers: str = "both") -> str:
        """PDF with original + text sheet (both with pen annotations) – to print and enclose."""
        self._need_private()
        from . import photos
        headers = {}
        for ref in refs:
            rec, _, _ = photos.resolve(ref)
            who = self._who(rec.get("student_id") or (rec.get("guess") or {}).get("student_id"))
            headers[ref.get("id") or ref.get("pid")] = " · ".join(x for x in [(who or {}).get("name", ""), (who or {}).get("class", "")] if x)
        dest = library.out_dir("Druck") / f"PenPal-Druck {time.strftime('%Y-%m-%d %H-%M-%S')}.pdf"
        photos.print_pdf(refs, headers, dest, layers)
        self.open_path(str(dest))
        return str(dest)

    # ----------------------------------------------------------------- fairness, reuse, overview

    def resolve_consistency(self, assignment_id: str, index: int, way: str, remember: bool = False) -> dict:
        """The teacher's decision on a flagged pair – in their words: 'a' = both as pupil A was judged, 'b' = both as B,
        'keep' = the difference is justified (nothing changes), 'middle' = both 'partial' (only offered for ✓ vs ✗).
        A rule, not the AI. A confirmed assessment that changes becomes a proposal again. remember = the decision
        is noted for learning (PenPal may suggest a rule from several such decisions)."""
        from . import assess, learning
        a = library.get_assignment(assignment_id)
        f = a["consistency"]["flags"][index]
        consistency.as_now(f, a)
        if f.get("closed"):  # nothing left to decide
            return {"a": self.get_assignment(assignment_id), "reopened": 0}
        points = f.get("kind") == "points"
        value = "points" if points else "status"
        new = None if way == "keep" else "partial" if way == "middle" else f[way][value]
        part = next(p for p in library.parts(a["template"]) if p["id"] == f["part"])
        reopened = []
        for side in (("a", "b") if new is not None and f.get("b") else ()):
            sub = a["submissions"][f[side]["sid"]]
            r = (sub.get("assessment") or {}).get("parts", {}).get(f["part"])
            if not r:
                continue
            for c in (() if points else r.get("checks") or []):
                if c["expectation"] == f["expectation"]:
                    c["status"] = new
                    if remember:  # noted below: confirming the work does not count this decision a second time
                        c["noted"] = new
            sub["assessment"]["parts"][f["part"]] = r | {"points": new, "typed": True} if points else assess.rederive(part, r)
            edits.touch(sub, {"parts": {f["part"]: 1}})
            if sub.get("confirmed"):
                sub["confirmed"] = False
                reopened.append(f[side]["sid"])
        f["resolved"] = way
        library.save_assignment(a)
        for sid in reopened:  # a proposal again: it teaches once the teacher confirms it
            learning.follow(a, library.get_class(a["class_id"]), sid)
        library.log_ai(assignment_id, "cons_resolved_log", "assess", way=way)
        if remember and f.get("b"):  # like a correction of the teacher: the pupils' words, never their names
            cls = library.get_class(a["class_id"])
            learning.note(cls, {"area": "marking", "kind": "consistency", "assignment": a["title"],
                                "part": f"{f['part']} {part.get('title', '')}", "expectation": f["expectation"],
                                "ai": f"{f['a'][value]} ↔ {f['b'][value]}: {f.get('reason', '')}",
                                "teacher": {"keep": "both stay as they are – the difference is justified",
                                            "middle": "both partly fulfilled"}.get(way, f"both {new}" + (" points" if points else "")),
                                "quotes": [f["a"].get("quote", ""), f["b"].get("quote", "")]})
        return {"a": self.get_assignment(assignment_id), "reopened": len(reopened)}

    def check_consistency(self, assignment_id: str) -> str:
        return self._runner.submit("consistency", "consistency", self._runner.check_consistency, assignment_id)

    def set_anonymous(self, assignment_id: str, on: bool) -> dict:
        """Hide names while marking. Numbers are shuffled once per assignment (not alphabetical)."""
        import random
        a = library.get_assignment(assignment_id)
        a["anonymous"] = bool(on)
        if on and not a.get("anon_numbers"):
            ids = [s["id"] for s in library.get_class(a["class_id"])["students"]]
            random.Random(assignment_id).shuffle(ids)
            a["anon_numbers"] = {sid: i + 1 for i, sid in enumerate(ids)}
        library.save_assignment(a)
        return self.get_assignment(assignment_id)

    def overview(self, assignment_id: str) -> dict:
        a = library.get_assignment(assignment_id)
        c = library.get_class(a["class_id"])
        scale = scales.for_class(c, self._settings.get("custom_scales"), a)
        return grading.class_overview(a["template"], a["submissions"], c["students"], scale,
                                      grading.suggestion_on(a), self._lang())  # ADR 0015

    def copy_assignment(self, assignment_id: str, target_class_id: str, title: str, date: str) -> dict:
        a = library.get_assignment(assignment_id)
        title = self._names_back(title, a["title"], privacy._name_parts(library.get_class(a["class_id"])))
        return self.get_assignment(library.copy_assignment(assignment_id, target_class_id, title, date)["id"])

    def comments(self) -> list[dict]:
        return self._shown_texts(library.comments())

    def add_comment(self, text: str, subject: str = "") -> list[dict]:
        self._no_mask(text)
        return self._shown_texts(library.add_comment(text, subject))

    def use_comment(self, cid: str) -> bool:
        library.use_comment(cid)
        return True

    def delete_comment(self, cid: str) -> list[dict]:
        return self._shown_texts(library.delete_comment(cid))

    # ----------------------------------------------------------------- data protection

    def backup_class(self, class_id: str, password: str = "") -> str | None:
        """With a password the backup is encrypted (recommended for USB sticks) and opens on any PenPal."""
        self._need_private()
        import webview
        res = self._file_dialog(webview.FileDialog.FOLDER)
        return library.backup_class(class_id, res[0], password) if res else None

    def pick_backup(self) -> dict | None:
        self._need_private()
        import webview
        res = self._file_dialog(webview.FileDialog.OPEN, file_types=("PenPal backup (*.zip;*.penpal)",))
        return {"path": str(res[0]), "password": vault.needs_password(res[0])} if res else None

    def restore_class(self, path: str, password: str = "") -> dict:
        self._need_private()
        try:
            return {"ok": True, "class": library.restore_class(path, password)}
        except Exception as e:
            log.warning("restore failed: %s", e)
            return {"ok": False, "key": "dp_restore_pw" if vault.needs_password(path) else "err_unexpected"}

    # ----------------------------------------------------------------- encryption at rest

    def encryption_state(self) -> dict:
        """on: everything is encrypted. todo: 'on'/'off' while files are still being switched over (#240)."""
        s = self._settings
        todo = ("on" if s.get("encrypt") else "off") if s.get("encrypt_todo") else None
        return {"on": vault.enabled() and not todo, "key": vault.has_key(), "todo": todo,
                "failed": s.get("encrypt_failed") or 0}

    def set_encryption(self, on: bool) -> dict:
        """Switch encryption on/off: a saved state first, then every stored file is converted (in the background)."""
        self._need_private()
        if vault.key_missing(library.root()):  # a second key would lock new data away from the key the teacher saved
            return {"ok": False, "key": "enc_key_first"}
        return {"ok": True, "task": self._runner.submit("encrypt", "encrypt", self._runner.convert_library, bool(on))}

    def _stay_encrypted(self) -> None:
        """Says nothing in the settings whether the library is encrypted (new computer, settings lost) or whether that was
        finished (switched on by an earlier PenPal), the files say it. Looked up once, before anything is saved."""
        s, root = self._settings, library.root()
        if "encrypt" not in s and vault.has_key() and vault.any_file(root, encrypted=True) \
                or s.get("encrypt") and "encrypt_todo" not in s:
            config.update(encrypt=True, encrypt_todo=vault.any_file(root, encrypted=False))

    def continue_interrupted(self) -> list[dict]:
        """At the start: moving the library or switching the encryption was cut off (power cut, PenPal ended) → it goes
        on. Returns what the teacher is told: [{'key', 'p'}]."""
        from . import storage
        (told, self._moved), root, s = (self._moved, []), library.root(), self._settings
        moving, old = s.get("library_moving"), s.get("library_old")
        if moving and moving["from"] == str(root) and not storage.same_drive(
                root, moving["to"] or storage.default_path("library")) and self._runner.submit(
                "places", "places", self._runner.apply_places, {"library": moving["to"]}, True, unique=True):
            told.append({"key": "act_places_resumed", "p": {}})
        if old and not self._runner.busy():  # cut off while the old copies were being deleted: the teacher decides
            config.update(library_old=None)
            n = sum(x != instance.LOCK for _, _, names in os.walk(old) for x in names)
            if n and old != str(root):
                told.append({"key": "act_places_left", "p": {"n": n, "path": old}})
        if vault.key_missing(root):
            return told
        self._stay_encrypted()
        s = self._settings
        if s.get("encrypt_todo") and self._runner.submit("encrypt", "encrypt", self._runner.convert_library,
                                                             bool(s["encrypt"]), True, unique=True):
            told.append({"key": "enc_resumed_on" if s["encrypt"] else "enc_resumed_off", "p": {}})
        return told

    def export_key(self) -> str | None:
        """Keep a copy of the key somewhere safe (without it encrypted data cannot be read)."""
        self._need_private()
        import webview
        res = self._file_dialog(webview.FileDialog.FOLDER)
        return vault.export_key(res[0]) if res else None

    def import_key(self) -> dict:
        """Load a saved key. Allowed without PIN only when the key is missing (otherwise nothing could open)."""
        if not vault.key_missing(library.root()):
            self._need_private()
        import webview
        res = self._file_dialog(webview.FileDialog.OPEN)
        if not res:
            return {"ok": False}
        was_missing = vault.key_missing(library.root())
        try:
            another = vault.import_key(res[0], library.root())
        except Exception as e:
            log.warning("key not loaded: %s", type(e).__name__)
            return {"ok": False, "key": "enc_key_wrong"}
        self._stay_encrypted()
        off = was_missing and self._settings.get("encrypt") is False and vault.any_file(library.root(), encrypted=True)
        if off:  # switched off here once, for other data: this library stays encrypted
            config.update(encrypt=True, encrypt_todo=vault.any_file(library.root(), encrypted=False))
        if was_missing:
            self._runner.paused_again()
        if another and self._settings.get("encrypt"):  # everything under the key the teacher has a copy of
            config.update(encrypt_todo=True)
            self.continue_interrupted()
        return {"ok": True} | ({"note": "enc_stays_on"} if off else {})

    def list_snapshots(self, class_id: str) -> list[dict]:
        return library.snapshots(class_id)

    def restore_snapshot(self, class_id: str, name: str) -> dict:
        self._need_private()
        return library.restore_snapshot(name, class_id)

    def delete_photos(self, class_id: str) -> int:
        self._need_private()
        return library.delete_photos(class_id)

    def due_for_deletion(self) -> list[dict]:
        return library.due_for_deletion()

    # ----------------------------------------------------------------- export & tasks

    def export(self, assignment_id: str, what: list[str]) -> str:
        self._need_private()
        return self._runner.submit("export", "export", self._runner.export_all, assignment_id, what)

    def cancel_task(self) -> bool:
        self._runner.cancel()
        self._stop_loading()  # the job may wait for what the switch loads
        return True

    def job_queue(self) -> list[dict]:
        return self._scrub_events(self._runner.queue_info())

    def remove_job(self, job_id: str) -> bool:
        """Take one waiting job out of the queue."""
        return self._runner.remove(job_id)

    def move_job(self, job_id: str, to: int) -> bool:
        """Put one waiting job at another place in the queue (0 = next)."""
        return self._runner.move(job_id, to)

    def pause_task(self) -> bool:
        """Halt the AI work and keep how far it got – taken up again with resume_tasks (also after a restart)."""
        halted = self._runner.pause()
        if halted:
            self._stop_loading()
        return halted

    def resume_tasks(self) -> bool:
        return self._runner.resume()

    def discard_paused(self) -> bool:
        self._runner.discard_paused()
        return True

    # ================================================================= dialogs & helpers

    def pick_files(self, typed_work: bool = False) -> list[str]:
        """Photos and scan PDFs; typed_work=True (pupils' work of an assignment): also Word, text and typed PDFs."""
        import webview
        if typed_work:
            types = ("Photos scans and typed work (*.jpg;*.jpeg;*.png;*.heic;*.heif;*.webp;*.tif;*.tiff;*.bmp;*.pdf;*.docx;*.txt;*.md)", "All files (*.*)")
        else:
            types = ("Photos and scan PDFs (*.jpg;*.jpeg;*.png;*.heic;*.heif;*.webp;*.tif;*.tiff;*.bmp;*.pdf)", "All files (*.*)")
        res = self._file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=types)
        return [str(p) for p in res or []]  # as chosen: the import names what it cannot take over (#235)

    @staticmethod
    def _work_files(paths: list[str]) -> list[str]:
        from . import typed
        from .transcribe import find_scans
        docs = typed.find(paths)
        return [str(p) for p in docs] + [str(p) for p in find_scans(paths) if p not in docs]

    # ----------------------------------------------------------------- where things are stored

    def storage_overview(self, need_models_gb: float = 0.0, engine: str | None = None) -> dict:
        from . import storage
        return storage.overview(need_models_gb, engine if engine in engines.NAMES else None)

    def pick_dir(self) -> str | None:
        """One folder (for a storage place) – not the photos inside it."""
        import webview
        res = self._file_dialog(webview.FileDialog.FOLDER)
        return str(res[0]) if res else None

    def check_place(self, kind: str, path: str, need_gb: float = 0.0) -> dict:
        from . import storage
        return storage.check(kind, path, need_gb)

    def set_places(self, places: dict, move: bool = True) -> str | None:
        """Change storage places later (Settings). Data moves along in the background, with progress."""
        if places.get("library") or places.get("models"):
            self._need_private()  # moving all pupils' data or the models is a big step
        return self._runner.submit("places", "places", self._runner.apply_places, places, move)

    def pick_folder(self) -> list[str]:
        import webview
        res = self._file_dialog(webview.FileDialog.FOLDER)
        return [str(p) for p in res or []]  # the folder itself: the import looks into it and names what it leaves out

    def pick_documents(self) -> list[str]:
        """Several documents at once (Ctrl/Shift-click in the dialog)."""
        import webview
        res = self._file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=DOCUMENT_TYPES)
        return [str(p) for p in res or []]

    def classify_paths(self, paths: list[str]) -> dict:
        """For drag & drop: which dropped files are photos, which are documents. Of a folder: its photos and pupils' work.
        dropped: all of it as it was – the import looks into folders itself and names what it leaves out (#235).
        left: the names of what can be no pupil's work, for the window to say if nothing else came."""
        photos = [str(p) for p in find_images(paths)]
        docs = [p for p in paths if Path(p).suffix.lower() in DOC_TYPES - IMAGE_TYPES]
        from .transcribe import find_scans, left_out
        from .typed import TYPED_TYPES, WORK_TYPES, find
        parts = [] if self._session.names_visible() else self._all_name_parts()
        pdfs = [str(p) for p in find_scans(paths) if p.suffix.lower() == ".pdf"]
        typed_work = [str(p) for p in find(paths) if p.suffix.lower() in TYPED_TYPES]  # Word/text: pupils' work in step 2
        return {"photos": photos, "documents": docs, "pdfs": pdfs, "typed": typed_work, "dropped": list(paths),
                "left": [privacy.mask_filename(f.name, parts) for f in left_out(paths, WORK_TYPES)]}

    def open_path(self, path: str):
        p = str(path)
        if sys.platform == "win32":
            os.startfile(p)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", p])
        else:
            subprocess.Popen(["xdg-open", p])

    def open_library(self):
        self.open_path(str(library.root()))

    def open_url(self, url: str):
        import webbrowser
        if url.startswith("https://"):
            webbrowser.open(url)

    def about_parts(self) -> dict:
        """What comes with PenPal, with licences, and the files with the licence texts (#314)."""
        from . import licences
        from .__main__ import resource
        return {"parts": licences.parts(), "texts": licences.files(resource(), readers.turbo_dir())}

    def internet_check(self) -> dict:
        try:
            urllib.request.urlopen("https://ollama.com", timeout=3)
            online = True
        except Exception:
            online = False
        return {"online": online, "engine_local": ollama.is_running()}

# Every change made from the window is one step (read → change → save) – background work never writes in between.
for _name in ("create_class",
              "update_class",
              "save_curriculum_items",
              "remove_curriculum",
              "update_assignment",
              "set_first_impression",
              "assign_page",
              "delete_page",
              "restore_trash",
              "save_lines",
              "restore_page",
              "save_ink",
              "set_checked",
              "save_transcript",
              "save_content_text",
              "remove_content",
              "chat_clear",
              "update_assessment",
              "set_check_status",
              "remove_error",
              "doc_save",
              "context_fix",
              "context_fix_page",
              "context_fix_mode",
              "resolve_consistency",
              "restore_assessment",
              "chat_undo",
              "set_anonymous",
              "keep_assessment",
              "mark_opened"):
    setattr(Api, _name, library.atomic(getattr(Api, _name)))
