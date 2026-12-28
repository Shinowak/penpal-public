"""Long-running work, one task at a time, always reporting what's happening.

Every task sends events {"type": "task", "id", "kind", "state", "step", "i", "n", ...}
so the window can show progress in plain language. The AI model only does one
thing at a time (a single graphics card can't do more), so tasks queue up.
"""

import base64
import contextlib
import hashlib
import json
import logging
import queue
import shutil
import threading
import time
from pathlib import Path

from . import assess, catalog, config, consistency, curriculum, documents, edits, engines, export, feedback_blocks, grading, instance, jobs, language, learning, library, ollama, opinion, pageorder, photos, plan, privacy, readers, scales, steptimes, subjects, syllabi, transcribe, typed, vault

log = logging.getLogger("penpal")


def _swap(page: dict, old: str, new: str, near: int | None = None) -> int | None:
    """Replace one whole-word occurrence in the page text (and in its line in the line view) – the one
    closest to `near` if given. Returns the position, or None if the words are not (any more) there."""
    text = page.get("text") or ""
    hits = [m.start() for m in documents.word_re(old).finditer(text)]
    if not hits:
        return None
    at = min(hits, key=lambda h: abs(h - near)) if near is not None else hits[0]
    page["text"] = text[:at] + new + text[at + len(old):]
    k = hits.index(at)  # the same occurrence in the line view (the 2nd 'Catanla' stays the 2nd)
    for l in page.get("lines") or []:
        ms = list(documents.word_re(old).finditer(l.get("text", "")))
        if k < len(ms):
            m = ms[k]
            l["text"] = l["text"][:m.start()] + new + l["text"][m.end():]
            page.pop("lines_by", None)  # no longer party's own reading: Kraken never learns it (ADR 0001, #147)
            break
        k -= len(ms)
    return at


def _held_out(row: tuple[str, str, dict]) -> bool:
    """About every tenth confirmed line is kept back to measure the Turbo on (#147) – always the same one, chosen by
    its page and place (not by its position in the list, which moves when pages are added)."""
    import zlib
    aid, pid, line = row
    return zlib.crc32(f"{aid}/{pid}/{line.get('box')}".encode()) % 10 == 0


def _file_hash(path: Path) -> str:
    import hashlib
    if not path.exists():
        return ""
    return hashlib.sha256(vault.read_bytes(path)).hexdigest()[:32]  # of the content, encrypted or not


def _index_cache_file(h: str) -> Path:
    return config.config_dir() / "curriculum-index" / f"{h}.json"


def _index_cache_get(h: str) -> list[dict] | None:
    """Competences already read from exactly this document (no pupil data – only curriculum quotes)."""
    f = _index_cache_file(h) if h else None
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f and f.exists() else None
    except ValueError:
        return None


def _index_cache_put(h: str, items: list[dict]) -> None:
    if h and items:
        f = _index_cache_file(h)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")


def _plain(args) -> bool:
    """Can these job arguments be written down (to take the job up again after a pause, also after a restart)?"""
    try:
        json.dumps(list(args))
        return True
    except (TypeError, ValueError):
        return False


# How big a job is, in rough "AI calls" – for the rule "small jobs first". Jobs that cover a list (pupils, pages) count
# its length; whole-assignment and curriculum jobs are large; a single line or explanation is small.
SIZE = {"read_line": 1, "explain_deviation": 1, "suggest_refs": 1, "learn": 1, "read_guidance": 1, "prepare_ai": 1,
        "draft_scheme": 2, "read_material": 2, "read_content": 2, "understand_material": 2, "check_consistency": 3, "second_opinion": 10,
        "export_all": 3, "refresh_assessments": 5, "prepare_assignment": 5, "apply_places": 10,
        "fetch_curriculum": 20, "add_curriculum": 20, "reindex_curriculum": 20, "organise_curriculum": 20}
SIZE["sort"] = 3
SIZE["write_feedback_blocks"] = 10
LIST_JOBS = {"assess_students": 20, "transcribe_pages": 10, "recheck_pages": 10, "import_photos": 10, "read_inbox": 10, "quickcheck": 10}


def _line_crop(path, box, max_side: int | None = None) -> str:
    """One line of a page as a small picture (base64 JPEG) – with some room above and below for ascenders."""
    import io
    x1, y1, x2, y2 = box
    with vault.open_image(path) as im:
        im = im.convert("RGB")
        w, h = im.size
        pad_y = (y2 - y1) * .35
        crop = im.crop((max(0, int((x1 - .006) * w)), max(0, int((y1 - pad_y) * h)),
                        min(w, int((x2 + .006) * w)), min(h, int((y2 + pad_y) * h))))
        if max_side:
            crop.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    crop.save(buf, "JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode()


FAST = ("apple", "turbo")  # pages read by a fast reader – the AI may check them
TURBO_TRUSTED = 0.9  # trained accuracy from which the AI checks only Handschrift-Turbo's unsure lines
TURBO_TRAIN_EVERY = 300  # new confirmed lines that start a training of Handschrift-Turbo in the background
TURBO_TRAIN_CLASS = 50   # … or fewer, as soon as all texts of an assignment are confirmed (the corrected set is complete)
SHORTER_FROM = 20      # words a page has at least before a much shorter new reading keeps its text (#226)
SHORTER_SHARE = 0.8    # … and the share of them a new reading must reach
NAMES_FIRST_FROM = 8      # from this many pages on the AI reads the name strips first (without a fast reader)
PARTY_LEARN_EVERY = 50   # new confirmed lines before party learns again on the graphics card (Grafikkarten-Lernpaket)
RECHECK_BELOW = 0.8      # Apple's own certainty per line: below this the AI reads the line once more
RECHECK_WHOLE_PAGE = .6  # if more than this share of a page is uncertain, one reading of the whole page is quicker


def job_size(task: dict) -> int:
    name = task.get("name", "")
    if name in LIST_JOBS:
        return task.get("count") or LIST_JOBS[name]  # no list given = the whole class
    return SIZE.get(name, 3)


def _first_page(a: dict, page: dict) -> bool:
    """Is this the first page of its pupil's submission (pages in their order)? Unassigned pages count as first."""
    from .pageorder import key
    own = sorted((p for p in a["pages"] if p.get("student_id") and p.get("student_id") == page.get("student_id")), key=key)
    return not own or own[0]["id"] == page["id"]


def read_descriptor_tables(path: Path) -> dict:
    """The attainment-descriptor tables of a syllabus PDF, read by word positions (no AI, #110): found, none or a
    reading error – the teacher is told either way and confirms what was found before it counts."""
    if path.suffix.lower() != ".pdf":
        return {"descriptors_state": "none", "descriptor_tables": []}
    try:
        from . import syllabus_tables
        tables = syllabus_tables.find(vault.read_bytes(path))
    except Exception as e:  # a PDF PenPal cannot take apart: said, never silent
        return {"descriptors_state": "error", "descriptor_tables": [], "descriptors_error": str(e)[:200]}
    return {"descriptors_state": "found" if tables else "none", "descriptor_tables": tables,
            "descriptor_tables_found": tables, "descriptors_reader": syllabus_tables.READER}


def much_shorter(old: str, new: str) -> bool:
    """A new reading that leaves out much of a page's text (#226): with the real AI a full page once came back with half
    its words. A short page may change by a few words; from SHORTER_FROM words on, under SHORTER_SHARE of them is too few."""
    was = len(old.split())
    return was >= SHORTER_FROM and len(new.split()) < SHORTER_SHARE * was


def _move(old: Path, new: Path, what: str, report, **how) -> tuple[list[dict], Exception | None]:
    """Move one storage place. Returns what the teacher is told [{'key', 'p'}] and why it failed (None = it worked)."""
    from . import storage
    try:
        moved = storage.move_tree(old, new, lambda d, t: report(step="move", what=what, done=d, total=t), **how)
    except storage.MoveFailed as e:
        key = "act_places_split" if e.split else "act_places_partial"
        return [{"key": key, "p": {"n": e.stuck, "old": str(old), "new": str(new)}}], e
    except Exception as e:  # noqa: BLE001 – everything is as before
        return [{"key": "act_places_undone", "p": {"path": str(old)}}], e
    return [{"key": key, "p": {"n": moved[k], "path": str(where)}}
            for k, key, where in (("aside", "act_places_aside", new), ("left", "act_places_left", old)) if moved[k]], None


def move_library(chosen: str | None, report, move: bool = True) -> tuple[list[dict], Exception | None]:
    """The library is in another folder from now on (None: the default), its data moves along."""
    from . import storage
    old, new = library.root(), Path(chosen or storage.default_path("library"))
    if old.resolve() == new.resolve():
        return [], None

    # an encrypted library lies there and its key is here: it stays encrypted (#240). Looked up before anything is moved
    # into it, and kept with the note about the move
    going, on = {"from": str(old), "to": chosen}, config.load().get("library_moving") or {}
    if {k: on.get(k) for k in going} == going:
        lock_on = bool(on.get("encrypt"))
    else:
        lock_on = not config.load().get("encrypt") and vault.any_file(new, encrypted=True) and not vault.key_missing(new)
    said = [{"key": "enc_on_here", "p": {"path": str(new)}}] if lock_on else []

    def switch():
        config.update(library=chosen, library_moving=None, library_old=str(old),
                      **({"encrypt": True, "encrypt_todo": True} if lock_on else {}))
        library.version += 1
    if not instance.take(new):  # another PenPal works there – e.g. on another computer
        return [{"key": "act_places_in_use", "p": {"path": str(new)}}], BlockingIOError("library in use")
    if not move or not any(old.iterdir()):
        switch()
        instance.leave(old)
        return said, None
    report(step="move", what="library", done=0, total=1)
    config.update(library_moving=going | {"encrypt": lock_on})  # cut off: the next start goes on with it
    told, failed = _move(old, new, "library", report, lock=library._lock, switch=switch)
    if failed is None:
        config.update(library_old=None)
        instance.leave(old)
        with contextlib.suppress(OSError):
            old.rmdir()  # only when it is empty
        told = said + told
    elif not getattr(failed, "split", False):  # everything is still in the old place
        config.update(library_moving=None)
        instance.leave(new)
    return told, failed


def finish_move() -> list[dict]:
    """Before anything reads or writes the library at the start: a move cut off while folders were being renamed is
    finished – else part of the data would seem to be missing. (To another drive the old place is whole until the end:
    that goes on as a job.) Returns what the teacher is told."""
    from . import storage
    moving, root = config.load().get("library_moving"), library.root()
    if not moving or moving["from"] != str(root):
        storage.forget_move(root)
        return []
    new = Path(moving["to"] or storage.default_path("library"))
    if not storage.move_begun(root, new):  # nothing was moved yet, or the drive is not plugged in
        config.update(library_moving=None)
        return [{"key": "act_places_undone", "p": {"path": str(root)}}]
    if not storage.same_drive(root, new):
        return []
    told, failed = move_library(moving["to"], lambda **kw: None)
    if failed:
        log.error("move not finished: %s", failed)
    return told if failed else [{"key": "act_places_resumed", "p": {}}, *told]


class Runner:
    def __init__(self, emit):
        self.emit = emit
        self.q: queue.Queue = queue.Queue()
        self.current: dict | None = None
        self.cancel_flag = threading.Event()
        self.pause_flag = threading.Event()
        self.worker: int | None = None
        self.active: dict | None = None  # which model works right now, for what – shown in the activity bar
        self._hw: dict | None = None
        self.paused: list[dict] = self._load_paused()  # jobs halted by "Pause", first = the interrupted one
        # second lane: short work that needs no graphics card (Apple's text recognition, importing photos) runs
        # next to the AI instead of waiting behind a long AI job
        self.fast_q: queue.Queue = queue.Queue()
        self.fast_current: dict | None = None
        self.fast_cancel = threading.Event()
        self.fast_worker: int | None = None
        self._running: dict[int, dict] = {}  # thread → the job it runs (for done_before/mark_done/cancelled)
        self.turbo_thread: threading.Thread | None = None  # Handschrift-Turbo training: its own background run
        self._tried: dict[str, int] = {}  # learning tried with this many confirmed lines (see learn_when_idle)
        self._lost: list[dict] = []  # jobs dropped because they cannot be continued – told to the teacher
        self.turbo_cancel = threading.Event()
        self.ai_gate = threading.Lock()
        ollama.set_switch_hook(self._on_switch)
        self._clear_learning_leftovers()
        threading.Thread(target=self._loop, daemon=True).start()
        threading.Thread(target=self._fast_loop, daemon=True, name="penpal-fast").start()

    @staticmethod
    def _clear_learning_leftovers() -> None:
        """Learning writes pupils' lines and pages into a folder that is deleted afterwards. If PenPal ended while
        it learned (crash, power cut), the folder is still there: removed at the next start – nothing learns yet."""
        try:
            d = library.root() / ".turbo"
            for x in (d.iterdir() if d.is_dir() else ()):
                if x.is_dir():  # the learned models are files; every folder here is a leftover
                    shutil.rmtree(x, ignore_errors=True)
                    log.info("removed leftover learning folder %s", x.name)
        except OSError as e:
            log.warning("could not clear leftover learning folders: %s", e)

    # ------------------------------------------------------------ which model works – said out loud

    def hw(self) -> dict:
        if self._hw is None:
            from . import hardware
            self._hw = hardware.detect()
        return self._hw

    def _on_switch(self, prev: str | None, new: str):
        """Called before PenPal sends work to a model other than the last one. Tells the teacher which model now
        works and for what; models of the other jobs that do not fit into the memory together with it are unloaded
        first (otherwise the engine would squeeze the new one partly onto the processor – much slower), and the
        teacher is told why."""
        s = config.load()
        norm = ollama._norm
        eff = config.effective_models(s)
        roles = [r for r in (*config.ROLES, "opinion") if eff[r][0] and norm(eff[r][0]) == new]
        if not roles:
            return  # e.g. a model being tried out during setup
        key = eff[roles[0]][1]
        loaded = {norm(m.get("name", "")) for m in ollama.loaded()}
        info = {"type": "ai_model", "roles": roles, "role": roles[0], "name": catalog.name_of(key, new),
                "loading": new not in loaded, "separate": len({norm(n) for n, _ in eff.values() if n}) > 1}
        if info["loading"]:
            gone = []
            for other, okey in {norm(n): k for n, k in eff.values() if n and norm(n) != new}.items():
                if other in loaded and not catalog.fits_together(self.hw(), key, okey):
                    log.info("model swap: %s → %s (do not fit at once)", other, new)
                    ollama.unload(other)
                    gone.append(catalog.name_of(okey, other))
            if gone:
                info["swap"] = {"from": " + ".join(gone), "mem": catalog.memory_gb(self.hw()), "accel": self.hw().get("accel")}
        self.active = info
        self.emit(info)

    # ------------------------------------------------------------ queue

    # jobs that must not be halted halfway and taken up later (files being encrypted or moved)
    NO_PAUSE = {"encrypt", "places"}
    # jobs that fix their work list when they start: asked again while running (e.g. a second batch of photos
    # attached), they run once more afterwards – a second run that finds nothing new ends at once
    REFILL = {"transcribe_pages", "write_feedback_blocks"}

    def submit(self, kind: str, label: str, fn, *args, background: bool = False, unique: bool = False,
               lane: str = "ai") -> str | None:
        """Queue a job. background=True: work ahead – never queued twice, and it gives way (stops, to be
        resumed later) as soon as the teacher asks for anything else. unique=True: the same job (kind and
        arguments) is not queued again while it is waiting or running."""
        jobs = [self.current or {}, *list(self.q.queue)]
        # paused: PenPal does not start working ahead by itself. (After a stop it does again as soon as the teacher
        # opens an assignment or changes something – a stop ends what runs, it does not switch the AI off.)
        if background and (self.paused or any(t.get("background") for t in jobs)):
            return None
        if unique and any(t.get("kind") == kind and t.get("args") == args for t in jobs):
            return None
        # the same job again while it still waits or runs (a double click, a button pressed twice): not taken a second
        # time – the teacher gets a short note instead
        lanes = [*jobs, self.fast_current or {}, *list(self.fast_q.queue)]
        same = next((t for t in lanes if t.get("args") == args and t.get("name") == getattr(fn, "__name__", "")
                     and not t.get("background")), None)
        running = same is not None and (same is self.current or same is self.fast_current)
        if same and running and same["name"] in self.REFILL:
            same = next((t for t in lanes if t is not self.current and t is not self.fast_current and t.get("args") == args
                         and t.get("name") == same["name"]), None)  # a follow-up already waits: that one covers it
            running = False
        if same and not background:
            self.emit({"type": "notice", "key": "jq_dup", "what": same.get("name", ""), "kind": same.get("kind", ""),
                       "state": "running" if running else "waiting"})
            return same["id"]
        tid = library.new_id()
        if lane == "fast":
            self.fast_q.put(self._task(tid, kind, label, fn, args) | {"lane": "fast"})
            self.emit({"type": "task", "id": tid, "kind": kind, "label": label, "state": "queued", "lane": "fast"})
            self._queue_changed()
            return tid
        self._put(self._task(tid, kind, label, fn, args, background))
        self.emit({"type": "task", "id": tid, "kind": kind, "label": label, "state": "queued",
                   "queued": self.q.qsize()})
        self._queue_changed()
        return tid

    def _task(self, tid, kind, label, fn, args, background=False, done=(), asked=None) -> dict:
        name = getattr(fn, "__name__", "")
        subject = jobs.describe(fn, args)
        resumable = getattr(fn, "__self__", None) is self and kind not in self.NO_PAUSE and _plain(args)
        return {"id": tid, "asked": asked or time.time(), "kind": kind, "label": label, "fn": fn, "args": args, "background": background,
                "resume": {"fn": name, "args": list(args)} if resumable else None, "done": set(done),
                "name": name, "about": subject, **{k: subject[k] for k in ("context", "count", "who")}}

    # ------------------------------------------------------------ the queue, visible to the teacher

    def queue_info(self) -> list[dict]:
        """What the AI works on now and what it will do next, in that order."""
        cur, fast = self.current, self.fast_current
        rows = (([cur | {"state": "running"}] if cur else []) + [t | {"state": "waiting"} for t in list(self.q.queue)]
                + ([fast | {"state": "running"}] if fast else []) + [t | {"state": "waiting"} for t in list(self.fast_q.queue)])
        return [{"id": t["id"], "kind": t["kind"], "fn": t.get("name", ""), "context": t.get("context", ""),
                 "count": t.get("count"), "background": t.get("background", False), "state": t["state"],
                 "moved": bool(t.get("moved")), "size": job_size(t), "lane": t.get("lane", "ai"), "who": t.get("who")} for t in rows]

    def _put(self, task: dict) -> None:
        """Into the queue at its place: small jobs before large ones (if the teacher keeps that rule on), never in
        front of a job the teacher moved by hand, work ahead always last."""
        small_first = config.load().get("queue_small_first", True)
        with self.q.mutex:
            jobs = self.q.queue
            i = len(jobs)
            if not task.get("background"):
                start = max((k + 1 for k, t in enumerate(jobs) if t.get("moved")), default=0)
                i = next((k for k in range(start, len(jobs)) if jobs[k].get("background")
                          or (small_first and job_size(jobs[k]) > job_size(task))), len(jobs))
            jobs.insert(i, task)
            self.q.unfinished_tasks += 1
            self.q.not_empty.notify()

    def resort(self) -> None:
        """The rule 'small jobs first' was switched on: line the waiting jobs up again – jobs the teacher moved keep
        their place, work ahead stays last."""
        if not config.load().get("queue_small_first", True):
            return
        with self.q.mutex:
            jobs, out, seg = list(self.q.queue), [], []
            for t in jobs + [None]:
                if t is None or t.get("moved") or t.get("background"):
                    out += sorted(seg, key=job_size)  # stable: equal sizes keep their order
                    seg = []
                    if t is not None:
                        out.append(t)
                else:
                    seg.append(t)
            self.q.queue.clear()
            self.q.queue.extend(out)
        self._queue_changed()

    def move(self, tid: str, to: int) -> bool:
        """The teacher puts a waiting job at another place (0 = next). It stays there: new jobs, small or not,
        line up behind it."""
        with self.q.mutex:
            jobs = self.q.queue
            k = next((k for k, t in enumerate(jobs) if t["id"] == tid), None)
            if k is None:
                return False
            t = jobs[k]
            del jobs[k]
            jobs.insert(max(0, min(to, len(jobs))), t)
            t["moved"] = True
        self._queue_changed()
        return True

    def _queue_changed(self):
        self.emit({"type": "queue", "jobs": self.queue_info()})

    def remove(self, tid: str) -> bool:
        """Take one waiting job out of the queue (the running one is stopped with cancel)."""
        with self.q.mutex:
            hit = [t for t in self.q.queue if t["id"] == tid]
            for t in hit:
                self.q.queue.remove(t)
                self.q.unfinished_tasks -= 1
        for t in hit:
            self.emit({"type": "task", "id": t["id"], "kind": t["kind"], "label": t["label"], "state": "dropped"})
        self._queue_changed()
        return bool(hit)

    def cancel(self):
        """Stop: the running job ends at once (also while a model loads or reads a photo); jobs still waiting are
        dropped – 'Stop' means the AI stops, not that the next job starts. What is finished stays saved."""
        self.cancel_flag.set()
        self.fast_cancel.set()
        self.turbo_cancel.set()
        if (self.turbo_thread and self.turbo_thread.is_alive()) or readers.turbo.lock.locked():
            readers.turbo.stop()  # ends a running training or second reading at once
        self._drop_queue()
        while True:
            try:
                t = self.fast_q.get_nowait()
            except queue.Empty:
                break
            self.emit({"type": "task", "id": t["id"], "kind": t["kind"], "label": t["label"], "state": "dropped", "lane": "fast"})
        if self.worker:
            ollama.abort(self.worker)

    def pausable(self) -> bool:
        cur = self.current
        return bool(cur and cur.get("resume"))

    def pause(self) -> bool:
        """Pause: like a stop, but PenPal notes how far the job got (and what was waiting) and takes it up again
        with resume() – also after PenPal was closed. The graphics memory is freed meanwhile."""
        cur = self.current
        if cur and not cur.get("resume"):
            return False
        waiting = self._drop_queue(keep=True)
        self.paused += waiting
        if cur:
            self.pause_flag.set()
            if self.worker:
                ollama.abort(self.worker)
        else:
            self._paused_changed()
        return True

    def keep_on_exit(self, wait: float = 8.0) -> int:
        """PenPal is being closed while work runs (the teacher has to leave): the running job – with how far it got –
        and the waiting ones are kept like a pause, so at the next start they can be continued from there. Work ahead
        in the background is not kept (it starts again by itself). The running job is told to stop first and given a
        moment to finish the piece it is on: only then its record is taken – what it saved counts as done, nothing
        is done twice. Returns how many jobs were kept."""
        running = [t for t in (self.current, self.fast_current) if t]
        self._closing = True  # what is dropped now is noted for the next start, not told to a closing window
        waiting = self._drop_queue(keep=True)
        while True:  # the fast lane's waiting jobs too
            try:
                t = self.fast_q.get_nowait()
            except queue.Empty:
                break
            if t.get("resume") and not t.get("background"):
                waiting.append(self._record(t))
        self.cancel_flag.set()
        self.fast_cancel.set()
        self.turbo_cancel.set()
        if self.worker:
            ollama.abort(self.worker)
        readers.turbo.stop()  # a reading or learning Turbo ends with PenPal (learning starts again when it is due)
        t0 = time.time()
        while time.time() - t0 < wait and any(t is self.current or t is self.fast_current for t in running):
            time.sleep(0.05)
        recs = [self._record(t) for t in running if t.get("resume") and not t.get("background")] + waiting
        self._lost += [{"kind": t["kind"], "fn": t.get("name", ""), "context": t.get("context", "")}
                       for t in running if not t.get("resume") and not t.get("background")]
        self._tell_lost(at_exit=True)
        n = sum(self._keep_record(r | {"on_exit": True}, front=False) for r in recs)
        if n:
            self._paused_changed()
        return n

    def _keep_record(self, rec: dict, front: bool = True) -> bool:
        """Add a pause record – the same job (function and arguments) is never kept twice; what both know as done
        is put together."""
        for old in self.paused:
            if old.get("fn") == rec.get("fn") and old.get("args") == rec.get("args"):
                old["done"] = sorted(set(old.get("done") or ()) | set(rec.get("done") or ()))
                return False
        self.paused.insert(0, rec) if front else self.paused.append(rec)
        return True

    def halt(self) -> None:
        """A part the running job needs was switched off: the job is paused if it can be (else ended – what is
        finished stays saved) and the waiting ones are set aside with it, so nothing starts again behind the switch.
        Everything set aside can be continued in the status bar."""
        cur = self.current
        for rec in self._drop_queue(keep=True):
            self._keep_record(rec, front=False)
        if cur:
            (self.pause_flag if cur.get("resume") else self.cancel_flag).set()
            if self.worker:
                ollama.abort(self.worker)
            if readers.turbo.lock.locked() and not self.turbo_training():
                readers.turbo.stop()
        self._paused_changed()

    def stop_current(self) -> bool:
        """End only the job that runs now – the waiting ones stay (a module was switched off under it). What is
        finished stays saved."""
        cur = self.current
        if not cur:
            return False
        self.cancel_flag.set()
        if self.worker:
            ollama.abort(self.worker)
        if readers.turbo.lock.locked():
            readers.turbo.stop()
        return True

    def resume(self) -> bool:
        if not self.paused:
            return False
        jobs, self.paused = self.paused, []
        self._paused_changed()
        for j in jobs:
            fn = getattr(self, j["fn"], None)
            if fn is None:
                continue
            tid = library.new_id()
            self.q.put(self._task(tid, j["kind"], j["label"], fn, tuple(j["args"]), done=j.get("done") or (),
                                  asked=j.get("asked") or j.get("at")))
            self.emit({"type": "task", "id": tid, "kind": j["kind"], "label": j["label"], "state": "queued",
                       "queued": self.q.qsize(), "resumed": True})
        self._queue_changed()
        return True

    def discard_paused(self) -> None:
        self.paused = []
        self._paused_changed()

    def _drop_queue(self, keep: bool = False) -> list[dict]:
        """Empty the waiting list; keep=True returns the resumable jobs as pause records."""
        kept = []
        while True:
            try:
                t = self.q.get_nowait()
            except queue.Empty:
                break
            if keep and t.get("resume") and not t.get("background"):
                kept.append(self._record(t))
            elif keep and not t.get("background"):  # cannot be continued later: said, never dropped silently
                self._lost.append({"kind": t["kind"], "fn": t.get("name", ""), "context": t.get("context", "")})
            self.emit({"type": "task", "id": t["id"], "kind": t["kind"], "label": t["label"],
                       "state": "paused" if keep else "dropped"})
        self._queue_changed()
        self._tell_lost()
        return kept

    # Work that had to be dropped because it cannot be continued (waiting when a pause, a switch or PenPal's end
    # came): the teacher is told – at once, or at the next start (lost.json in the data folder).
    def _lost_file(self) -> Path:
        return library.root() / "lost.json"

    def _tell_lost(self, at_exit: bool = False) -> None:
        if not self._lost or (getattr(self, "_closing", False) and not at_exit):
            return
        if at_exit:
            try:
                vault.write_text(self._lost_file(), json.dumps(self._lost, ensure_ascii=False))
            except Exception as e:  # noqa: BLE001
                log.warning("dropped jobs not noted: %s", e)
        else:
            self.emit({"type": "lost", "jobs": self._lost})
        log.info("jobs dropped (cannot be continued): %s", [j["fn"] or j["kind"] for j in self._lost])
        self._lost = []

    def lost_at_exit(self) -> list[dict]:
        """What the last closing of PenPal had to drop – read once (for the note at the start)."""
        f = self._lost_file()
        try:
            jobs = json.loads(vault.read_text(f)) if f.exists() else []
            f.unlink(missing_ok=True)
            s = config.load()  # what is taken up again at the start (#240)
            going_on = {k for k, on in (("encrypt", s.get("encrypt_todo")), ("places", s.get("library_moving"))) if on}
            return [j for j in jobs if j["kind"] not in going_on]
        except Exception as e:  # noqa: BLE001
            log.warning("note about dropped jobs not readable: %s", e)
            return []

    @staticmethod
    def _record(t: dict) -> dict:
        return {"kind": t["kind"], "label": t["label"], **t["resume"], "done": sorted(t.get("done") or ()),
                "asked": t["asked"], "at": time.time()}

    def resume_as(self, owner: str, fn: str, *args):
        """A job tells how it is taken up after a pause from where it is now (e.g. the file is read – go on with
        understanding it, instead of storing it again). Only the job that runs as a whole (owner) decides."""
        cur = self._mine()
        if cur and cur.get("resume") and getattr(cur["fn"], "__name__", "") == owner and _plain(args):
            cur["resume"] = {"fn": fn, "args": list(args)}

    def _log(self, assignment_id: str | None, key: str, tab: str = "", **params) -> None:
        """What a job finished, with its numbers ('3 assessments prepared'): kept with the assignment (tab dot, 'new'
        list) and said in the status bar when the job ends – also when it was stopped ('until then: …')."""
        if assignment_id:
            library.log_ai(assignment_id, key, tab, **params)
        self._say(assignment_id, key, tab, **params)

    def _say(self, assignment_id: str | None, key: str, tab: str = "", **params) -> None:
        """Told at the end of the job and kept as a notice – with the names, which the window hides when they are hidden."""
        cur = self._mine()
        if cur is not None:
            cur.setdefault("said", []).append({"key": key, "p": params, "aid": assignment_id, "tab": tab})

    def mark_done(self, key: str):
        """One piece of the running job is finished and saved (a page, a pupil …) – after a pause it is skipped."""
        cur = self._mine()
        if cur:
            cur["done"].add(key)

    def done_before(self, key: str) -> bool:
        cur = self._mine()
        return bool(cur) and key in cur["done"]

    def _mine(self) -> dict | None:
        """The job the calling thread works on (the AI lane or the fast lane)."""
        return self._running.get(threading.get_ident(), self.current)

    def _asked(self) -> float:
        """When the teacher asked for this job – also after a pause; without a queue: now."""
        return (self._mine() or {}).get("asked") or time.time()

    # the pause records live with the data: a paused job is still there after PenPal was closed
    @staticmethod
    def _paused_file() -> Path:
        return library.root() / "paused.json"

    def _load_paused(self) -> list[dict]:
        """Unreadable → set aside as paused-unreadable-<time>.json (never deleted by the next save) and the teacher is
        told (#31)."""
        self.paused_problem = None
        self._paused_keep = vault.key_missing(library.root())  # not damaged: read again when the key is there (#240)
        if self._paused_keep:  # also True when a damaged file could not be set aside – never overwritten or deleted
            return []
        f = self._paused_file()
        try:
            return json.loads(vault.read_text(f)) if f.exists() else []
        except Exception as e:
            log.warning("paused jobs not readable: %s", e)
            try:
                f.replace(f.with_name(f"paused-unreadable-{time.strftime('%Y%m%d-%H%M%S')}.json"))
                self.paused_problem = "err_paused_unreadable"
            except OSError as e2:
                log.warning("unreadable paused jobs not set aside: %s", e2)
                self._paused_keep = True
                self.paused_problem = "err_paused_kept"
            return []

    def paused_again(self) -> None:
        """The key for the encrypted data was loaded: the pause list can be read now."""
        self.paused = self._load_paused() + self.paused

    def _paused_changed(self):
        try:
            f = self._paused_file()
            if getattr(self, "_paused_keep", False):
                raise OSError("damaged pause list kept as it is")  # → 'not saved', the damaged file stays
            if self.paused:  # written whole or not at all – also when PenPal is closing
                tmp = f.with_suffix(".tmp")
                vault.write_text(tmp, json.dumps(self.paused, ensure_ascii=False))
                tmp.replace(f)
            else:
                f.unlink(missing_ok=True)
        except Exception as e:
            log.warning("paused jobs not saved: %s", e)
            self.paused_problem = "err_paused_not_saved"  # the teacher is told – the pause would not survive a restart
        self.emit({"type": "paused", "jobs": self.paused_info(), "problem": self.paused_problem})
        self.paused_problem = None

    def take_paused_problem(self) -> str | None:
        """A problem found while loading the pause list – said once to the window, then forgotten."""
        p, self.paused_problem = self.paused_problem, None
        return p

    def paused_info(self) -> list[dict]:
        return [{"kind": j["kind"], "label": j["label"], "at": j.get("at"), "done": len(j.get("done") or ()),
                 "on_exit": bool(j.get("on_exit"))} for j in self.paused]

    def busy(self) -> dict | None:
        cur = self.current  # read once: the worker thread may set it to None at any moment
        return cur and {k: cur[k] for k in ("id", "kind", "label")}

    def _loop(self):
        self.worker = threading.get_ident()
        while True:
            task = self.q.get()
            self.current = task
            self._running[self.worker] = task
            self.cancel_flag.clear()
            self.pause_flag.clear()
            ollama.clear_abort(self.worker)
            t0 = time.time()
            ev = {"type": "task", "id": task["id"], "kind": task["kind"], "label": task["label"]}
            self.emit(ev | {"state": "running", "pausable": bool(task.get("resume"))})
            self._queue_changed()
            stopped = False
            report = steptimes.Timed(lambda ev=ev, **kw: self.emit(ev | {"state": "running"} | kw))
            try:
                with self.ai_gate:  # held by the setup while it tries another AI engine: the job waits and then uses that
                    task["fn"](report, *task["args"])
                report.end(not self.cancel_flag.is_set() and not self.pause_flag.is_set())
                # ended early because of a stop or pause (a background job that gave way to the teacher is 'done')
                stopped = self.cancel_flag.is_set() or (self.pause_flag.is_set() and task.get("hit", False))
                end = {"state": "done"}
            except ollama.Cancelled:
                stopped, end = True, {"state": "cancelled"}
            except ollama.OllamaError as e:
                log.error("task %s failed: %s", task["kind"], e)
                end = {"state": "error", "key": e.key, "detail": e.detail}
            except Exception as e:
                log.exception("task %s crashed", task["kind"])
                end = {"state": "error", "key": "err_unexpected", "detail": repr(e)}
            finally:
                self.current = None
                self._running.pop(self.worker, None)
                ollama.clear_abort(self.worker)
            if self.pause_flag.is_set() and stopped and end["state"] != "error":
                self._keep_record(self._record(task))
                self._paused_changed()
                end = {"state": "paused"}
            elif self.pause_flag.is_set():  # finished just as the pause was asked for: only the waiting jobs wait
                self._paused_changed()
            elif stopped and end["state"] == "done":
                end = {"state": "cancelled"}
            self.emit(ev | end | {"seconds": round(time.time() - t0), "summary": task.get("said") or []})
            self._queue_changed()
            if end["state"] == "paused":  # after telling the interface – freeing memory can take a moment
                ollama.unload_used()  # paused: the graphics memory is free for other programs meanwhile

    def _fast_loop(self):
        """The fast lane: one short job after the other, next to the AI. A stop ends it too; nothing to pause."""
        self.fast_worker = threading.get_ident()
        while True:
            task = self.fast_q.get()
            self.fast_current = task
            self._running[self.fast_worker] = task
            self.fast_cancel.clear()
            ev = {"type": "task", "id": task["id"], "kind": task["kind"], "label": task["label"], "lane": "fast"}
            self.emit(ev | {"state": "running"})
            self._queue_changed()
            t0 = time.time()
            report = steptimes.Timed(lambda ev=ev, **kw: self.emit(ev | {"state": "running"} | kw))
            try:
                task["fn"](report, *task["args"])
                report.end(not self.fast_cancel.is_set())
                end = {"state": "cancelled" if self.fast_cancel.is_set() else "done"}
            except Exception as e:  # noqa: BLE001
                log.exception("fast job %s crashed", task["kind"])
                end = {"state": "error", "key": "err_unexpected", "detail": repr(e)}
            finally:
                self.fast_current = None
                self._running.pop(self.fast_worker, None)
            self.emit(ev | end | {"seconds": round(time.time() - t0), "summary": task.get("said") or []})
            self._queue_changed()

    def cancelled(self) -> bool:
        """Stop or pause requested – or a background 'work ahead' job that gives way to a request of the teacher."""
        if threading.get_ident() == self.fast_worker:
            return self.fast_cancel.is_set()
        if self.turbo_thread and threading.get_ident() == self.turbo_thread.ident:
            return self.turbo_cancel.is_set()
        cur = self.current
        hit = self.cancel_flag.is_set() or self.pause_flag.is_set() or bool(cur and cur.get("background") and not self.q.empty())
        if hit and cur is not None:
            cur["hit"] = True  # the job noticed the stop: it ends early (and is taken up again after a pause)
        return hit

    # ------------------------------------------------------------ encryption, storage places

    @jobs.about()
    def convert_library(self, report, on: bool, going_on: bool = False):
        """Encrypt or decrypt every stored file. going_on: cut off before, taken up again."""
        if not going_on:
            library.snapshot("before-encryption")
        if on:
            vault.create_key()
        config.update(encrypt=on, encrypt_todo=True)  # noted first: cut off here or later, the next start goes on with it
        n, failed = vault.convert_all(library.root(), on, lock=library._lock,
                                      progress=lambda i, total: report(step="encrypt", i=i, n=total, on=on))
        names = ", ".join(failed[:5]) + (" …" if len(failed) > 5 else "")
        if failed:  # said once; the switch counts all the same – a file that can never be converted must not block it
            log.warning("not converted: %s", failed)
            engines.tell("enc_failed", {"n": len(failed), "files": names})
        config.update(encrypt_todo=False, encrypt_failed=len(failed))
        report(step="encrypt_done", n=n, on=on, failed=len(failed), files=names, refresh=True)

    @staticmethod
    def _tell_all(told: list[dict], failed: Exception | None) -> None:
        for x in told:
            engines.tell(x["key"], x["p"])
        if failed:
            raise failed

    @jobs.about()
    def apply_places(self, report, places: dict, move: bool = True):
        """places: {kind: path or None (= default)}. library/models: the data moves along (move=True);
        output: new handouts go there; ollama: where the engine will be installed."""
        from . import storage
        s = config.load()
        if "ollama" in places:
            config.update(ollama_dir=places["ollama"] or None)
        if "output" in places:
            config.update(output_dir=places["output"] or None)
        if "library" in places:
            self._tell_all(*move_library(places["library"], report, move))
            if config.load().get("encrypt_todo"):  # what came along readable
                self.submit("encrypt", "encrypt", self.convert_library, bool(config.load().get("encrypt")), True, unique=True)
        if "models" in places:
            new = places["models"]
            old = storage.models_dir()
            if (new or "") != (s.get("models_dir") or "") and not storage.system_service():
                target = Path(new) if new else storage.default_models_dir()
                running = ollama.is_running()
                if move and old.exists() and any(old.iterdir()) and old.resolve() != target.resolve():
                    ollama.stop(log.info)
                    report(step="move", what="models", done=0, total=1)
                    self._tell_all(*_move(old, target, "models", report))
                elif running:
                    ollama.stop(log.info)
                config.update(models_dir=new or None)
                ollama.remember_models_dir()
                if running or move:
                    try:
                        ollama.start(log.info)
                    except ollama.OllamaError as e:  # not installed yet (first setup) – it starts later
                        log.info("engine not started after moving the models: %s", e)
        report(step="places_done", refresh=True)

    # ------------------------------------------------------------ helpers

    @staticmethod
    def model() -> str:
        m = config.load().get("model")
        if not m:
            raise ollama.OllamaError("err_not_installed", "no model configured")
        return m

    @classmethod
    def read_model(cls, keep: bool = True) -> str:
        """Reading handwriting may use its own model – one that leaves the pupils' mistakes as they are (language
        assessed, keep=True) or one that reads the content fast and well (keep=False). Judging uses model()."""
        return config.effective_models()["read" if keep else "read_fix"][0] or cls.model()

    def _wake(self, report, model: str | None = None):
        report(step="engine")
        ollama.start(log.info)
        report(step="loading")
        ollama.warm_up(model or self.model())

    # ------------------------------------------------------------ photos → pages → texts

    @jobs.about(assignment="assignment_id", pupil="student_id", files="paths")
    def import_photos(self, report, assignment_id: str, paths: list[str], student_id: str | None = None,
                      assign: dict | None = None):
        self._import(report, assignment_id, paths, student_id, assign)
        if self.cancelled():  # halted while taking the files over: the rest is imported when the job goes on
            return
        self.resume_as("import_photos", "transcribe_pages", assignment_id)  # after a pause: read on, do not import twice
        self.transcribe_pages(report, assignment_id)

    @jobs.about(assignment="assignment_id", pupil="student_id", files="paths")
    def import_fast(self, report, assignment_id: str, paths: list[str], student_id: str | None = None,
                    assign: dict | None = None):
        """Fast lane (Mac): store the photos, Apple reads every page, pages with a name go to their pupil – all without
        the AI, next to whatever the AI is doing. Then the AI's part is queued: checking Apple's reading, reading what
        Apple could not, comparing handwriting for pages without a name."""
        self._import(report, assignment_id, paths, student_id, assign)
        if self.cancelled():  # Stop means stop: no reading, and no AI work queued behind the teacher's back
            return
        a = library.get_assignment(assignment_id)
        todo = [p for p in a["pages"] if p.get("status") != "read"]
        done = self._read_fast(report, assignment_id, todo, self._keep(a)) if todo else []
        self.sort(report, assignment_id, ai=False)
        if self.cancelled():
            return
        rest = [p["id"] for p in todo if p["id"] not in done]
        if rest:
            # what the teacher types into a page while this job waits stays (#234)
            seen = {p["id"]: [library.text_hash(p.get("text", "")), True, True] for p in todo if p["id"] in rest}
            self.submit("read", "read", self.transcribe_pages, assignment_id, rest, True, seen)
        if done and config.load().get("ai_recheck", True):
            self.submit("recheck", "recheck", self.recheck_pages, assignment_id, done)
        elif not rest and library.progress(library.get_assignment(assignment_id))["unsorted"]:
            self.submit("sort", "sort", self.sort, assignment_id)

    def _import(self, report, assignment_id: str, paths: list[str], student_id: str | None = None,
                assign: dict | None = None):
        """student_id: all pages go to this pupil (the files were dropped on the pupil) – kept like the teacher's
        own assignment. assign = {file: pupil}: the teacher chose the pupil file by file when uploading."""
        report(step="import", i=0, n=0, name="")
        listed = {x["id"] for x in library.get_class(library.get_assignment(assignment_id)["class_id"])["students"]}
        chosen = {str(Path(k).resolve()): v for k, v in (assign or {}).items() if v in listed}
        whose = lambda f: chosen.get(str(Path(f).resolve())) or student_id
        if left := transcribe.left_out(paths, typed.WORK_TYPES):
            report(step="import_skipped", name=", ".join(f.name for f in left))
        docs = typed.find(paths)  # typed work (Word, text, PDF with text): taken over as written, never read by the AI
        if docs:
            self._import_typed(report, assignment_id, docs, whose)
        skip = {d.resolve() for d in docs}
        # every file – and every page of a PDF (e.g. a class set from the copier) – is marked once it is stored: after
        # a pause or closing PenPal the import goes on with the next one, nothing is missing and nothing comes twice
        items = []
        for src in transcribe.find_scans(paths):
            if src.resolve() in skip:
                continue
            pages = transcribe.scan_pages(src)
            if pages is None:
                report(step="import_fail", name=src.name)
                continue
            items += [(f"imp:{src.resolve()}#{k}", f, whose(src)) for k, f in enumerate(pages)]
        try:
            for i, (key, f, sid) in enumerate(items):
                if self.done_before(key):
                    continue
                if self.cancelled():
                    break
                report(step="import", i=i, n=len(items), name=f.name)
                try:
                    jpeg = transcribe.normalise_photo(f)
                except Exception as e:
                    log.warning("cannot open %s: %s", f, e)
                    report(step="import_fail", name=f.name)
                    continue
                with library.editing(assignment_id) as a:  # page by page: edits made during the import stay
                    page = library.add_page(a, f, jpeg)
                    if sid:
                        page.update(student_id=sid, sorted_by="teacher")
                self.mark_done(key)
        finally:
            transcribe.drop_pdf_pages([f for _, f, _ in items])
        took = sum(1 for key, _, _ in items if self.done_before(key)) + sum(1 for f in docs if self.done_before(f"imp:{Path(f).resolve()}"))
        if took:
            self._log(None, "act_imported_n", n=took)
        report(step="imported", n=len(items) + len(docs), refresh=True)

    def _import_typed(self, report, assignment_id: str, docs: list[Path], whose=lambda f: None):
        """One page per document page, already 'read'. The pupil: the name in the text (found when sorting), else
        the file name ('Lena Schmidt.docx'). Typed pages never take part in the handwriting comparison."""
        students = library.get_class(library.get_assignment(assignment_id)["class_id"])["students"]
        report(step="import", i=0, n=len(docs), name=docs[0].name if docs else "")
        laid_out = typed.layout(docs)  # all Word files laid out in one go: pages as in Word
        for i, f in enumerate(docs):
            key = f"imp:{Path(f).resolve()}"
            if self.done_before(key):  # taken over before a pause or closing
                continue
            if self.cancelled():
                break
            report(step="import", i=i, n=len(docs), name=f.name)
            pages = laid_out.get(f)
            if not pages:
                report(step="import_fail", name=f.name)
                continue
            student_id = whose(f)  # dropped on a pupil or chosen in the upload dialog – else the file name decides
            sid, conf = (student_id, 1.0) if student_id else assess.match_student(typed.name_hint(f), students)
            doc = library.new_id()  # the pages of this file stay together (sorting, moving to another pupil)
            with library.editing(assignment_id) as a:  # one file at once – never half of it
                for k, (text, shot) in enumerate(pages):
                    page = library.add_page(a, f, shot)
                    page.update(text=text, lines=None, status="read", read_by="typed", typed=True, doc=doc, doc_page=k,
                                context_checked=True)  # the pupil's own spelling: no misreadings to fix
                    if sid:
                        page.update(student_id=sid, sorted_by="teacher" if student_id else "file", confidence=conf, match=None)
            self.mark_done(key)

    @staticmethod
    def _keep(a: dict) -> bool:
        """Language not assessed in this task → the pupils' spelling may be corrected while reading."""
        return config.load().get("keep_mistakes", True) and a["template"].get("language", {}).get("mark_errors", True) is not False

    @staticmethod
    def fast_reader() -> str | None:
        """Which fast reader this computer has (and the teacher kept on): 'apple' on a Mac, else the add-on
        'turbo' (Handschrift-Turbo) if installed and switched on, else None."""
        s = config.load()
        if s.get("apple_reader", True) and readers.apple_available():
            return "apple"
        if s.get("turbo_use", True) and readers.turbo_available():
            return "turbo"
        return None

    @staticmethod
    def _photo(assignment_id: str, p: dict) -> Path | None:
        """The picture of a page as it is now. None: the teacher deleted the page while it waited – the job skips it (#235)."""
        try:
            return photos.resolve({"kind": "page", "aid": assignment_id, "pid": p["id"]})[1]
        except photos.Gone:
            return None

    def _ai_read(self, report, best: Path, p: dict, keep: bool, read_rules: str) -> dict | None:
        """One page read by the AI model: text + position of every line, plain text as fallback."""
        img, size = transcribe.for_model(best, with_size=True)
        live = lambda s, pid=p["id"]: report(step="token", page=pid, text=s)
        res = transcribe.read_page_lines(self.read_model(keep), img, size, keep, on_text=live, cancel=self.cancelled, rules=read_rules)
        if res is None and not self.cancelled():
            report(step="retry", page=p["id"])
            res = transcribe.read_page(self.read_model(keep), img, keep, on_text=live, cancel=self.cancelled,
                                       on_retry=lambda: report(step="retry", page=p["id"]), rules=read_rules)
            res["lines"] = None
        return None if self.cancelled() else res

    @staticmethod
    def _typed_meanwhile(before: dict, page: dict) -> bool:
        """The teacher typed or corrected the page's text while it was being read: that text stays (#234)."""
        return (page.get("text") or "") != (before.get("text") or "")

    @staticmethod
    def _only_suggest(a: dict, page: dict) -> bool:
        """The text is the teacher's – checked, its assessment confirmed, typed into the page or corrected there: what the
        AI reads differently is shown as a suggestion, never put in (#234, ADR 0001). Ask when writing, not when a job starts."""
        by = page.get("read_by") or ""
        if by == "teacher" or library.settled(a["submissions"].get(page.get("student_id")) or {}):
            return True
        read = (page.get("readings") or {}).get(by.split("+")[0])
        if read is None:  # read by an older version: not known
            return False
        text = {"text": page.get("text") or ""}  # without the words PenPal put in itself: is it still what was read?
        for f in reversed(page.get("context_fixes") or []):
            if f.get("applied"):
                _swap(text, f["right"], f["wrong"], f.get("at"))
        return text["text"].split() != read.split()

    def _read_fast(self, report, assignment_id: str, todo: list[dict], keep: bool) -> list[str]:
        """The fast reader (Apple's text recognition or Handschrift-Turbo) reads every page first – seconds each,
        shown at once. Returns the pages it read."""
        a = library.get_assignment(assignment_id)
        lang = subjects.text_language(library.get_class(a["class_id"]))
        who = self.fast_reader()
        turbo_model = readers.reading_model()  # the trained model – or party, if chosen
        if who == "turbo":
            self._reading_first()
        done, kept, other = [], 0, 0
        for i, p in enumerate(todo):
            if self.cancelled() or self.fast_reader() != who:  # stopped – or the reader was switched off meanwhile
                break
            if (best := self._photo(assignment_id, p)) is None:
                continue
            report(step="read", i=i, n=len(todo), page=p["id"], name=p["original"], reader=who)
            try:
                jpeg = base64.b64decode(transcribe.for_model(best))
                res = readers.apple_read(jpeg, lang, keep) if who == "apple" else readers.turbo_read(jpeg, turbo_model)
            except Exception:  # noqa: BLE001 – the AI model reads this page instead
                log.exception("fast reader %s failed on %s", who, p["id"])
                continue
            with library._lock:
                a = library.get_assignment(assignment_id)
                page = next((x for x in a["pages"] if x["id"] == p["id"]), None)
                if page is None:
                    continue
                if self._typed_meanwhile(p, page):
                    if self._only_suggest(a, page):
                        kept += 1
                    else:  # read by the other lane meanwhile: nothing of the teacher's (#244)
                        other += 1
                    done.append(p["id"])
                    self.mark_done("page:" + p["id"])
                    continue
                page.update(lines_by="party" if (who == "turbo" and (turbo_model or "").startswith("party:")) else None)  # #147
                page.update(text=res["text"], lines=res["lines"], flag=None, status="read", read_by=who,
                            reader_conf=res["conf"], context_checked=False, context_fixes=[],
                            readings={who: res["text"]}, read_at={who: time.time()})  # each reader's own text – measured once confirmed
                library.save_assignment(a)
            self.mark_done("page:" + p["id"])
            done.append(p["id"])
            report(step="page_done", page=p["id"], refresh=True)
        if len(done) > kept + other:
            self._log(assignment_id, "act_read_apple_done" if who == "apple" else "act_read_turbo_done", "texts", n=len(done) - kept - other)
        if kept:
            self._log(assignment_id, "act_reread_kept", "texts", n=kept)
        return done

    # ------------------------------------------------------------ Handschrift-Turbo: training on confirmed lines

    @staticmethod
    def _lines(confirmed: bool) -> list[tuple[str, str, dict]]:
        """Lines with their place on the page: (assignment id, page id, line) – in every class, of the pages the
        teacher confirmed (True) or of those party read and the teacher has not confirmed yet (False)."""
        out = []
        for c in library.list_classes():
            for a in library.class_assignments(c["id"]):
                for p in a.get("pages", []):
                    checked = a["submissions"].get(p.get("student_id") or "", {}).get("transcript_status") == "checked"
                    if checked != confirmed or (not confirmed and p.get("lines_by") != "party"):
                        continue
                    out += [(a["id"], p["id"], l) for l in p.get("lines") or [] if l.get("box") and (l.get("text") or "").strip()]
        return out

    @staticmethod
    def turbo_lines() -> list[tuple[str, str, dict]]:
        """All confirmed lines – from texts the teacher marked as checked."""
        return Runner._lines(True)

    @staticmethod
    def party_lines() -> list[tuple[str, str, dict]]:
        """Lines party read on pages the teacher has not confirmed yet: Kraken learns from them too, but is measured
        on confirmed lines only (ADR 0001, addendum #147). Once confirmed, the teacher's version takes their place."""
        return Runner._lines(False)

    _scores_seen = (-1, {})

    def reader_scores(self) -> dict:
        """How well each reader read the pages the teacher confirmed (see readers.scoreboard) – counted again only
        after a change in the library."""
        if self._scores_seen[0] != library.version:
            pages = []
            for c in library.list_classes():
                for a in library.class_assignments(c["id"]):
                    for p in a.get("pages", []):
                        if p.get("readings") and a["submissions"].get(p.get("student_id") or "", {}).get(
                                "transcript_status") == "checked":
                            pages.append(p)
            Runner._scores_seen = (library.version, readers.scoreboard(pages))
        return self._scores_seen[1]

    _lines_seen = (-1, 0)  # (library.version, number of confirmed lines) – counted again only after a change

    def confirmed_lines(self) -> int:
        if self._lines_seen[0] != library.version:
            n = len(self.turbo_lines())
            Runner._lines_seen = (library.version, n)
        return self._lines_seen[1]

    def turbo_training(self) -> bool:
        return bool(self.turbo_thread and self.turbo_thread.is_alive())

    def turbo_due(self, every: int = TURBO_TRAIN_EVERY) -> bool:
        s = config.load()
        return (bool(s.get("turbo_use", True)) and readers.turbo_available()
                and self.confirmed_lines() - int(s.get("turbo_trained_lines") or 0) >= every)

    PARTY_IDLE_MIN = 5  # minutes without AI work before party learns: it takes the graphics card from the AI model

    def learn_when_idle(self, idle_minutes: float = 0.0) -> None:
        """Called every minute while nothing runs: learning that is due starts – the Turbo on the processor first,
        party on the graphics card after it, and only when the AI has had nothing to do for a few minutes (party
        needs the graphics memory the AI model sits in). Learning that failed is not tried again until there are new
        confirmed lines; learning that gave way to the teacher's work is."""
        if self.current or self.fast_current or self.paused or self.turbo_training():
            return
        n = self.confirmed_lines()
        if self._tried.get("turbo") != n and self.start_turbo_training():
            return
        if self._tried.get("party") != n and idle_minutes >= self.PARTY_IDLE_MIN:
            self.start_party_learning()

    def _reading_first(self) -> None:
        """The Turbo can do one thing at a time: a training (up to an hour) gives way to reading – it starts again
        later by itself."""
        if self.turbo_training():
            log.info("Handschrift-Turbo training gives way to reading")
            self.turbo_cancel.set()
            readers.turbo.stop()
            self.turbo_thread.join(15)

    def _own_words(self, feedback: dict, text: str, cls: dict, sid: str) -> dict:
        """The quotes in the AI's feedback with the pupil's own words; the teacher is told when one had to be left out."""
        feedback, lost = feedback_blocks.with_own_words(feedback, text, privacy._name_parts(cls))
        if lost:
            ollama.notice("nt_own_words", name=privacy.label(privacy.pseudonyms(cls).get(sid, 0)))
        return feedback

    @jobs.about(assignment="assignment_id")
    def write_feedback_blocks(self, report, assignment_id: str):
        """Building blocks the teacher added to the sheet after assessing: written for every assessed pupil that
        does not have them yet (one short AI call each); texts the teacher already wrote stay."""
        a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        tpl = a["template"]
        ids = lambda sub: feedback_blocks.ai_blocks(export.sheet_layout(tpl), language.for_ai(a, sub))  # noqa: E731
        todo = [(sid, [i for i in ids(sub) if not ((sub.get("assessment") or {}).get("feedback") or {}).get(i)])
                for sid, sub in a["submissions"].items() if sub.get("assessment") and sub.get("transcript")]
        todo = [(sid, need) for sid, need in todo if need and not self.done_before("blocks:" + sid)]
        if not todo:
            report(step="blocks_done", n=0)
            return
        self._wake(report)
        fb_lang, address = subjects.feedback_language(tpl, cls), tpl.get("address", "du")
        rules = learning.rules_text("feedback", cls["subject"])
        tpl_ai, _ = privacy.teacher_words_for_ai(tpl, None, privacy._name_parts(cls))  # the guidance without names (#59)
        n_done = 0
        for i, (sid, need) in enumerate(todo):
            if self.cancelled():
                return
            sub = a["submissions"].get(sid) or {}
            if not sub.get("assessment") or not sub.get("transcript"):  # its pages were deleted meanwhile
                continue
            report(step="blocks", i=i, n=len(todo))
            got = feedback_blocks.write(self.model(), privacy.mask_text(sub["transcript"], privacy._name_parts(cls)),
                                        privacy.mask_all(sub["assessment"].get("parts") or {}, privacy._name_parts(cls)), tpl_ai, need,
                                        fb_lang, address, rules, cancel=self.cancelled)
            if self.cancelled():  # stopped while writing: nothing half-done is kept, this pupil comes again
                return
            got = self._own_words(got, sub["transcript"], cls, sid)
            with library._lock:
                a = library.get_assignment(assignment_id)
                ass = (a["submissions"].get(sid) or {}).get("assessment")
                if ass is not None:
                    fb = ass.setdefault("feedback", {})
                    fb.update({k: v for k, v in got.items() if not fb.get(k)})
                    library.save_assignment(a)
                    n_done += 1
            self.mark_done("blocks:" + sid)
            report(step="page_done", refresh=True)
        report(step="blocks_done", n=n_done, refresh=True)

    def start_turbo_training(self, force: bool = False, every: int = TURBO_TRAIN_EVERY) -> bool:
        """Training runs next to everything else (processor, long): never in a queue where it would hold up reading
        or assessing. force=True: the teacher pressed 'Train now'. every: new confirmed lines needed."""
        if self.turbo_training():
            return False
        if not force and not self.turbo_due(every):
            return False
        self.turbo_cancel.clear()
        ev = {"type": "task", "id": "turbo", "kind": "turbo", "label": "turbo", "lane": "fast"}

        def run():
            self.emit(ev | {"state": "running"})
            self._tried["turbo"] = self.confirmed_lines()
            try:
                self.train_turbo(lambda **kw: self.emit(ev | {"state": "running"} | kw))
                end = {"state": "cancelled" if self.turbo_cancel.is_set() else "done"}
            except Exception as e:  # noqa: BLE001
                log.exception("Handschrift-Turbo training failed")
                end = {"state": "cancelled"} if self.turbo_cancel.is_set() else {"state": "error", "key": "err_unexpected", "detail": repr(e)}
            if end["state"] == "cancelled":  # stopped or gave way to reading: tried again when things are quiet
                self._tried.pop("turbo", None)
            self.emit(ev | end)
        self.turbo_thread = threading.Thread(target=run, daemon=True, name="penpal-turbo-train")
        self.turbo_thread.start()
        return True

    def train_turbo(self, report):
        """Handschrift-Turbo gets more accurate: the confirmed lines (and party's of pages not confirmed yet, #147) are cut out (only for the time of the training,
        in a folder that is deleted afterwards), the add-on trains on the processor, the result is kept only if it
        is at least as accurate as the model before."""
        import shutil
        import tempfile
        rows = self.turbo_lines()
        if len(rows) < 50:
            report(step="turbo_few", n=len(rows))
            return
        # #147: from Turbo stand 4 Kraken also learns party's lines of pages not confirmed yet – measured only on about
        # every tenth confirmed line, held out of the learning and always the same lines (chosen by page and place, so
        # new pages never turn a held line into a learnt one); an older Turbo cannot be given lines to measure on
        try:
            can_measure = int(readers.turbo_info().get("version") or 0) >= 4
        except ValueError:
            can_measure = False
        held = [r for r in rows if _held_out(r)] if can_measure else []
        if held:
            party = self.party_lines()
            learn = [r for r in rows if not _held_out(r)] + party
        else:
            party, learn = [], rows
        root = library.root() / ".turbo"
        root.mkdir(exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=root))
        try:
            data = []
            for k, (aid, pid, line) in enumerate(learn + held):
                if self.cancelled():
                    return
                if k % 50 == 0:
                    report(step="turbo_prep", i=k, n=len(rows))
                if (path := self._photo(aid, {"id": pid})) is None:
                    data.append("")  # keeps the place: the lines to learn come first, then those to measure on
                    continue
                png = tmp / f"{k:05d}.png"
                png.write_bytes(base64.b64decode(_line_crop(path, line["box"])))
                data.append(json.dumps({"image": str(png), "text": " ".join(line["text"].split())}, ensure_ascii=False))
            (tmp / "lines.jsonl").write_text("\n".join(filter(None, data[:len(learn)])), encoding="utf-8")
            msg = {"cmd": "train", "data": str(tmp / "lines.jsonl"), "out": str(tmp / "out")}
            if held:
                (tmp / "eval.jsonl").write_text("\n".join(filter(None, data[len(learn):])), encoding="utf-8")
                msg["eval"] = str(tmp / "eval.jsonl")
            report(step="turbo_train", n=len(rows))
            s = config.load()
            res = readers.turbo.ask(msg | {"base": s.get("turbo_model")}, on_progress=lambda r: report(step="turbo_train", n=len(rows)))
            if not res.get("ok"):
                report(step="turbo_failed", error=res.get("error"))
                return
            # never replace a better model with a worse one – both measured on the same held lines where the Turbo
            # can (#147), else against the figure of the model before
            fair = res.get("base_accuracy") is not None
            before = res["base_accuracy"] if fair else (s.get("turbo_accuracy") or 0)
            kept = res["accuracy"] >= before - 0.01
            if fair and not s.get("turbo_held_kept"):
                # the first time: the model before learnt the held lines itself and reads them too well – the new one
                # may stay up to 3 points below it if it reads clearly better (10 points) than the base model, which
                # never learnt any line. Once a model is kept this way, the comparison is strict (#147).
                kept = kept or (res["accuracy"] >= before - 0.03
                                and res["accuracy"] >= (res.get("start_accuracy") or 0) + 0.10)
            config.update(turbo_history=(s.get("turbo_history") or [])[-49:] + [  # how the Turbo improved (class report)
                {"at": time.time(), "accuracy": res["accuracy"] if kept else s.get("turbo_accuracy"), "tried": res["accuracy"],
                 "lines": len(rows), "party_lines": len(party), "kept": kept}])
            if kept:
                keep = root / f"model-{time.strftime('%Y%m%d-%H%M')}.safetensors"
                shutil.copy2(res["model"], keep)
                old = s.get("turbo_model")
                config.update(turbo_held_kept=fair or s.get("turbo_held_kept", False))
                config.update(turbo_model=str(keep), turbo_accuracy=res["accuracy"], turbo_trained_lines=len(rows),
                              turbo_trained_at=time.time())
                if old and Path(old).parent == root and Path(old) != keep:
                    Path(old).unlink(missing_ok=True)
            else:
                config.update(turbo_trained_lines=len(rows))
            report(step="turbo_done", acc=round(100 * res["accuracy"]), n=len(rows))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)  # the cut-out lines of pupils' work do not stay on disk

    # ------------------------------------------------------------ Grafikkarten-Lernpaket: party as a second reader

    def _turbo_ask(self, msg: dict, on_progress=None) -> dict | None:
        """A long request to the Turbo that a stop – or, for work ahead, the teacher's next request – can end: the
        Turbo is ended, a learning process with it. None = ended early."""
        box: dict = {}

        def run():
            try:
                box["r"] = readers.turbo.ask(msg, on_progress)
            except Exception as e:  # noqa: BLE001
                box["e"] = e
        th = threading.Thread(target=run, daemon=True, name="penpal-turbo-ask")
        th.start()
        while th.is_alive():
            th.join(0.5)
            if self.cancelled():
                readers.turbo.stop()
                th.join(10)
                return None
        if "e" in box:
            raise box["e"]
        return box["r"]

    @jobs.about(assignment="assignment_id", pupil="student_id")
    def second_read(self, report, assignment_id: str, student_id: str):
        """'Maybe overlooked?': party reads this pupil's handwritten pages once more on the graphics card. Wherever
        it reads a word differently from the text the teacher has, a suggestion appears with the others – never
        applied by itself (only replaced words count, no punctuation or capitals: see readers.recheck_fixes)."""
        spec = readers.second_reader()
        if not spec:
            report(step="second_none")
            return
        a = library.get_assignment(assignment_id)
        todo = [p for p in a["pages"] if p.get("student_id") == student_id and not p.get("typed") and (p.get("text") or "").strip()
                and not self.done_before("second:" + p["id"])]  # compared before a pause or closing
        self._reading_first()
        ollama.unload_used()  # the graphics card is shared with the AI model
        n_done = n_fix = 0
        try:
            for i, p in enumerate(todo):
                if self.cancelled():
                    break
                if (best := self._photo(assignment_id, p)) is None:
                    continue
                report(step="second_read", i=i, n=len(todo), page=p["id"], name=p["original"])
                res = self._turbo_ask({"cmd": "read", "image_b64": transcribe.for_model(best), "model": spec, "gpu": True})
                if res is None:
                    break
                if not res.get("ok"):
                    raise RuntimeError(res.get("error", "read failed"))
                other = readers.finish(res["lines"])["text"]
                with library._lock:
                    a = library.get_assignment(assignment_id)
                    page = next((x for x in a["pages"] if x["id"] == p["id"]), None)
                    if page is None:
                        continue
                    old = page.get("context_fixes") or []
                    have = {(f["wrong"], f["right"], f.get("at")) for f in old}
                    fixes = []
                    for f in readers.recheck_fixes(page.get("text") or "", other, True):
                        if (f["wrong"], f["right"], f["at"]) in have:  # this very place is already suggested
                            continue
                        fixes.append(f | {"by": "party"})  # "at": where the readers differ (recheck_fixes)
                    page["context_fixes"] = old + fixes
                    page["second_read"] = {"at": time.time(), "n": len(fixes)}
                    page.setdefault("readings", {})["party"] = other
                    page.setdefault("read_at", {})["party"] = time.time()
                    library.save_assignment(a)
                n_done += 1
                n_fix += len(fixes)
                self.mark_done("second:" + p["id"])
                report(step="page_done", page=p["id"], refresh=True)
        finally:
            readers.turbo_free()
        self._log(assignment_id, "act_second_done", "texts", n=n_done, f=n_fix)
        report(step="second_done", n=n_fix, refresh=True)

    def party_pages(self) -> list[tuple[str, str, list[dict]]]:
        """Confirmed handwritten pages with their lines (assignment id, page id, lines) – what party learns from."""
        pages: dict[tuple[str, str], list[dict]] = {}
        for aid, pid, line in self.turbo_lines():
            pages.setdefault((aid, pid), []).append(line)
        return [(aid, pid, ls) for (aid, pid), ls in pages.items()]

    def party_due(self) -> bool:
        s = config.load()
        # only what is known about the Turbo (wait=False): this is asked while the window waits for an answer
        return (bool(s.get("party_learn", True)) and readers.second_reader(wait=False) is not None
                and readers.gpu_can_learn(wait=False)
                and self.confirmed_lines() - int(s.get("party_trained_lines") or 0) >= PARTY_LEARN_EVERY)

    def start_party_learning(self, force: bool = False) -> str | None:
        """party learns on the graphics card – work ahead: it gives way as soon as the teacher asks for anything
        else (and starts afresh later), so it never holds up reading or assessing."""
        if not force and (not self.party_due() or self.turbo_training()):  # the Turbo learns first, party after it
            return None
        return self.submit("party", "party", self.learn_party, background=not force)

    @jobs.about()
    def learn_party(self, report):
        """The confirmed pages are written out (only for the time of learning, in a folder deleted afterwards), party
        learns a few rounds on the graphics card; the result is kept only if it reads at least as well as before."""
        import tempfile
        rows = self.party_pages()
        n_lines = sum(len(ls) for _, _, ls in rows)
        self._tried["party"] = self.confirmed_lines()
        if n_lines < 50:
            report(step="party_few", n=n_lines)
            return
        if self.turbo_training():  # 'Learn now' while the Turbo trains: the Turbo can do one thing at a time
            self._tried.pop("party", None)
            report(step="party_wait")
            return
        root = library.root() / ".turbo"
        root.mkdir(exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=root))
        ollama.unload_used()  # the graphics card is shared with the AI model
        try:
            data = []
            for k, (aid, pid, ls) in enumerate(rows):
                if self.cancelled():
                    self._tried.pop("party", None)  # gave way or stopped: tried again when things are quiet
                    return
                if k % 10 == 0:
                    report(step="party_prep", i=k, n=len(rows))
                if (path := self._photo(aid, {"id": pid})) is None:
                    continue
                img = tmp / f"{k:04d}.jpg"
                img.write_bytes(base64.b64decode(transcribe.for_model(path)))
                data.append(json.dumps({"image": str(img), "lines": [{"box": l["box"], "text": " ".join(l["text"].split())} for l in ls]},
                                       ensure_ascii=False))
            (tmp / "pages.jsonl").write_text("\n".join(data), encoding="utf-8")
            report(step="party_train", n=n_lines)
            s = config.load()
            res = self._turbo_ask({"cmd": "train_party", "data": str(tmp / "pages.jsonl"), "out": str(tmp / "out"),
                                   "base": s.get("party_model")}, on_progress=lambda r: report(step="party_train", n=n_lines))
            if res is None:
                self._tried.pop("party", None)
                return
            if not res.get("ok"):
                report(step="party_failed", error=res.get("error"))
                return
            kept = res["accuracy"] >= (s.get("party_accuracy") or 0) - 0.01  # never replace a better model with a worse one
            config.update(party_history=(s.get("party_history") or [])[-49:] + [
                {"at": time.time(), "accuracy": res["accuracy"] if kept else s.get("party_accuracy"), "tried": res["accuracy"],
                 "lines": n_lines, "kept": kept}])
            if kept:
                keep = root / f"party-{time.strftime('%Y%m%d-%H%M')}.safetensors"
                shutil.copy2(res["model"], keep)
                old = s.get("party_model")
                config.update(party_model=str(keep), party_accuracy=res["accuracy"], party_trained_lines=n_lines,
                              party_trained_at=time.time())
                if old and Path(old).parent == root and Path(old) != keep:
                    Path(old).unlink(missing_ok=True)
            else:
                config.update(party_trained_lines=n_lines)
            report(step="party_done", acc=round(100 * res["accuracy"]), n=n_lines)
        finally:
            readers.turbo_free()
            shutil.rmtree(tmp, ignore_errors=True)  # the pupils' pages do not stay on disk

    NAME_STRIP = (0.0, 0.0, 1.0, 0.18)  # the top of a page: where pupils write their name

    def _read_names(self, report, assignment_id: str, todo: list[dict], keep: bool):
        """Before the long reading: the AI reads only the top strip of every page (a few seconds each) and pages with
        a pupil's name are assigned at once – the teacher can check the sorting while the pages are being read."""
        from .assess import match_student
        cls = library.get_class(library.get_assignment(assignment_id)["class_id"])
        hit = 0
        for i, p in enumerate(todo):
            if self.cancelled():
                return
            if (path := self._photo(assignment_id, p)) is None:
                continue
            report(step="names", i=i, n=len(todo))
            try:
                head = transcribe.read_page(self.read_model(keep), _line_crop(path, self.NAME_STRIP, 1280), keep,
                                            cancel=self.cancelled).get("text", "")
            except ollama.Cancelled:
                raise
            except Exception:  # noqa: BLE001 – the full reading finds the name later
                continue
            sid, conf = match_student(head, cls["students"])
            with library._lock:
                a = library.get_assignment(assignment_id)
                page = next((x for x in a["pages"] if x["id"] == p["id"]), None)
                if page is None:
                    continue
                page["head_text"] = head
                if sid and not page.get("student_id") and not page.get("taken_off"):
                    page.update(student_id=sid, sorted_by="name", confidence=conf, match=None)
                    hit += 1
                library.save_assignment(a)
        if hit:
            with library.editing(assignment_id) as a:
                self._rebuild_transcripts(a)
        report(step="names_done", n=hit, refresh=True)

    @jobs.about(assignment="assignment_id", pages="page_ids")
    def recheck_pages(self, report, assignment_id: str, page_ids: list[str]):
        """The AI model reads the pages Apple read once more and offers every word it reads differently – as
        suggestions to apply with one click (spelling assessed) or applied right away (only the content counts)."""
        a = library.get_assignment(assignment_id)
        keep = self._keep(a)
        todo = [p for p in a["pages"] if p["id"] in page_ids and p.get("read_by") in FAST and not self.done_before("check:" + p["id"])]
        if todo:
            self._wake(report, self.read_model(keep))
        read_rules = learning.rules_text("reading", library.get_class(a["class_id"])["subject"])
        board = self.reader_scores()
        n_done = n_fix = n_taken = 0
        for i, p in enumerate(todo):
            if self.cancelled():
                break
            if (path := self._photo(assignment_id, p)) is None:
                continue
            report(step="recheck", i=i, n=len(todo), page=p["id"], name=p["original"])
            lines = p.get("lines") or []
            unsure = [k for k, l in enumerate(lines) if l.get("box") and l.get("conf", 1) < RECHECK_BELOW]
            # measured on the teacher's confirmed pages: is this fast reader better than the AI? Then the AI only looks
            # at the lines the fast reader itself is unsure about, and nothing of it is applied by itself
            fast_better = readers.better(board, p["read_by"], "ai") == p["read_by"]
            if fast_better and not unsure:  # the better reader was sure of every line: nothing for the AI to check
                self.mark_done("check:" + p["id"])
                n_done += 1
                continue
            # Handschrift-Turbo is sure of itself too often until it is trained well: then the AI reads the whole page
            trusted = p.get("read_by") != "turbo" or (config.load().get("turbo_accuracy") or 0) >= TURBO_TRUSTED
            only_lines = bool(lines and unsure and fast_better) or (
                config.load().get("recheck_scope", "uncertain") == "uncertain" and lines and trusted
                and len(unsure) <= RECHECK_WHOLE_PAGE * len(lines))
            if only_lines:  # the AI reads only the lines Apple was unsure about – a few seconds instead of a page
                pairs = []
                for k in unsure:
                    path = self._photo(assignment_id, p)  # each line takes the AI a while: is the page still there?
                    if path is None or self.cancelled():
                        break
                    r = transcribe.read_page(self.read_model(keep), _line_crop(path, lines[k]["box"]), keep, cancel=self.cancelled)
                    pairs.append((lines[k]["text"], " ".join((r.get("text") or "").split())))
                if self.cancelled():
                    break
                if path is None:
                    continue
            else:
                res = self._ai_read(report, path, p, keep, read_rules)
                if res is None:
                    break
            with library._lock:
                a = library.get_assignment(assignment_id)
                page = next((x for x in a["pages"] if x["id"] == p["id"]), None)
                if page is None or page.get("read_by") not in FAST:  # deleted or read again meanwhile
                    continue
                if only_lines:
                    fixes = []
                    for fast, ai in pairs:
                        near = (page.get("text") or "").find(fast)
                        for f in readers.recheck_fixes(fast, ai, keep):
                            f["at"] = near + f["at"] if near >= 0 else None  # its place in the line → in the page
                            fixes.append(f)
                else:
                    fixes = readers.recheck_fixes(page.get("text", ""), res["text"], keep)
                    page.setdefault("readings", {})["ai"] = res["text"]
                    page.setdefault("read_at", {})["ai"] = time.time()
                if not only_lines and not trusted and not fast_better and (res["text"] or "").strip() \
                        and not self._only_suggest(a, page):  # the Turbo is no measure yet: the AI's page counts (#301)
                    page.update(text=res["text"], lines=res.get("lines"), lines_by=None, flag=res.get("flag"), read_by="ai",
                                context_checked=False, context_fixes=[])
                    page.pop("reader_conf", None)
                    self._rebuild_transcripts(a)
                    library.save_assignment(a)
                    self.mark_done("check:" + p["id"])
                    n_done, n_taken = n_done + 1, n_taken + 1
                    report(step="page_done", page=p["id"], refresh=True)
                    continue
                put_in = not keep and not fast_better and not self._only_suggest(a, page)
                for f in fixes:
                    if put_in:  # the weaker reader's corrections stay suggestions, and so do all at the teacher's own text
                        at = _swap(page, f["wrong"], f["right"], f.get("at"))
                        f["applied"], f["at"] = at is not None, at
                page["context_fixes"] = (page.get("context_fixes") or []) + fixes
                page["read_by"] = page["read_by"] + "+ai"
                page["rechecked"] = {"lines": len(unsure) if only_lines else None, "of": len(lines)}
                n_fix += len(fixes)
                self._rebuild_transcripts(a)
                library.save_assignment(a)
            self.mark_done("check:" + p["id"])
            n_done += 1
            report(step="page_done", page=p["id"], refresh=True)
        if n_taken:
            self._log(assignment_id, "act_recheck_taken", "texts", n=n_taken)
        if n_done > n_taken:
            self._log(assignment_id, "act_recheck_done", "texts", n=n_done - n_taken, f=n_fix)
        report(step="recheck_done", n=n_fix, refresh=True)
        if not self.cancelled() and library.progress(library.get_assignment(assignment_id))["unsorted"]:
            self.sort(report, assignment_id)  # pages without a name: the AI compares handwriting
        if todo and not self.cancelled():
            self.fix_from_context(report, assignment_id)

    @jobs.about(assignment="assignment_id", pages="page_ids")
    def transcribe_pages(self, report, assignment_id: str, page_ids: list[str] | None = None, ai: bool = False,
                         seen: dict | None = None):
        """Read the pages. On a Mac Apple's text recognition reads first (shown at once) and the AI model checks
        afterwards as its own job (switchable); ai=True – the teacher asked for a new reading – always the AI.
        seen: {page: [text_hash, checked]} when the class was asked to be read again (#214): a text the teacher checked or
        changed since then stays; [text_hash, checked, True]: the same for a page that was asked for by itself or is still
        unread (#234) – also a much shorter text is taken. A page read again stays with its pupil, whatever name is read now."""
        a = library.get_assignment(assignment_id)

        def teachers(a: dict, page: dict) -> bool:
            if page["id"] not in (seen or {}):
                return False
            (was, checked, *single), sub = seen[page["id"]], a["submissions"].get(page.get("student_id")) or {}
            return library.text_hash(page.get("text", "")) != was or bool(sub.get("free_text") and not single) or \
                (library.settled(sub) and not checked)
        todo = [p for p in a["pages"] if ((page_ids and p["id"] in page_ids) or (not page_ids and p.get("status") != "read"))
                and not self.done_before("page:" + p["id"])]  # read before a pause
        keep = self._keep(a)
        if todo and not ai and self.fast_reader():
            done = self._read_fast(report, assignment_id, todo, keep)
            todo = [p for p in todo if p["id"] not in done]  # what Apple could not read goes to the AI below
            if done and config.load().get("ai_recheck", True):
                self.submit("recheck", "recheck", self.recheck_pages, assignment_id, done)
        if todo:
            self._wake(report, self.read_model(keep))
        # the names first (a few seconds per page) so the sorting is there early – worth it for a class set; a handful
        # of pages is read through faster than that
        if len(todo) > NAMES_FIRST_FROM and config.load().get("name_strip", True):
            self._read_names(report, assignment_id, todo, keep)
        read_rules = learning.rules_text("reading", library.get_class(a["class_id"])["subject"])
        times, kept, shorter = [], 0, 0
        for i, p in enumerate(todo):
            if self.cancelled():
                break
            if seen:
                now = library.get_assignment(assignment_id)
                if any(x["id"] == p["id"] and teachers(now, x) for x in now["pages"]):  # no need to read it
                    kept += 1
                    self.mark_done("page:" + p["id"])
                    continue
            if (best := self._photo(assignment_id, p)) is None:
                continue
            t0 = time.time()
            eta = int(sum(times) / len(times) * (len(todo) - i)) if times else None
            report(step="read", i=i, n=len(todo), page=p["id"], name=p["original"], eta=eta)
            res = self._ai_read(report, best, p, keep, read_rules)
            if res is None:  # interrupted mid-page: leave it unread, it is read again later
                break
            with library._lock:
                a = library.get_assignment(assignment_id)  # re-read: teacher may have edited meanwhile
                page = next((x for x in a["pages"] if x["id"] == p["id"]), None)
                if page is None:  # deleted while it was being read
                    continue
                again = page.get("status") == "read"  # read again on the teacher's request ("replace the text")
                if self._typed_meanwhile(p, page) or \
                        again and (teachers(a, page) or not (res["text"] or "").strip()):  # … or the AI could read nothing
                    kept += 1
                    self.mark_done("page:" + p["id"])
                    continue
                whole_class = len((seen or {}).get(p["id"], [])) == 2  # the class read again (#226)
                if again and whole_class and much_shorter(page.get("text", ""), res["text"]):
                    shorter += 1
                    self.mark_done("page:" + p["id"])
                    continue
                page.update(text=res["text"], lines=res.get("lines"), lines_by=None, flag=res.get("flag"), status="read", read_by="ai",
                            context_checked=False, context_fixes=[], readings={"ai": res["text"]}, read_at={"ai": time.time()})
                page.pop("second_read", None)
                if again and page.get("student_id"):
                    page["placed"] = True
                    sub = library.submission(a, page["student_id"])
                    if sub.get("assessment") and not sub["assessment"].get("text_hash"):  # older: what it was made from
                        sub["assessment"]["text_hash"] = library.text_hash(sub.get("transcript", ""))
                    if not sub.get("free_text") and sub.get("transcript_status") == "checked":
                        sub["transcript_status"] = "auto"  # the new reading is not checked yet – and it is shown
                        sub["stale"] = True
                    self._rebuild_transcripts(a)  # at once: pages and text match even if the job ends early
                library.save_assignment(a)
            self.mark_done("page:" + p["id"])
            times.append(time.time() - t0)
            report(step="page_done", page=p["id"], flag=res.get("flag"), tps=res.get("tps"), refresh=True)
        if times:
            self._log(assignment_id, "act_read_done", "texts", n=len(times))
        if kept:
            self._log(assignment_id, "act_reread_kept", "texts", n=kept)
        if shorter:
            self._log(assignment_id, "act_reread_shorter", "texts", n=shorter)
        self.sort(report, assignment_id)
        if todo and not self.cancelled():
            self.fix_from_context(report, assignment_id)

    @jobs.about(pages="ids")
    def read_inbox(self, report, ids: list[str], seen: dict | None = None):
        """Quick scan: read photos in the inbox and suggest pupil + class from all class lists.
        seen: {photo: text_hash} when the teacher asked for it: a text that is another one now is hers and stays (#234)."""
        todo = [i for i in photos.inbox() if i["id"] in ids and not self.done_before("inbox:" + i["id"])]
        seen = {i["id"]: library.text_hash(i.get("text", "")) for i in todo} | (seen or {})
        asked = len(todo)
        todo = [i for i in todo if library.text_hash(i.get("text", "")) == seen[i["id"]]]
        kept = asked - len(todo)
        keep = config.load().get("keep_mistakes", True)
        if todo:
            self._wake(report, self.read_model(keep))
        classes = library.list_classes()
        roster = [dict(s, class_id=c["id"]) for c in classes for s in c["students"]]
        # a pupil in two classes (two subjects) is one name, not a tie: the first class is suggested
        roster = [s for i, s in enumerate(roster) if not any(o["name"] == s["name"] and o["class_id"] != s["class_id"] for o in roster[:i])]
        for k, it in enumerate(todo):
            if self.cancelled():
                break
            try:
                _, best, _ = photos.resolve({"kind": "inbox", "id": it["id"]})
            except photos.Gone:  # deleted or attached to an assignment while it waited
                continue
            report(step="read", i=k, n=len(todo), page=it["id"], name=it["original"])
            img, size = transcribe.for_model(best, with_size=True)
            live = lambda s, pid=it["id"]: report(step="token", page=pid, text=s)
            res = transcribe.read_page_lines(self.read_model(keep), img, size, keep, on_text=live, cancel=self.cancelled,
                                             rules=learning.rules_text("reading", ""))
            if res is None and not self.cancelled():
                res = transcribe.read_page(self.read_model(keep), img, keep, on_text=live, cancel=self.cancelled)
                res["lines"] = None
            if self.cancelled():  # stopped mid-page: a half-read text is never kept
                break
            sid, conf = assess.match_student(res["text"], roster)
            guess = None
            if sid:
                st = next(s for s in roster if s["id"] == sid)
                guess = {"student_id": sid, "class_id": st["class_id"], "confidence": conf}
            kept += not photos.save_reading(it["id"], seen[it["id"]], text=res["text"], lines=res.get("lines"), guess=guess,
                                            status="read", read_by="ai")
            self.mark_done("inbox:" + it["id"])
            report(step="page_done", page=it["id"], refresh=True)
        if kept:
            self._log(None, "act_inbox_kept", n=kept)

    @jobs.about(assignment="assignment_id")
    def sort(self, report, assignment_id: str, ai: bool = True):
        """Group pages per pupil and build the transcripts. ai=False: names and handwriting features only (the
        AI's handwriting comparison for close cases comes later)."""
        a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        from . import handwriting
        model = None
        try:
            model = self.model() if ai else None
        except ollama.OllamaError:
            pass
        whose = lambda p: (p.get("student_id"), p.get("sorted_by"), p.get("taken_off", False))
        before = {p["id"]: whose(p) for p in a["pages"]}
        handwriting.assign(a["pages"], cls["students"],
                           lambda p: self._photo(assignment_id, p),
                           model=model, report=report, cancel=self.cancelled)
        # this can take minutes (handwriting comparison): apply only the sorting to the assignment as it is NOW –
        # edits made meanwhile stay, and pages the teacher sorted or deleted meanwhile are left alone
        SORT_KEYS = ("student_id", "sorted_by", "confidence", "match", "hw", "group")
        done = {p["id"]: p for p in a["pages"]}
        with library.editing(assignment_id) as a:
            for p in a["pages"]:
                new = done.get(p["id"])
                if new and before.get(p["id"]) == whose(p):
                    p.update({k: new[k] for k in SORT_KEYS if k in new})
            # each pupil's pages in reading order – worked out here, so an order the teacher made meanwhile stays (#233)
            pageorder.apply(a["pages"], model if ai else None, cancel=self.cancelled)
            self._rebuild_transcripts(a)
        left = library.progress(a)["unsorted"]
        self._log(assignment_id, "act_sorted_left" if left else "act_sorted", "subs", u=left)
        report(step="sorted", unsorted=left, refresh=True)

    @staticmethod
    def _text_follows(a: dict, sid: str) -> None:
        """The teacher changed a page themselves (took a suggestion, had a line read again): the pupil's text is put
        together from the pages again – also when it is already checked (the check stays; _rebuild_transcripts alone
        would leave a checked text as it was, and text and lines would no longer match). Free text stays the
        teacher's."""
        sub = library.submission(a, sid)
        if sub.get("free_text"):
            return
        pages = sorted((p for p in a["pages"] if p.get("student_id") == sid), key=pageorder.key)
        sub["transcript"] = "\n\n".join(p.get("text", "") for p in pages if p.get("text"))

    @staticmethod
    def _rebuild_transcripts(a: dict):
        by_student: dict[str, list] = {}
        for p in sorted(a["pages"], key=pageorder.key):  # every pupil's pages in reading order
            if p.get("student_id"):
                by_student.setdefault(p["student_id"], []).append(p)
        for sid, pages in by_student.items():
            sub = library.submission(a, sid)
            ids = [p["id"] for p in pages]
            text = "\n\n".join(p.get("text", "") for p in pages if p.get("text"))
            # the teacher's text is never overwritten: a whole text typed in (free_text) – and a checked text as long as
            # its pages stay the same. Checked line by line, the pages carry the corrections, so when pages come, go or
            # move, the text is put together again from them (otherwise text and pages no longer match – page 1 would
            # show one file and the text of another); a page that is new to this pupil is not checked yet.
            moved = sub["pages"] != ids
            new_pages = bool(set(ids) - set(sub["pages"]))
            # Typed work has nothing to correct: its text always follows its files (also putting right older data)
            typed_only = all(p.get("typed") for p in pages)
            own = sub.get("free_text") or (sub["transcript_status"] == "checked" and not moved and not typed_only)
            # the automatic text follows its pages: a page read (or read again) later, e.g. after a pause, must
            # show up without every caller having to remember to set "stale"
            outdated = not own and sub["transcript"] != text
            if moved or sub["transcript_status"] == "none" or sub.get("stale") or outdated:
                if sub.get("assessment") and set(sub["pages"]) != set(ids):
                    sub["pages_changed"] = True  # pages came or went after assessing: the assessment may no longer fit
                sub["pages"] = ids
                sub.pop("stale", None)
                if not own:
                    was_checked = sub["transcript_status"] == "checked"
                    sub["transcript"] = text
                    sub["transcript_status"] = ("checked" if (was_checked and not new_pages) or typed_only else "auto") if text else "none"
                    sub["flag"] = "loop" if any(p.get("flag") for p in pages) else None
        for sid, sub in a["submissions"].items():
            if sid not in by_student and sub["pages"]:
                sub["pages"] = []
                if sub.get("assessment"):
                    sub["pages_changed"] = True
                # no pages → no text, no check (the corrections went with the pages); a confirmed assessment stays,
                # marked as no longer fitting – deleting (library.trash_pages) empties it too, restorable from the bin
                sub.update(transcript="", transcript_status="none", flag=None, free_text=False)
                if not sub.get("confirmed"):
                    sub.update(assessment=None, errors=[])

    # ------------------------------------------------------------ materials & curriculum

    @jobs.about(assignment="assignment_id")
    def read_material(self, report, assignment_id: str, file_paths, kind: str = "scheme"):
        """Upload a marking scheme (one or several files, e.g. one per task): store them, read their text
        together, then fill in the parts. kind='tasks': the test itself – tasks and points only."""
        paths = [Path(p) for p in (file_paths if isinstance(file_paths, list) else [file_paths])]
        mdir = library.assignment_dir(assignment_id) / "material"
        dests = [library.store_document(mdir, p) for p in paths]
        name = " + ".join(p.name for p in paths)
        with library.editing(assignment_id) as a:
            # an earlier attempt with the same file that stopped or found nothing is replaced, not listed twice
            a["materials"] = [m for m in a["materials"] if not (m.get("name") == name and m.get("kind", "scheme") == kind
                                                                  and m.get("state") in ("empty", "stopped") and not m.get("parts"))]
            a["materials"].append({"file": dests[0].name, "files": [d.name for d in dests], "kind": kind,
                                   "name": name, "state": "reading"})
        index = len(a["materials"]) - 1
        try:
            texts = []
            for i, (src, dest) in enumerate(zip(paths, dests)):
                report(step="extract", name=src.name, i=i, n=len(paths), refresh=(i == 0))
                pages = documents.extract(dest, ocr=self._figure_file(report), figures=self._figures(report))
                t = "\n".join(p["text"] for p in pages).strip()
                texts.append(f"[{src.name}]\n{t}" if len(paths) > 1 else t)
            text = "\n\n".join(texts)
            vault.write_text(dests[0].parent / (dests[0].name + ".txt"), text)
            self.resume_as("read_material", "understand_material", assignment_id, index, text)  # paused: go on from here
            self.understand_material(report, assignment_id, index, text)
        except Exception as e:
            with library.editing(assignment_id) as a:  # never leave the UI stuck at "reading …"
                a["materials"][index]["state"] = "stopped" if isinstance(e, ollama.Cancelled) else "empty"
            raise

    @jobs.about(assignment="assignment_id")
    def understand_material(self, report, assignment_id: str, index: int, text: str):
        """Fill in tasks/expectations from (possibly teacher-corrected) document text. What the teacher typed into the
        tasks after giving the file stays, and they are told (#244)."""
        a, asked = library.get_assignment(assignment_id), self._asked()
        mat = a["materials"][index]
        if mat.get("state") != "reading":
            with library.editing(assignment_id) as a:
                a["materials"][index]["state"] = "reading"
            report(step="understand", refresh=True)
        mat_dir = library.assignment_dir(assignment_id) / "material"
        vault.write_text(mat_dir / (mat["file"] + ".txt"), text)
        tasks_only = mat.get("kind") == "tasks"
        try:
            self._wake(report)
            report(step="understand", name=mat.get("name", mat["file"]), tasks=tasks_only)
            tok = lambda n: report(step="understand", tokens=n, tasks=tasks_only)
            if tasks_only:
                read = assess.read_task_sheet(self.model(), text, a["template"], on_token=tok, cancel=self.cancelled)
            else:
                read = assess.read_marking_scheme(self.model(), text, a["template"], config.load()["language"],
                                                  on_token=tok, cancel=self.cancelled)
            parts = read["parts"]
        except Exception as e:
            with library.editing(assignment_id) as a:
                a["materials"][index]["state"] = "stopped" if isinstance(e, ollama.Cancelled) else "empty"
            raise
        if parts:
            library.snapshot("before-tasks" if tasks_only else "before-scheme")  # outside the lock: zipping the library takes a moment
        grid_kept, merged = False, None
        with library.editing(assignment_id) as a:
            block = next((b for b in a["template"]["blocks"] if b["kind"] == "parts"), None)
            if block and parts and block.get("grid"):  # a grid keeps its criteria and their levels (#44)
                if not (block.get("task") or "").strip():  # only an empty task is filled in
                    assess.fill_grid_task(block, parts)
                grid_kept = True
            elif block and parts:
                assessed = {pid for sub in a["submissions"].values() for pid in (sub.get("assessment") or {}).get("parts") or {}}
                merged = assess.merge_parts(block["parts"], parts, bool(a["template"].get("criteria")), assessed,
                                            edits.tasks_typed_since(a, asked))
                block["parts"] = merged["parts"]
            a["materials"][index].update(state="done" if parts else "empty", chars=len(text), parts=len(parts),
                                         at=time.time())
            # the same file also holds task material → take it over (no second upload needed)
            took = None
            if read.get("has_material") and not any(d.get("from_scheme") == mat["file"] for d in a.get("content_docs", [])):
                cdir = library.assignment_dir(assignment_id) / "content"
                dest = library.store_document(cdir, mat_dir / mat["file"])
                vault.write_text(dest.parent / (dest.name + ".txt"), text)
                took = read.get("material_note") or mat.get("name", mat["file"])
                a.setdefault("content_docs", []).append({"file": dest.name, "name": mat.get("name", mat["file"]),
                                                         "chars": len(text), "pages": 1, "from_scheme": mat["file"],
                                                         "note": read.get("material_note", "")})
                a["materials"][index]["material_taken"] = took
            if parts:
                a["template_saved_at"] = time.time()
        if grid_kept:  # the teacher is told: the grid's levels decide, the file gave at most the task (#44)
            self._log(assignment_id, "act_grid_kept", "setup")
        else:
            self._log(assignment_id, "act_tasks_done" if tasks_only else "act_material_done", "setup", n=len(parts))
        if merged and merged["changed"]:  # the file said something else than the work did (#188)
            self._log(assignment_id, "act_tasks_changed", "setup", tasks=", ".join(merged["changed"]))
        if merged and merged["kept"]:
            self._log(assignment_id, "act_tasks_kept", "setup", tasks=", ".join(merged["kept"]))
        if merged and merged["typed"]:
            self._log(assignment_id, "act_tasks_typed", "setup", tasks=", ".join(merged["typed"]))
        if merged and (without := [p["id"] for p in merged["read"] if not float(p.get("max") or 0)]):  # (#269)
            self._log(assignment_id, "act_no_maximum", "setup", tasks=", ".join(without))
        if read.get("added") and not tasks_only and not grid_kept:  # lines the AI reading had dropped (#155)
            self._log(assignment_id, "act_scheme_lines_added", "setup", n=sum(read["added"].values()),
                      tasks=", ".join(merged["names"].get(i, i) for i in read["added"]) if merged else ", ".join(read["added"]))
        if merged and not tasks_only:
            thin = assess.thin_scheme_parts(merged["read"])
            if thin:  # one expectation for many points: no checklist, the points would be a free estimate
                self._log(assignment_id, "act_scheme_thin", "setup", tasks=", ".join(thin))
        if took:
            self._log(assignment_id, "act_material_taken", "setup", what=took)
        report(step="material_done", parts=len(parts), material=took, tasks=tasks_only, refresh=True)
        cls = library.get_class(a["class_id"])
        if parts and not a.get("curriculum_refs") and not a.get("refs_auto_done") \
                and any(cu["items"] for cu in cls["curricula"]) and not self.cancelled():
            self.suggest_refs(report, assignment_id)

    @jobs.about(assignment="assignment_id")
    def draft_scheme(self, report, assignment_id: str, overwrite: bool):
        """Draft Erwartungshorizont from task + curriculum (+ material). Clearly marked as a draft. Expectations the
        teacher typed after asking for it stay, also with overwrite, and they are told (#244)."""
        a, asked = library.get_assignment(assignment_id), self._asked()
        cls = library.get_class(a["class_id"])
        lang = config.load()["language"]
        block = next((b for b in a["template"]["blocks"] if b["kind"] == "parts"), None)
        if not block or block.get("grid"):  # a grid's criteria are judged by their official levels (#44)
            return
        items = [it | {"doc": cur["title"]} for cur in cls.get("curricula", []) for it in cur["items"]]
        names = privacy._name_parts(cls)
        self._wake(report)
        refs = a.get("curriculum_refs") or []
        if not refs and items:  # nothing chosen yet → let the model pick the fitting competences first
            report(step="scheme", phase="competences")
            tasks = "\n".join(f"{p['id']}: {p.get('task', '')}" for p in block["parts"])
            refs = [items[i] for i in assess.suggest_competences(self.model(), items, privacy.mask_text(f"{a['title']}\n{tasks}", names))]
        report(step="scheme", phase="writing")
        subj = subjects.SUBJECTS[cls["subject"]]
        tpl_ai, _ = privacy.teacher_words_for_ai(a["template"], None, names)  # no names (#59)
        focus = (a["template"].get("focus", {}).get(lang) or subj["template"]["focus"].get(lang, "")) + assess.guidance(tpl_ai)
        fb_lang = subjects.feedback_language(a["template"], cls)
        everything = [it for cur in cls.get("curricula", []) for it in cur["items"]]
        drafts = assess.draft_scheme(self.model(), [privacy.nameless_part(p, names) for p in block["parts"]], [r | {"context": curriculum.for_prompt(r, everything),
                                            "title": (curriculum.find(everything, r) or r)["title"]} for r in refs],
                                     self._material_text(a), focus,
                                     cls.get("year", ""), fb_lang, criteria=a["template"].get("criteria"),
                                     cancel=self.cancelled,
                                     on_token=lambda n: report(step="scheme", phase="writing", tokens=n))
        with library.editing(assignment_id) as a:
            block = next(b for b in a["template"]["blocks"] if b["kind"] == "parts")
            by_id = {d["id"]: d for d in drafts}
            filled, typed, late = 0, [], edits.tasks_typed_since(a, asked)
            for p in block["parts"]:
                d = by_id.get(p["id"])
                if d and "expectations" in late.get(p["id"], ()):
                    typed.append(p["id"])
                    continue
                if not d or (p.get("expectations", "").strip() and not overwrite):
                    continue
                p["expectations"] = d["expectations"]
                p["scheme_source"] = "ai"
                if not p.get("max") and d.get("max"):
                    p["max"] = d["max"]
                if d.get("criteria") and not p.get("criteria_by_teacher"):  # template tags are placeholders
                    p["criteria"] = d["criteria"]
                filled += 1
            if refs and not a.get("curriculum_refs"):
                a["curriculum_refs"] = refs
            a["scheme_draft"] = {"at": time.strftime("%Y-%m-%d %H:%M"), "refs": [f"{r.get('code', '')} {r['title']}".strip() for r in refs][:6],
                                 "material": bool(a.get("content_docs"))}
        self._log(assignment_id, "act_scheme_done", "setup", n=filled)
        if typed:
            self._log(assignment_id, "act_tasks_typed", "setup", tasks=", ".join(typed))
        report(step="scheme_done", parts=filled, refresh=True)

    @staticmethod
    def _material_text(a: dict) -> str:
        return library.material_text(a)

    @jobs.about(assignment="assignment_id")
    def read_content(self, report, assignment_id: str, file_path: str):
        """Task material (source, article, map text …): stored and read – it never defines points."""
        dest = library.store_document(library.assignment_dir(assignment_id) / "content", Path(file_path))
        report(step="extract", name=Path(file_path).name)
        pages = documents.extract(dest, ocr=self._figure_file(report), figures=self._figures(report))
        text = "\n".join(p["text"] for p in pages).strip()
        vault.write_text(dest.parent / (dest.name + ".txt"), text)
        with library.editing(assignment_id) as a:
            a.setdefault("content_docs", []).append({"file": dest.name, "name": Path(file_path).name, "chars": len(text),
                                                     "pages": len(pages)})
        self._log(assignment_id, "act_content_done", "setup", name=Path(file_path).name)
        report(step="content_done", name=Path(file_path).name, chars=len(text), refresh=True)

    @jobs.about(assignment="assignment_id")
    def read_guidance(self, report, assignment_id: str, paths: list[str]):
        """The teacher's own notes (typed, handwritten and photographed, a marking sheet …) → added to the guidance
        text, which the teacher then checks and shortens. Only read – the files are not kept."""
        import base64

        def read_png(data):  # a scanned PDF page: read the handwriting, do not describe the picture
            self._wake(report, self.read_model(False))
            return transcribe.read_page(self.read_model(False), base64.b64encode(data).decode(), keep=True)["text"]
        texts = []
        for fp in paths:
            if self.cancelled():
                return
            report(step="extract", name=Path(fp).name)
            try:
                pages = documents.extract(Path(fp), ocr=self._ocr_doc(report), figures=read_png, printed=False)  # handwritten notes
            except ValueError:
                continue
            t = "\n".join(p["text"] for p in pages).strip()
            if t:
                texts.append(t)
        if not texts or self.cancelled():
            report(step="guidance_done", chars=0, refresh=True)
            return
        with library.editing(assignment_id) as a:
            old = (a["template"].get("teacher_focus") or "").strip()
            a["template"]["teacher_focus"] = "\n\n".join(x for x in [old] + texts if x)
            a["template_saved_at"] = time.time()
        report(step="guidance_done", chars=sum(map(len, texts)), refresh=True)

    def _ocr_doc(self, report):
        def ocr(path):
            self._wake(report, self.read_model(False))
            img = transcribe.for_model(path)
            return transcribe.read_page(self.read_model(False), img, keep=True)["text"]
        return ocr

    def _figures(self, report, lang: str = "de"):
        """Material and marking schemes: pictures, diagrams and maps are described (not only text read)."""
        def describe(data):
            self._wake(report)
            report(step="figure")
            import base64
            from PIL import Image
            import io
            img = Image.open(io.BytesIO(data))
            img.thumbnail((1600, 1600))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=88)
            return assess.describe_figure(self.model(), base64.b64encode(buf.getvalue()).decode(), lang, cancel=self.cancelled)
        return describe

    def _figure_file(self, report, lang: str = "de"):
        """A photo or scan of material (worksheet, climate chart …) as a document: text AND figures in words."""
        d = self._figures(report, lang)
        return lambda path: d(vault.read_bytes(path))

    @jobs.about(cls="class_id")
    def fetch_curriculum(self, report, class_id: str, system: str, level: str, subject: str, lang: str = "en"):
        """Download the current official curriculum for this class, then index it like an upload."""
        entry = syllabi.find(system, level, subject)
        if not entry:
            report(step="no_catalog")
            return
        report(step="fetch", name=entry["title"])
        try:
            got = syllabi.download(entry, progress=lambda d, t: report(step="fetch", name=entry["title"], i=d, n=t),
                                   lang=lang)
        except Exception as e:
            raise ollama.OllamaError("err_offline", f"{entry['index']}: {e}")
        self.add_curriculum(report, class_id, got["path"], entry["title"],
                            source={"url": got["url"], "retrieved": got["retrieved"], "official": True, "lang": got["lang"]})
        extra = syllabi.descriptor_entry(entry)  # the level descriptors in a document of their own (#109)
        if extra and self.cancelled():  # stopped before it: said, so the teacher can fetch again
            report(step="descriptors_missing", name=extra["title"])
            return
        if extra:
            try:
                got = syllabi.download(extra, lang=lang)
            except Exception as e:  # the syllabus is there; the missing descriptor document is said, not hidden
                report(step="descriptors_missing", name=extra["title"])
                log.warning("descriptor document not fetched: %s", e)
                return
            self.add_curriculum(report, class_id, got["path"], extra["title"],
                                source={"url": got["url"], "retrieved": got["retrieved"], "official": True,
                                        "lang": got["lang"], "descriptors_only": True}, index=False)

    @jobs.about(cls="class_id")
    def add_curriculum(self, report, class_id: str, file_path: str, title: str, source: dict | None = None,
                       index: bool = True):
        d = library.class_dir(class_id) / "curriculum"
        dest = library.store_document(d, Path(file_path))
        report(step="extract", name=dest.name)
        pages = documents.extract(dest, ocr=self._ocr_doc(report))
        vault.write_text(d / (dest.name + ".pages.json"), json.dumps(pages, ensure_ascii=False))
        cur = {"id": library.new_id(), "title": title or Path(file_path).stem, "file": dest.name,
               "pages": len(pages), "items": [], "complete": False, "source": source or {"upload": Path(file_path).name},
               "hash": _file_hash(dest)}
        cur.update(read_descriptor_tables(dest))  # criteria and level descriptors, word for word (#110)
        with library._lock:  # the teacher may be correcting another list of the class (#244)
            kept = self._put_curriculum(class_id, cur, index, d)
        if kept:
            report(step="curriculum_edits_kept", name=cur["title"], refresh=True)
            return
        if not index:  # a document of level descriptors only: its tables are read, no competences (#109)
            self._update_curriculum(class_id, cur["id"], complete=True)
            report(step="descriptors_doc", name=cur["title"], refresh=True)
            return
        cached = _index_cache_get(cur["hash"])
        if cached is not None:  # this very document was read before (other class, earlier fetch) → instant
            self._update_curriculum(class_id, cur["id"], items=cached, complete=True)
            self._drop_replaced(report, class_id, cur["id"])
            report(step="curriculum_done", items=len(cached), cached=True, refresh=True)
            self.organise_curriculum(report, class_id, cur["id"])
            return
        self._index_curriculum(report, class_id, cur["id"], pages)

    @staticmethod
    def _update_curriculum(class_id: str, cur_id: str, **fields) -> None:
        with library._lock:
            c = library.get_class(class_id)
            for cur in c["curricula"]:  # none: removed meanwhile
                if cur["id"] == cur_id:
                    cur.update(fields)
                    library.save_class(c)

    @staticmethod
    def _put_curriculum(class_id: str, cur: dict, index: bool, d: Path) -> bool:
        """Enter a stored document into the class. True: it is the same document as before, whose corrected list stays."""
        c = library.get_class(class_id)
        kept, cur["replaces"] = False, []  # earlier lists that stay until this document has been read (#234)
        # fetching the same official curriculum again replaces the earlier entry instead of adding a second one
        if cur["source"].get("official"):
            for old in [x for x in c["curricula"] if x.get("title") == cur["title"] and (x.get("source") or {}).get("official")]:
                # the same tables as before: the teacher's choice stays; changed tables ask her again (#110)
                if old.get("descriptors_state") in ("confirmed", "rejected") and \
                        old.get("descriptor_tables_found") == cur.get("descriptor_tables_found"):
                    keep = old.get("descriptors_kept", [])
                    cur.update(descriptors_state=old["descriptors_state"], descriptors_kept=keep,
                               descriptor_tables=[cur["descriptor_tables_found"][i] for i in keep])
                same = (old.get("hash") or _file_hash(d / old["file"])) == cur["hash"]
                if index and old.get("items") and not same:
                    cur["replaces"].append(old["id"])
                    continue
                if old.get("edited") and same:  # the same document: the corrected list stays
                    kept = True
                    cur.update({k: old[k] for k in ("items", "edited", "complete", "skipped", "progress", "organised") if k in old})
                c["curricula"].remove(old)
                for f in (d / old["file"], d / (old["file"] + ".pages.json")):
                    f.unlink(missing_ok=True)
        c["curricula"].append(cur)  # saved at once: the PDF is kept even if reading the competences stops
        library.save_class(c)
        return kept

    @staticmethod
    def _drop_replaced(report, class_id: str, cur_id: str) -> None:
        """The new document has been read: only now the lists it replaces go, and corrections lost with them are said (#234)."""
        with library._lock:
            c = library.get_class(class_id)
            cur = next((x for x in c["curricula"] if x["id"] == cur_id), None)
            ids = cur.pop("replaces", []) if cur else []
            gone = [x for x in c["curricula"] if x["id"] in ids]
            c["curricula"] = [x for x in c["curricula"] if x not in gone]
            library.save_class(c)
        d = library.class_dir(class_id) / "curriculum"
        for old in gone:
            for f in (d / old["file"], d / (old["file"] + ".pages.json")):
                f.unlink(missing_ok=True)
        if any(old.get("edited") for old in gone):
            report(step="curriculum_edits_replaced", name=cur["title"])

    @jobs.about(cls="class_id")
    def reindex_curriculum(self, report, class_id: str, cur_id: str, resume: bool = False):
        """Read the competences again from the stored document (after a stop, or with a better model).
        resume=True: go on where a pause left off."""
        c = library.get_class(class_id)
        cur = next(x for x in c["curricula"] if x["id"] == cur_id)
        f = library.class_dir(class_id) / "curriculum" / (cur["file"] + ".pages.json")
        self._index_curriculum(report, class_id, cur_id, json.loads(vault.read_text(f)), resume)

    def _index_curriculum(self, report, class_id: str, cur_id: str, pages: list[dict], resume: bool = False):
        # paused while reading: go on with the next piece, the pieces already read are kept
        for owner in ("add_curriculum", "fetch_curriculum", "reindex_curriculum", "prepare_assignment"):
            self.resume_as(owner, "reindex_curriculum", class_id, cur_id, True)
        c = library.get_class(class_id)
        cur = next((x for x in c["curricula"] if x["id"] == cur_id), None)
        start = (cur or {}).get("progress") if resume else None
        # 'Read again' after sections were not read completely: only those pages are read again (in smaller pieces),
        # everything else stays as it is – also what the teacher corrected there
        only = (start or {}).get("only") if resume else (
            [list(r) for r in cur["skipped"]] if cur and cur.get("items") and cur.get("skipped") else None)
        # the list as it was when the reading began, also after a pause: what the teacher changes from then on stays (#244)
        before, was_edited = (start or {}).get("before") or [(cur or {}).get("items") or [], bool((cur or {}).get("edited"))]
        inside = lambda page: any(a <= (page or 0) <= b for a, b in only or [])
        read_pages = [p for p in pages if inside(p["page"])] if only else pages

        def keep(state):
            with library._lock:
                c2 = library.get_class(class_id)
                cu = next((x for x in c2["curricula"] if x["id"] == cur_id), None)
                if cu is not None:
                    cu["progress"] = state | {"before": [before, was_edited]} | ({"only": only} if only else {})
                    library.save_class(c2)
        self._wake(report)
        items, skipped = assess.curriculum_index(
            self.model(), read_pages,
            progress=lambda i, n, a, b, last=(), found=0: report(step="curriculum", i=i, n=n, pfrom=a, pto=b,
                                                                  last=list(last), found=found),
            cancel=self.cancelled, start=start, on_piece=keep)
        complete = not self.cancelled() and not skipped
        marks = documents.year_marks(pages)  # which year group each entry belongs to (from the headings, no AI)
        for it in items:
            it["year"] = documents.year_of(pages, marks, it.get("quote", ""), it.get("page", 0))
        partial = bool(only)
        in_order = lambda its: sorted(its, key=lambda it: it.get("page") or 0)  # noqa: E731
        with library._lock:
            c = library.get_class(class_id)
            cur = next((x for x in c["curricula"] if x["id"] == cur_id), None)
            if cur is None:  # removed meanwhile
                return
            if not self.pause_flag.is_set():
                cur.pop("progress", None)  # only a pause keeps the pieces for later
            now, read = cur.get("items") or [], items
            if partial:
                was = [it for it in now if inside(it.get("page"))]
                if skipped and len(items) < len(was):  # again not complete, and fewer than before: what is there stays
                    items = was
                else:
                    items = curriculum.keep_edits([it for it in before if inside(it.get("page"))], was, items)
                items = in_order([it for it in now if not inside(it.get("page"))] + items)
            else:
                items = curriculum.keep_edits(before, now, items)
                items = items if items == read else in_order(items)
            # an unfinished run never replaces a longer earlier list, and never the teacher's own edits
            if partial and not self.cancelled():  # the other sections were not touched: the teacher's corrections stay
                cur.update(items=items, complete=complete, skipped=skipped)
            elif complete or (items and not was_edited and len(items) >= len(now)):
                if was_edited:
                    report(step="curriculum_edits_replaced", name=cur["title"])
                cur.update(items=items, complete=complete, edited=items != read, skipped=skipped)
            library.save_class(c)
        if complete:
            if not cur.get("edited"):  # other classes with this document get what was read, not this teacher's list
                f = library.class_dir(class_id) / "curriculum" / cur["file"]
                _index_cache_put(cur.get("hash") or _file_hash(f), items)
            self._drop_replaced(report, class_id, cur_id)
        report(step="curriculum_done", items=len(cur["items"]), skipped=len(skipped),
               pages=", ".join(f"{a}–{b}" if a != b else str(a) for a, b in skipped), refresh=True)
        if complete and not self.cancelled():
            self.organise_curriculum(report, class_id, cur_id)

    @jobs.about(cls="class_id")
    def organise_curriculum(self, report, class_id: str, cur_id: str):
        """Put the entries in order: topics with their contents and skills, strand, teaching time; assessment
        criteria, EU key competences and notes apart (penpal/curriculum.py). The teacher's own corrections stay, also
        those made meanwhile (#244)."""
        with library._lock:
            c = library.get_class(class_id)
            cur = next((x for x in c["curricula"] if x["id"] == cur_id), None)
            if cur is None or not cur.get("items"):
                return
            if any("uid" not in it for it in cur["items"]):  # by it an entry is recognised after the teacher changed it
                for it in cur["items"]:
                    it.setdefault("uid", curriculum.uid(it))
                library.save_class(c)
        before = cur["items"]
        lang = (cur.get("source") or {}).get("lang") or subjects.text_language(c)
        key = f"{cur.get('hash', '')}-order{curriculum.VERSION}-{c['subject']}-{lang}"
        items = None if cur.get("edited") or not cur.get("hash") else _index_cache_get(key)
        if items is None:
            self._wake(report)
            report(step="organise", i=0, n=1, year="")
            pf = library.class_dir(class_id) / "curriculum" / (cur["file"] + ".pages.json")
            pages = json.loads(vault.read_text(pf)) if pf.exists() else None
            items = curriculum.organise(self.model(), cur["items"], c["subject"], lang, pages=pages, cancel=self.cancelled,
                                        progress=lambda k, n, y: report(step="organise", i=k, n=n, year=y),
                                        cells_progress=lambda k, n, pg: report(step="organise_cells", i=k, n=n, page=pg))
            if self.cancelled():  # stopped or paused: the list stays as it was, ordering starts again later
                return
        with library._lock:
            c = library.get_class(class_id)
            cur = next((x for x in c["curricula"] if x["id"] == cur_id), None)
            if cur is None:
                return
            cur.update(items=curriculum.keep_edits(before, cur["items"], items), organised=curriculum.VERSION)
            library.save_class(c)
        if not cur.get("edited") and cur.get("hash"):
            _index_cache_put(key, items)
        report(step="organise_done", topics=sum(1 for x in items if x["kind"] == "topic"),
               skills=sum(1 for x in items if x["kind"] == "skill"), refresh=True)

    @jobs.about(assignment="assignment_id", page="page_id")
    def read_line(self, report, assignment_id: str, page_id: str, index: int, asked: list | None = None):
        """Read one line from its (teacher-adjusted) frame – a small, exact picture reads better. asked: [text_hash, box]
        of the line at the click: it may stand elsewhere by now, and one changed or deleted since stays so (#244)."""
        a = library.get_assignment(assignment_id)
        page = next((p for p in a["pages"] if p["id"] == page_id), None)
        if page is None:
            return
        if asked is None:
            line = page["lines"][index]
            asked = [library.text_hash(line["text"]), line["box"]]

        def place(page: dict) -> int | None:
            at = [i for i, x in enumerate(page.get("lines") or []) if [library.text_hash(x["text"]), x.get("box")] == list(asked)]
            return index if index in at else at[0] if at else None
        if place(page) is None:
            self._log(assignment_id, "act_line_kept", "texts", n=index + 1)
            return
        if (path := self._photo(assignment_id, page)) is None:
            return
        keep = self._keep(a)
        self._wake(report, self.read_model(keep))
        report(step="read_line", n=index + 1)
        res = transcribe.read_page(self.read_model(keep), _line_crop(path, asked[1]), keep, cancel=self.cancelled)
        text = " ".join((res.get("text") or "").split())
        if self.cancelled():
            return
        with library._lock:
            a = library.get_assignment(assignment_id)
            page = next((p for p in a["pages"] if p["id"] == page_id), None)
            if page is None:  # removed meanwhile
                return
            at = place(page)
            if at is None:
                self._log(assignment_id, "act_line_kept", "texts", n=index + 1)
                return
            page["lines"][at].update(text=text, ai=text, reread=True)
            page.pop("lines_by", None)  # the AI read this line: no longer party's own reading (#147)
            page["text"] = transcribe.lines_to_text(page["lines"])
            if page.get("student_id"):
                library.submission(a, page["student_id"])["stale"] = True
                self._text_follows(a, page["student_id"])  # the teacher asked for this line – also in a checked text
            self._rebuild_transcripts(a)
            library.save_assignment(a)
        report(step="line_done", n=at + 1, refresh=True)

    # ------------------------------------------------------------ reading errors fixed from the context

    def _assignment_context(self, a: dict, cls: dict) -> str:
        parts = library.parts(a["template"])
        ctx = [f"Subject: {subjects.SUBJECTS[cls['subject']]['name']['en']}, year {cls.get('year', '')}. Assignment: {a['title']}"]
        ctx += [f"{p['id']}: {p.get('task', '')}\nExpected: {' '.join((p.get('expectations') or '').split())[:600]}" for p in parts]
        refs = a.get("curriculum_refs") or []
        if refs:
            ctx.append("Curriculum: " + "; ".join(r.get("title", "") for r in refs[:8]))
        mat = self._material_text(a)
        if mat:
            ctx.append("TASK MATERIAL:\n" + mat[:3500])
        return "\n".join(ctx)

    def fix_from_context(self, report, assignment_id: str):
        """After reading: correct misread words with the help of the task, material and curriculum.
        Every change is marked and can be undone; texts the teacher already checked are left alone."""
        a = library.get_assignment(assignment_id)
        if a["template"].get("context_fix") is False:
            return
        auto = a["template"].get("context_fix_mode", "auto") == "auto"  # manual: only proposals
        cls = library.get_class(a["class_id"])
        checked = {sid for sid, s in a["submissions"].items() if s.get("transcript_status") == "checked"}
        todo = [p for p in a["pages"] if p.get("text") and not p.get("context_checked") and p.get("student_id") not in checked]
        if not todo:
            return
        self._wake(report)
        ctx = self._assignment_context(a, cls)
        keep = a["template"].get("language", {}).get("mark_errors", True) is not False
        lang = subjects.feedback_language(a["template"], cls)
        names = privacy._name_parts(cls)  # the AI gets no names (#34, #61): name masked in the text, covered on the photo
        heads = []
        total = 0
        for i, p in enumerate(todo):
            if self.cancelled():
                break
            if (path := self._photo(assignment_id, p)) is None:
                continue
            report(step="context_fix", i=i, n=len(todo), found=total)
            img = None
            if keep:  # the photo is only needed to tell the pupil's own spelling from a misreading
                img = photos.for_ai(assignment_id, p["id"], names, 1600, first=_first_page(a, p), covered=heads) \
                    if path.exists() else None
            fixes = assess.context_fixes(self.model(), privacy.mask_text(p["text"], names), img, ctx, keep, lang,
                                         cancel=self.cancelled)
            with library._lock:
                a = library.get_assignment(assignment_id)
                page = next((x for x in a["pages"] if x["id"] == p["id"]), None)
                if page is None or page.get("text") != p["text"]:  # deleted or edited by the teacher meanwhile
                    continue
                put_in = auto and not self._only_suggest(a, page)
                for f in fixes:
                    at = _swap(page, f["wrong"], f["right"]) if put_in else None
                    f["applied"], f["at"] = at is not None, at  # a fix that could not be put in is only a proposal
                page["context_fixes"] = (page.get("context_fixes") or []) + fixes
                page["context_checked"] = True
                if fixes and page.get("student_id"):
                    library.submission(a, page["student_id"])["stale"] = True
                self._rebuild_transcripts(a)
                library.save_assignment(a)
            total += len(fixes)
        if total:
            self._log(assignment_id, "act_context_done", "texts", n=total)
        report(step="context_done", n=total, refresh=True)
        if heads:
            report(step="covered_head", n=len(heads))

    def set_context_fix(self, assignment_id: str, page_id: str | None, index: int | None, apply: bool) -> int:
        """Apply or take back one fix (page_id + index) or – with page_id None – all fixes on pages whose text
        the teacher has not checked yet (switching between automatic and manual). Returns how many changed."""
        with library.editing(assignment_id) as a:
            checked = {sid for sid, s in a["submissions"].items() if s.get("transcript_status") == "checked"}
            n = 0
            for page in a["pages"]:
                if page_id and page["id"] != page_id:
                    continue
                if not page_id and page.get("student_id") in checked:
                    continue
                for i, f in enumerate(page.get("context_fixes") or []):
                    if index is not None and i != index or bool(f.get("applied")) == apply:
                        continue
                    old, new = (f["wrong"], f["right"]) if apply else (f["right"], f["wrong"])
                    at = _swap(page, old, new, f.get("at"))
                    if at is not None:
                        f["applied"], f["at"] = apply, at
                        n += 1
                        if page.get("student_id"):
                            library.submission(a, page["student_id"])["stale"] = True
                            if page_id:  # the teacher's own click – also on a text already checked
                                self._text_follows(a, page["student_id"])
            self._rebuild_transcripts(a)
        return n

    # ------------------------------------------------------------ quickcheck: photos in, feedback out

    @jobs.about(assesses="all", assignment="assignment_id", files="paths")
    def quickcheck(self, report, assignment_id: str, paths: list[str]):
        """Everything after the teacher's one sentence, in one go: sort the files (pupils' pages vs. scheme/material),
        read the scheme, read and sort the pages, fix misreadings, work out the tasks if none are known, draft the
        expectations, assess everyone. The result is a set of PROPOSALS – the teacher takes them over or not."""
        from .transcribe import find_scans
        library.snapshot("before-quickcheck")
        files = [Path(p) for p in paths]
        docs = [p for p in files if p.suffix.lower() in documents.DOC_TYPES - transcribe.IMAGE_TYPES and p.suffix.lower() != ".pdf"]
        docs += [p for p in files if p.suffix.lower() == ".pdf" and not typed.scanned_pdf(p)]
        pages = [str(p) for p in find_scans([str(p) for p in files if p not in docs])]
        if left := transcribe.left_out(paths, transcribe.SCAN_TYPES | documents.DOC_TYPES):
            report(step="import_skipped", name=", ".join(f.name for f in left))
        if docs and not self.cancelled() and not self.done_before("qc:docs"):
            name = " + ".join(p.name for p in docs)
            a = library.get_assignment(assignment_id)
            idx = next((i for i, m in enumerate(a["materials"]) if m.get("name") == name and m.get("state") != "done"), None)
            txt = library.assignment_dir(assignment_id) / "material" / (a["materials"][idx]["file"] + ".txt") if idx is not None else None
            if txt is not None and txt.exists():  # stored and read before a pause – only understanding it is left
                self.understand_material(report, assignment_id, idx, vault.read_text(txt))
            else:
                self.read_material(report, assignment_id, [str(p) for p in docs])
            if not self.cancelled():
                self.mark_done("qc:docs")
        if pages and not self.cancelled() and not self.done_before("qc:import"):
            self._import(report, assignment_id, pages)
            if not self.cancelled():  # stopped halfway: the next run goes on with the files not yet taken over
                self.mark_done("qc:import")
        if pages and not self.cancelled():
            self.transcribe_pages(report, assignment_id)  # read → sort → fix misreadings (only what is still unread)
        a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        block = next(b for b in a["template"]["blocks"] if b["kind"] == "parts")

        def known(b: dict) -> list[str]:  # the tasks somebody has entered; a grid has one
            if b.get("grid"):
                return [b["name"].get(config.load()["language"]) or b["id"]] if (b.get("task") or "").strip() else []
            return [p["id"] for p in b["parts"] if (p.get("task") or p.get("expectations") or "").strip()]
        parts = privacy._name_parts(cls)   # the AI gets no names (#34)
        texts = [privacy.mask_text(s["transcript"], parts) for s in a["submissions"].values() if s.get("transcript")]
        if not known(block) and texts and not self.cancelled():
            report(step="qc_tasks")
            first = next((p for p in a["pages"] if p.get("text")), None)
            heads = []
            img = photos.for_ai(assignment_id, first["id"], parts, 2048, first=True, covered=heads) if first else None
            if heads:
                report(step="covered_head", n=len(heads))
            tpl_ai, _ = privacy.teacher_words_for_ai(a["template"], None, parts)  # no names (#59)
            got = assess.infer_tasks(self.model(), texts, img, self._material_text(a), tpl_ai["teacher_focus"],
                                     subjects.feedback_language(a["template"], cls), cancel=self.cancelled)
            with library.editing(assignment_id) as a:
                blk = next(b for b in a["template"]["blocks"] if b["kind"] == "parts")
                typed = known(blk) if got["parts"] else []
                if typed:  # the teacher entered tasks meanwhile: hers count (#244)
                    pass
                elif got["parts"] and blk.get("grid"):  # the task of the whole text; the criteria stay (#44)
                    assess.fill_grid_task(blk, got["parts"])
                elif got["parts"]:
                    crit = a["template"].get("criteria")
                    new = [p | ({"criteria": []} if crit else {}) for p in got["parts"]]
                    blk["parts"] = library.merge3(block["parts"], blk["parts"], new)  # points typed meanwhile stay
                if got["title"] and a.get("title_auto"):
                    a["title"] = got["title"]
            if typed:
                self._log(assignment_id, "act_tasks_typed", "setup", tasks=", ".join(typed))
        a = library.get_assignment(assignment_id)
        if not any((p.get("expectations") or "").strip() or p.get("levels") for p in library.parts(a["template"])) \
                and not self.cancelled():  # a grid's levels are its expectations (#44)
            if any(cu["items"] for cu in cls["curricula"]) and not a.get("curriculum_refs"):
                self.suggest_refs(report, assignment_id)
            self.draft_scheme(report, assignment_id, False)
        a = library.get_assignment(assignment_id)
        ids = [sid for sid, s in a["submissions"].items() if s.get("transcript") and not s.get("confirmed")]
        if ids and not self.cancelled():
            self.assess_students(report, assignment_id, ids)
        report(step="qc_done", n=len(ids), refresh=True)

    # ------------------------------------------------------------ criteria changed after assessing

    @staticmethod
    def stale_assessments(a: dict) -> dict:
        """{student: {'all', 'parts', 'points', 'edited': {task: what}}} for unconfirmed proposals whose criteria changed.
        Parts the teacher changed by hand ('edited') are not redone automatically – only flagged."""
        out = {}
        for sid, sub in a["submissions"].items():
            ass = sub.get("assessment")
            if not ass or sub.get("confirmed"):
                continue
            st = assess.stale_parts(a["template"], ass)
            if not (st["all"] or st["parts"] or st["points"]):
                continue
            out[sid] = st | {"edited": edits.of(sub).get("parts") or {}}
        return out

    @staticmethod
    def will_be_updated(a: dict) -> set[str]:
        """The pupils refresh_assessments will do something for: not those whose changed tasks the teacher edited."""
        return {sid for sid, st in Runner.stale_assessments(a).items()
                if st["all"] or st["points"] or not set(st["parts"]) <= set(st["edited"])}

    @jobs.about(assesses="stale", assignment="assignment_id")
    def refresh_assessments(self, report, assignment_id: str):
        """Criteria changed after assessing: bring the unconfirmed proposals in line – points only → recomputed at
        once; task/expectations → those parts again by the AI; overall settings → the whole assessment. Waits until
        the teacher has stopped editing for a moment."""
        while not self.cancelled():
            a = library.get_assignment(assignment_id)
            if time.time() - a.get("template_saved_at", 0) >= 15:
                break
            time.sleep(1)
        a = library.get_assignment(assignment_id)
        stale = self.stale_assessments(a)
        if not stale or self.cancelled():
            return
        if any(st["all"] or set(st["parts"]) - set(st["edited"]) or assess.apply_maximum(a["template"], a["submissions"][sid]["assessment"])
               for sid, st in stale.items()):  # (a copy: worked out again below)
            library.snapshot("before-update")  # only when something will actually change (outside the lock)
        full, only, changed = [], {}, 0
        with library.editing(assignment_id) as a:
            stale = self.stale_assessments(a)  # again under the lock: the teacher may have edited meanwhile
            for sid, st in stale.items():
                changed += bool(assess.apply_maximum(a["template"], a["submissions"][sid]["assessment"]))
                if st["all"]:
                    full.append(sid)
                    continue
                redo = [a["labels"][pid] for pid in st["parts"] if pid not in st["edited"]]
                if redo:
                    only[sid] = redo
        if full or only:
            report(step="reassess", n=len(full) + len(only))
            self.assess_students(report, assignment_id, full + list(only), only=only or None)
        if full or only or changed:
            self._log(assignment_id, "act_reassessed", "assess", n=len(full) + len(only) + (1 if changed and not (full or only) else 0))

    # ------------------------------------------------------------ working ahead

    @jobs.about()
    def prepare_ai(self, report):
        """Right after PenPal starts: load the model, so the first real step does not wait for it."""
        if not config.load().get("model"):
            return
        self._wake(report)
        report(step="ready")

    @staticmethod
    def work_due(assignment_id: str) -> bool:
        """Is there anything prepare_assignment would do? (cheap, no AI)"""
        a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        pages = a["pages"]
        if any(p.get("status") != "read" for p in pages):
            return True
        if a["template"].get("context_fix") is not False and any(p.get("text") and not p.get("context_checked") for p in pages):
            return True
        if any(cu.get("complete") is False and not cu.get("items") and not cu.get("edited") and not cu.get("auto_retried")
               for cu in cls["curricula"]):
            return True
        if any(cu.get("items") and cu.get("organised") != curriculum.VERSION for cu in cls["curricula"]):
            return True
        if Runner.will_be_updated(a):
            return True
        known = any((p.get("task") or p.get("expectations") or "").strip() for p in library.parts(a["template"]))
        return known and not a.get("curriculum_refs") and not a.get("refs_auto_done") and any(cu["items"] for cu in cls["curricula"])

    @jobs.about(assesses="stale", assignment="assignment_id")
    def prepare_assignment(self, report, assignment_id: str):
        """When an assignment is opened: do in the background what can already be done – read photos that
        are still unread (then sort them) and propose the curriculum reference once the tasks are known.
        Never assesses: marking starts only when the teacher asks for it."""
        a = library.get_assignment(assignment_id)
        if any(p.get("status") != "read" for p in a["pages"]):  # blank pages that were read stay read
            self.transcribe_pages(report, assignment_id)
            a = library.get_assignment(assignment_id)
        elif a["template"].get("context_fix") is not False and any(p.get("text") and not p.get("context_checked") for p in a["pages"]):
            self.fix_from_context(report, assignment_id)
            a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        for cu in cls["curricula"]:  # a curriculum whose reading stopped before finding anything: one automatic retry
            if cu.get("complete") is False and not cu.get("items") and not cu.get("edited") and not cu.get("auto_retried") \
                    and not self.cancelled():
                self.reindex_curriculum(report, cls["id"], cu["id"])
                if not self.cancelled():
                    self._update_curriculum(cls["id"], cu["id"], auto_retried=True)
        for cu in library.get_class(cls["id"])["curricula"]:  # curricula read before PenPal put entries in order
            if cu.get("items") and cu.get("organised") != curriculum.VERSION and not self.cancelled():
                self.organise_curriculum(report, cls["id"], cu["id"])
        if self.stale_assessments(a) and not self.cancelled():
            self.refresh_assessments(report, assignment_id)
            a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        parts = library.parts(a["template"])
        known = any((p.get("task") or p.get("expectations") or "").strip() for p in parts)
        if known and not a.get("curriculum_refs") and not a.get("refs_auto_done") \
                and any(cu["items"] for cu in cls["curricula"]) and not self.cancelled():
            self.suggest_refs(report, assignment_id)

    @jobs.about(assignment="assignment_id")
    def suggest_refs(self, report, assignment_id: str):
        a = library.get_assignment(assignment_id)
        c = library.get_class(a["class_id"])
        items = [it | {"doc": cur["title"]} for cur in c["curricula"] for it in cur["items"]]
        if not items:
            report(step="no_curriculum")
            return
        self._wake(report)
        report(step="refs")
        key = lambda it: f"{it.get('doc')}|{it.get('page')}|{it.get('quote')}"
        dismissed = set(a.get("refs_dismissed") or [])
        # only what a test can refer to: topics, their contents and skills (not key competences, notes, grade texts)
        pool = [it for it in items if key(it) not in dismissed and it.get("kind", "topic") in ("topic", "content", "skill")]
        for it in pool:
            top = next((x for x in items if it.get("parent") and x.get("uid") == it["parent"]), None)
            if top:
                it["topic"] = top["title"]
        parts = [p for b in a["template"]["blocks"] if b["kind"] == "parts" for p in (
            [{"id": b["id"], "title": nm, "task": b.get("task", ""), "max": 0} for nm in [b["name"].get("en", "")]]
            if b.get("grid") else b["parts"])]  # a grid: its one task, not the criteria (#44)
        names = privacy._name_parts(c)
        refs = assess.suggest_references(self.model(), pool, [privacy.nameless_part(p, names) for p in parts],
                                         privacy.mask_text(a["title"], names), c.get("year", ""),
                                         subjects.feedback_language(a["template"], c),
                                         cancel=self.cancelled)
        with library.editing(assignment_id) as a:
            own = [r for r in a.get("curriculum_refs") or [] if r.get("source") != "ai"]  # the teacher's own stay
            have = {key(r) for r in own} | set(a.get("refs_dismissed") or [])  # also those taken away meanwhile (#244)
            a["curriculum_refs"] = own + [r for r in refs if key(r) not in have]
            a["refs_auto_done"] = True  # proposed once – if the teacher removes them all, PenPal does not insist
        self._log(assignment_id, "act_refs_done", "setup", n=len(refs))
        report(step="refs_done", n=len(refs), refresh=True)

    # ------------------------------------------------------------ assessment

    @jobs.about(assesses="listed", assignment="assignment_id", pupils="student_ids")
    def assess_students(self, report, assignment_id: str, student_ids: list[str], only: dict | None = None,
                        keep: bool | None = True):
        """only = {student: [part ids]}: redo just these parts (criteria changed) and the summary, keep the rest.
        keep: what the teacher changed (edits.of) stays; False = the teacher asked for everything new. What they changed or
        confirmed after that click, while the job waited or was paused, stays in any case, and they are told (#202)."""
        keep = keep is not False
        asked = (self._mine() or {}).get("asked")
        a = library.get_assignment(assignment_id)
        task_keys = edits.labels(a)  # `only` names tasks by key: their label may have changed since the click, or they are gone (#237)
        label, gone = {key: pid for pid, key in task_keys.items()}, set()
        if only:
            gone = {sid for sid, keys in only.items() if any(k not in label for k in keys)}
            only = {sid: [label[k] for k in keys if k in label] for sid, keys in only.items()}

        def as_now() -> dict:
            """The assignment as it is now, with the task labels this run started with (#237)."""
            return edits.with_labels(library.get_assignment(assignment_id), task_keys)
        cls = library.get_class(a["class_id"])
        lang = config.load()["language"]
        tpl = a["template"]
        fb_lang = subjects.feedback_language(tpl, cls)
        address = tpl.get("address", "du")
        scale = scales.for_class(cls, config.load().get("custom_scales"), a)
        names = {s["id"]: s["name"] for s in cls["students"]}
        name_parts = privacy.name_parts(names.values())
        tpl_ai, _ = privacy.teacher_words_for_ai(tpl, None, name_parts)  # the guidance without names (#59)
        focus = (tpl.get("focus", {}).get(lang) or tpl.get("focus", {}).get("en", "")) + assess.guidance(tpl_ai)
        pseudo = {sid: privacy.label(n) for sid, n in privacy.pseudonyms(cls).items()}  # shown in public mode
        R = {area: learning.rules_text(area, cls["subject"]) for area in learning.AREAS}
        material = self._material_text(a)
        todo = [sid for sid in student_ids if (a["submissions"].get(sid) or {}).get("transcript")
                and not self.done_before("assess:" + sid)]  # assessed before a pause
        if todo:
            self._wake(report)
        model = self.model()

        def wip_put(sid, key, field, value):
            """Interim result of one pupil, saved at once: after a pause (or a crash) the finished steps are kept."""
            with library._lock:
                a2 = library.get_assignment(assignment_id)
                sub2 = library.submission(a2, sid)
                w = sub2.get("wip") if (sub2.get("wip") or {}).get("key") == key else {"key": key, "parts": {}}
                if field == "part":
                    w["parts"][value[0]] = value[1]
                else:
                    w[field] = value
                sub2["wip"] = w
                library.save_assignment(a2)
        n_done, texts_kept, texts_older, told_language = 0, 0, 0, False
        step_secs = (config.load().get("assess_step_secs") or {}).get(model)  # measured on this computer
        # bar and remaining time (#165, #198): from the list of requests, with the speed measured on this class
        progress = plan.Progress({sid: plan.requests(language.for_ai(a, a["submissions"][sid]), a["submissions"][sid], (only or {}).get(sid), keep, model=model) for sid in todo}, step_secs, model)
        for i, sid in enumerate(todo):
            if self.cancelled():
                break
            t0 = time.time()
            # the pupil's work as it is NOW: a text the teacher corrected while the others were being assessed counts
            sub = as_now()["submissions"].get(sid) or {}
            if not sub.get("transcript"):  # its pages were taken away meanwhile
                progress.pupil(sid, [])
                report(step="assessed", share=progress.end()["share"])
                continue
            # the AI gets no names (#34): the name line says ▇▇▇ in the text and is covered on the photos
            text, read = privacy.mask_text(sub["transcript"], name_parts), (library.text_hash(sub["transcript"]), sub["pages"])
            heads = []  # pages whose head was covered for lack of line positions (#61)
            page_imgs = [photos.for_ai(assignment_id, pid, name_parts, first=i == 0, covered=heads)
                         for i, pid in enumerate(sub["pages"][:3])]
            if heads:
                report(step="covered_head", n=len(heads))
            first_img = page_imgs[0] if page_imgs else None

            def tick(what, part=None):
                """The next request begins."""
                report(step="assess", i=i, n=len(todo), name=names.get(sid, "?"), pseudo=pseudo.get(sid, "?"), what=what,
                       part=part, **progress.next(what, part))

            tok = lambda n: report(step="assess_tokens", tokens=n)
            redo = asked_for = (only or {}).get(sid)  # None = assess everything
            late = edits.touched_since(sub, asked)
            if sid in gone:
                ollama.notice("nt_task_gone", name=pseudo.get(sid, "?"))
            if redo is not None:
                redo = [p for p in redo if p not in late]
            late_tasks = sorted(p for p in (asked_for if redo is not None else (sub.get("assessment") or {}).get("parts") or {}) if p in late)
            if "confirmed" in late and sub.get("confirmed") or redo == []:  # the final word, or nothing left to ask
                if late_tasks or "confirmed" in late:
                    ollama.notice("nt_confirmed_meanwhile" if "confirmed" in late else "nt_changed_meanwhile",
                                  name=pseudo.get(sid, "?"), tasks=", ".join(late_tasks))
                progress.pupil(sid, [])
                report(step="assessed", share=progress.end()["share"])
                self.mark_done("assess:" + sid)
                continue
            if late_tasks:
                ollama.notice("nt_changed_meanwhile", name=pseudo.get(sid, "?"), tasks=", ".join(late_tasks))
            elif redo is None and late - {"confirmed"}:
                ollama.notice("nt_texts_changed_meanwhile", name=pseudo.get(sid, "?"))
            prev = sub.get("assessment") or {}
            seen = json.dumps([prev, bool(sub.get("confirmed"))], sort_keys=True)  # to notice the teacher's work meanwhile
            # language in handwriting is the teacher's (#296): the AI is not asked, and says so once
            a_now = as_now()
            asks, by_teacher = language.for_ai(a_now, sub, tpl), language.by_teacher(a_now, sub)
            if by_teacher and not told_language:
                told_language = True
                ollama.notice("nt_language_by_hand")
            mark_errors = asks.get("language", {}).get("mark_errors", True)
            mine = edits.stays(sub, keep, late)
            assess.apply_maximum(tpl, prev)  # for the tasks that stay
            here = {p["id"] for p in library.parts(tpl)}
            kept = [p for p in mine.get("parts") or {} if p in here] if redo is None else []  # stay as the teacher left them
            changed = edits.of(sub)
            kept += [p for p in changed.get("parts") or {} if redo is None and p in by_teacher and p not in kept]  # nothing would replace it
            # interim results of an interrupted run count only for the same task, criteria, model and kind of run
            wkey = hashlib.sha1(json.dumps([assess.basis(tpl), model, asked_for, mark_errors, text], sort_keys=True,
                                           ensure_ascii=False).encode()).hexdigest()
            wip = sub.get("wip") if (sub.get("wip") or {}).get("key") == wkey else {"parts": {}}
            whole = not wip.get("parts") and "errors" not in wip  # not taken up again: its time measures this computer (#165)
            progress.pupil(sid, plan.requests(asks, sub, redo, keep, done=wip, kept=kept, model=model))
            if redo is not None:  # parts only: language results stay as they were
                errors = sub.get("errors") or []
            elif mark_errors and "errors" in wip:
                errors = wip["errors"]
            elif mark_errors:
                tick("errors")
                errors = assess.language_errors(model, text, page_imgs, cls["subject"], fb_lang, rules=R["errors"],
                                                text_lang=subjects.text_language(cls),
                                                on_token=tok, cancel=self.cancelled)
                if not self.cancelled():
                    wip_put(sid, wkey, "errors", errors)
            else:  # the teacher switched language-error marking off for this task
                errors = []
            if mine.get("errors") and redo is None:  # parts only: the list is already the teacher's
                errors = edits.without_removed(errors, sub.get("removed_errors"))
            stats = (prev.get("error_stats") if redo is not None else assess.error_stats(text, errors) if mark_errors else None)
            result = {"parts": dict(prev.get("parts") or {}) if redo is not None else {p: prev["parts"][p] for p in kept}, "model": model,
                      "thinking": plan.level(),
                      "created": time.time(), "error_stats": stats, "quote_checks": assess.check_quotes(text, material)}
            if redo is not None:
                result.update({k: prev[k] for k in ("deduction", "deduction_ai", "language_scores") if k in prev})
            lang_cfg = tpl.get("language", {})
            if redo is None and mark_errors and lang_cfg.get("influence") == "deduction":
                d = assess.suggest_deduction(stats, lang_cfg.get("max_deduction", 2))
                result.update(deduction_ai=d, deduction=d)
            elif redo is None and changed.get("deduction") and lang_cfg.get("influence") == "deduction" and asks is not tpl:
                result.update({k: prev[k] for k in ("deduction", "deduction_ai")})  # the teacher's own stays
            for b in tpl["blocks"]:
                if b["kind"] != "parts":
                    continue
                for p in b["parts"]:
                    if self.cancelled():
                        break
                    if redo is not None and p["id"] not in redo:
                        continue
                    if p["id"] in kept:
                        continue
                    if p["id"] in by_teacher:
                        if redo is None or p["id"] not in result["parts"]:
                            result["parts"][p["id"]] = language.open_criterion()
                        continue
                    if p["id"] in wip["parts"]:  # assessed before the pause
                        result["parts"][p["id"]] = wip["parts"][p["id"]]
                        continue
                    tick("part", part=p["id"])
                    crit = {c["id"]: c for c in tpl.get("criteria") or []}
                    assessed = [crit[c] for c in p.get("criteria") or [] if c in crit]
                    grid = bool(b.get("grid"))  # a criterion of an official grid: the whole text, by its own levels (#44)
                    ctx = assess.Context(
                        text, focus if grid else assess.part_focus(tpl, p, focus), a.get("curriculum_refs") or [], fb_lang, address,
                        rules=R["marking"] + R["feedback"], material=material,
                        images=page_imgs if assess.photos_for(tpl, p, text) else None,  # only where needed
                        levels="" if grid else subjects.descriptors_text(cls["subject"], assessed, fb_lang),
                        standard=assess.teacher_standard(as_now(), p, plan.how(p, grid), sid, name_parts), names=name_parts)
                    if grid:
                        got = assess.assess_grid_criterion(model, p, b.get("task", ""), ctx, on_token=tok, cancel=self.cancelled)
                    else:
                        got = assess.assess_part(model, p, ctx, on_curriculum=lambda p=p: tick("curriculum", part=p["id"]),
                                                 on_token=tok, cancel=self.cancelled)
                    result["parts"][p["id"]] = got
                    if not self.cancelled():
                        wip_put(sid, wkey, "part", (p["id"], got))
            scored = next((b for b in tpl["blocks"] if b["kind"] == "grades"), None)
            if scored and redo is None and asks is not tpl:
                result["language_scores"] = language.open_scores(scored, prev)
            elif scored and redo is None and not self.cancelled():
                tick("language")
                units, _ = grading.grade_units(scale)
                worst, best = grading.grade_range(scale)
                hint = f"{scale['name']['en']}" if units else "0–15 points"
                result["language_scores"] = assess.assess_language_scored(
                    model, scored, text, errors, first_img, hint, worst, best, fb_lang, address,
                    labels=grading.language_labels(scale),
                    rules=R["marking"], year=cls.get("year", ""), on_token=tok, cancel=self.cancelled)
            first = sub.get("teacher_first") or {}
            _, first_ai = privacy.teacher_words_for_ai(tpl, first, name_parts)
            if not self.cancelled():
                tick("overall")
                result["feedback"] = assess.overall_feedback(model, text, privacy.mask_all({k: v for k, v in result["parts"].items() if k not in by_teacher}, name_parts),
                                                             errors, language.for_ai(a_now, sub, tpl_ai), fb_lang, address, rules=R["feedback"],
                                                             first_note=(first_ai.get("note") or "").strip(),
                                                             blocks=feedback_blocks.ai_blocks(export.sheet_layout(tpl), asks),
                                                             refs=a.get("curriculum_refs") or [], material=material,
                                                             levels=subjects.descriptors_text(cls["subject"], tpl.get("criteria") or [], fb_lang),
                                                             on_token=tok, cancel=self.cancelled)
                result["feedback"] = self._own_words(result["feedback"], sub["transcript"], cls, sid)
            fresh_parts = {k: v for k, v in result["parts"].items() if k not in kept and (redo is None or k in redo)}
            edits.remember_ai({"parts": fresh_parts, "feedback": result.get("feedback"),
                               "language_scores": result.get("language_scores") if redo is None else None})
            edits.carry_over(sub, result, redo is None, mine, late)
            if first and not self.cancelled():  # the teacher judged first → make the differences visible
                result["deviation"] = self._deviation(model, first, tpl, result, scale, lang, name_parts, asks=tick)
            progress.skip("deviation")
            if self.cancelled():
                break
            new_basis = assess.basis(tpl)
            untouched = set(kept) | ({p["id"] for p in library.parts(tpl)} - set(redo) if redo is not None else set())
            old_basis = prev.get("basis") or {}
            result["basis"] = {k: (old_basis.get(k) if k.split("#")[0] in untouched else v) for k, v in new_basis.items()}
            if redo is not None:  # the other tasks and the language still rest on the guidance they were assessed with (#237)
                result["basis"]["_g"] = old_basis.get("_g", new_basis["_g"])
            now_first = library.get_assignment(assignment_id)["submissions"].get(sid, {}).get("teacher_first")
            if now_first and now_first != (first or None) and not self.cancelled():  # entered while PenPal was working
                result["deviation"] = self._deviation(model, now_first, tpl, result, scale, lang, name_parts, asks=tick)
                if self.cancelled():  # stopped halfway: the assessment is complete, the comparison is not
                    result.pop("deviation")
            with library._lock:
                a = library.get_assignment(assignment_id)
                sub = library.submission(a, sid)
                now = [(as_now()["submissions"].get(sid) or {}).get("assessment") or {}, bool(sub.get("confirmed"))]
                if a["labels"] != task_keys:
                    edits.follow({"assessment": result}, task_keys, a["labels"], sub)
                sub.pop("wip", None)
                # the teacher confirmed or edited this pupil meanwhile, or took all pages away
                if json.dumps(now, sort_keys=True) != seen or not sub["transcript"]:
                    library.save_assignment(a)
                    ollama.notice("nt_kept_teacher", name=pseudo.get(sid, "?"))
                    n_done += 1
                    report(step="assessed", share=progress.end(time.time() - t0 if whole else None)["share"])
                    self.mark_done("assess:" + sid)
                    continue
                # the teacher's grade (first impression or chosen by hand) stays – it is theirs, not PenPal's
                result["text_hash"] = read[0]  # the text this assessment was made from – perhaps corrected since (#244)
                # assessed AGAIN: the teacher's own grade stays, but is to be checked once more (#151) – a grade
                # given before the first proposal (first impression) stays the teacher's check
                before, was_older = edits.state(sub), edits.older(sub)
                if not mine.get("errors") and redo is None:
                    sub["removed_errors"] = []
                sub.update(errors=errors, assessment=result, confirmed=False, pages_changed=set(sub["pages"]) != set(read[1]),
                           override_unchecked=bool(sub.get("final_override") and (now[0] or sub.get("override_unchecked"))))
                sub["made"] = {"from": before, "state": edits.state(sub)}  # undo in the chat: only while nothing changed since
                texts_older += keep and was_older
                texts_kept += bool((result.get("feedback") or {}).get("check"))
                library.save_assignment(a)
                learning.follow(a, cls, sid)  # a proposal again: it teaches once the teacher confirms it
            self.mark_done("assess:" + sid)
            n_done += 1
            state = progress.end(time.time() - t0 if whole else None)
            if whole:  # for the next estimate (half old, half new: one slow pupil does not throw it off)
                took = (time.time() - t0) / progress.spent
                step_secs = round(took if not step_secs else (step_secs + took) / 2, 1)
                config.update(assess_step_secs={**(config.load().get("assess_step_secs") or {}), model: step_secs})
            report(step="assessed", student=sid, refresh=True, share=state["share"])
        if n_done:
            self._log(assignment_id, "act_assess_done", "assess", n=n_done)
        if texts_kept:
            self._log(assignment_id, "act_feedback_kept", "assess", n=texts_kept)
        if texts_older:  # what could not be told apart was replaced – said, not silent
            self._log(assignment_id, "act_older_texts", "assess", n=texts_older)
        if n_done and not self.cancelled() and opinion.model():
            self.submit("opinion", "opinion", self.second_opinion, assignment_id, student_ids)

    # ------------------------------------------------------------ second opinion: another model, the same expectations (#167)

    @jobs.about(assignment="assignment_id", pupils="student_ids")
    def second_opinion(self, report, assignment_id: str, student_ids: list[str]):
        """Changes no proposal. Taken up again after a pause it goes on with the submissions that have none yet."""
        a, model = library.get_assignment(assignment_id), opinion.model()
        todo = opinion.due(a, student_ids)
        if not model or not todo:
            return
        if why := opinion.refused(self.hw()):
            return self._log(assignment_id, why, "assess", m=catalog.name_of(config.effective_models()["opinion"][1], model))
        cls, names = library.get_class(a["class_id"]), privacy._name_parts(library.get_class(a["class_id"]))
        done, failed = 0, 0
        try:
            self._wake(report, model)
            for i, sid in enumerate(todo):
                got = self._second_of(report, assignment_id, cls, sid, model, names, i, len(todo))
                if self.cancelled():
                    break
                done += 1
                if got:
                    failed += sum(t.get("none") == "failed" for t in got["tasks"].values())
                    with library.editing(assignment_id) as a:
                        sub = library.submission(a, sid)
                        if (sub.get("assessment") or {}).get("created") == got["made"]:  # not assessed again meanwhile
                            sub["opinion"] = got
                    report(step="opinion_of", refresh=True)
        finally:  # the assessing model gets the memory back, also after a stop
            if ollama._norm(model) not in {ollama._norm(n) for r, (n, _) in config.effective_models().items() if n and r != "opinion"}:
                ollama.unload(model)
        if failed:
            self._log(assignment_id, "so_failed", "assess", n=failed)
        if done < len(todo):
            return self._log(assignment_id, "so_stopped", "assess", done=done, of=len(todo))
        now = opinion.view(library.get_assignment(assignment_id))
        self._log(assignment_id, "so_done", "assess", n=sum(bool((now.get(sid) or {}).get("open")) for sid in todo), of=len(todo))

    def _second_of(self, report, assignment_id: str, cls: dict, sid: str, model: str, names, i: int, n: int) -> dict | None:
        """The second opinion on one submission, asked like the first: same expectations, guidance and standard, no names."""
        a = library.get_assignment(assignment_id)
        sub, tpl = a["submissions"].get(sid) or {}, a["template"]
        if not sub.get("transcript") or not sub.get("assessment"):
            return None
        lang, keys = config.load()["language"], edits.labels(a)
        tpl_ai, _ = privacy.teacher_words_for_ai(tpl, None, names)
        focus = (tpl.get("focus", {}).get(lang) or tpl.get("focus", {}).get("en", "")) + assess.guidance(tpl_ai)
        text, fb_lang = privacy.mask_text(sub["transcript"], names), subjects.feedback_language(tpl, cls)
        rules = learning.rules_text("marking", cls["subject"]) + learning.rules_text("feedback", cls["subject"])
        crit = {c["id"]: c for c in tpl.get("criteria") or []}
        out = {"made": sub["assessment"].get("created"), "at": time.time(), "model": model, "tasks": {}}
        had = (opinion.of(sub) or {}).get("tasks") or {}  # only what failed is asked again
        for b, p in ((b, p) for b in tpl["blocks"] if b["kind"] == "parts" for p in b["parts"]):
            r = (sub["assessment"].get("parts") or {}).get(p["id"])
            if not r or self.cancelled():
                continue
            if (had.get(keys[p["id"]]) or {}).get("checks"):
                out["tasks"][keys[p["id"]]] = had[keys[p["id"]]]
                continue
            if why := opinion.why_none(tpl, b, p, r, text):
                out["tasks"][keys[p["id"]]] = {"none": why}
                continue
            report(step="opinion", i=i, n=n, part=p["id"])
            ctx = assess.Context(text, assess.part_focus(tpl, p, focus), a.get("curriculum_refs") or [], fb_lang, tpl.get("address", "du"),
                                 rules=rules, material=self._material_text(a), names=names,
                                 levels=subjects.descriptors_text(cls["subject"], [crit[c] for c in p.get("criteria") or [] if c in crit], fb_lang),
                                 standard=assess.teacher_standard(a, p, plan.how(p), sid, names))
            try:
                with ollama.unannounced():
                    checks = assess.second_checks(model, p, ctx, cancel=self.cancelled)
            except ollama.Cancelled:
                raise
            except ollama.OllamaError as e:
                if self.cancelled():
                    return None
                log.warning("second opinion: task without an answer (%s)", e)
                checks = []
            out["tasks"][keys[p["id"]]] = {"checks": [{k: c[k] for k in ("expectation", "status", "note")} for c in checks]} if checks else {"none": "failed"}
        return out

    def _deviation(self, model: str, first: dict, tpl: dict, assessment: dict, scale: dict, lang: str,
                   name_parts: list[str], asks=None) -> dict:
        """The comparison with the first impression; stored with the teacher's words, asked without names (#59).
        asks("deviation") is called if the AI is asked at all."""
        ai_label = grading.checklist_grade(tpl, assessment, scale)
        gap = grading.grade_gap(first.get("grade"), ai_label, scale)
        out = {"for": [first.get("grade"), first.get("note")], "ai_label": ai_label, "gap": gap, "summary": "", "points": []}
        if gap or (first.get("note") or "").strip():  # same grade and no notes: nothing to explain
            if asks:
                asks("deviation")
            tpl_ai, first_ai = privacy.teacher_words_for_ai(tpl, first, name_parts)
            out.update(assess.explain_deviation(model, first_ai, ai_label, gap, privacy.mask_all(assessment.get("parts") or {}, name_parts), tpl_ai,
                                                lang, cancel=self.cancelled))
        return out

    @jobs.about(assignment="assignment_id", pupil="student_id")
    def explain_deviation(self, report, assignment_id: str, student_id: str):
        """After the teacher entered (or changed) the first impression of an already assessed pupil."""
        a = library.get_assignment(assignment_id)
        sub = a["submissions"].get(student_id) or {}
        first, ass = sub.get("teacher_first"), sub.get("assessment")
        if not first or not ass:
            return
        cls = library.get_class(a["class_id"])
        scale = scales.for_class(cls, config.load().get("custom_scales"), a)
        self._wake(report)
        report(step="deviation")
        dev = self._deviation(self.model(), first, a["template"], ass, scale, config.load()["language"],
                              privacy._name_parts(cls))
        if self.cancelled():
            return
        with library.editing(assignment_id) as a:
            sub = library.submission(a, student_id)
            if sub.get("assessment") and sub.get("teacher_first") == first:  # still the same impression
                sub["assessment"]["deviation"] = dev
        report(step="deviation_done", student=student_id, refresh=True)

    # ------------------------------------------------------------ learning from the teacher's corrections

    @jobs.about()
    def learn(self, report):
        if not learning.pending():
            report(step="learned", added=0, updated=0, refresh=True)
            return
        self._wake(report)
        report(step="learning", n=learning.pending())
        names = [s["name"] for c in library.list_classes() for s in c["students"]]
        res = learning.learn(self.model(), names, cancel=self.cancelled,
                             on_token=lambda n: report(step="learning", tokens=n))
        report(step="learned", **res, refresh=True)

    # ------------------------------------------------------------ fairness: same content, same judgement

    @jobs.about(assignment="assignment_id")
    def check_consistency(self, report, assignment_id: str):
        a = library.get_assignment(assignment_id)
        lang = config.load()["language"]
        hidden = privacy._name_parts(library.get_class(a["class_id"]))
        asks, flags, done = consistency.requests(a, hidden), [], 0
        if asks:
            self._wake(report)
        for kind, j in asks:
            if self.cancelled():
                break
            report(step="consistency", i=done, n=len(asks), part=j["part"])
            flags += consistency.findings(self.model(), kind, j, a, hidden, lang, cancel=self.cancelled)
            done += 0 if self.cancelled() else 1
        with library.editing(assignment_id) as a:
            a["consistency"] = {"at": time.time(), "flags": flags, "checked": len(consistency.judgements(a, hidden)),
                                **({"stopped": [done, len(asks)]} if done < len(asks) else {})}
        self._log(assignment_id, "as_cons_title" if flags else "as_cons_stopped" if done < len(asks) else "as_cons_ok_short", "assess",
                  n=len(flags), **({"done": done, "of": len(asks)} if done < len(asks) else {}))
        report(step="consistency_done", flags=len(flags), done=done, of=len(asks), refresh=True)

    # ------------------------------------------------------------ export

    @staticmethod
    def _originals(a: dict, sub: dict) -> tuple[list, bool]:
        """The pupil's pages as the teacher marked them (the improved picture, if shown, with the strokes made on it), and
        whether one is missing: deleted while the output runs, lost or damaged. Photos deleted to save data are not missed."""
        out, lost = [], False
        for p in (p for pid in sub.get("pages", []) for p in a["pages"] if p["id"] == pid and not p.get("deleted")):
            try:
                out.append(export.page_with_ink(photos.resolve({"kind": "page", "aid": a["id"], "pid": p["id"]})[1], p.get("ink")))
            except Exception as e:  # noqa: BLE001 – one page does not cost the class its output
                logging.getLogger("penpal").warning("original page left out: %s", type(e).__name__)
                lost = True
        return out, lost

    @jobs.about(assignment="assignment_id")
    def export_all(self, report, assignment_id: str, what: list[str]):
        a = library.get_assignment(assignment_id)
        cls = library.get_class(a["class_id"])
        lang = config.load()["language"]
        tpl_lang = subjects.feedback_language(a["template"], cls)
        scale = scales.for_class(cls, config.load().get("custom_scales"), a)
        out = library.out_dir("results", assignment_id, stamp=True)  # never overwrites an earlier output (#32)
        students = [s for s in cls["students"] if (a["submissions"].get(s["id"]) or {}).get("assessment")
                    or (a["submissions"].get(s["id"]) or {}).get("transcript")]
        n = len(students) * sum(w in what for w in ("feedback", "marked")) + ("overview" in what) + ("classpdf" in what)
        k, office, told = 0, export.office(), {}  # told: {text key: [pupils]}, said at the end
        sheets = {}  # feedback sheet → pupil, in class-list order – for the class PDF
        shown = {}  # pupil → name as on the files
        import tempfile
        sheet_tmp = Path(tempfile.mkdtemp(prefix="penpal-sheets-")) if "classpdf" in what and "feedback" not in what else None
        names = [library._slug(s["name"]) for s in students]
        no_pdf_yet: list[Path] = []

        def make_pdfs():  # what fails: the Word file is there, the teacher is told
            made = export.to_pdfs(no_pdf_yet, out, export.pdf_timeout(len(no_pdf_yet)), self.cancelled)
            for f in (f for f in no_pdf_yet if f not in made):
                told.setdefault("sf_pdf_missing" if office else "sf_no_pdf", []).append(sheets[f])
            no_pdf_yet.clear()
        for s, safe in zip(students, names):
            if self.cancelled():  # Stop: the files written so far stay, the rest is not made
                break
            sub = a["submissions"][s["id"]]
            if names.count(safe) > 1:  # two pupils with the same name: each keeps their own files
                which = f" ({privacy.label(privacy.pseudonyms(cls).get(s['id'], 0))})"
                safe, shown[s["id"]] = safe + which, s["name"] + which
            else:
                shown[s["id"]] = s["name"]
            if "feedback" in what and sub.get("assessment"):
                k += 1
                report(step="export", i=k, n=n, name=s["name"])
                f = export.feedback_doc(out / f"{safe} – Feedback.docx", cls, a, s, sub, scale, tpl_lang)
                sheets[f] = s["id"]
                if "pdf" in what:
                    no_pdf_yet.append(f)
                    if len(no_pdf_yet) == export.PDF_GROUP:
                        make_pdfs()
            elif sheet_tmp and sub.get("assessment"):  # only for the class PDF: kept on their own only if missing in it
                sheets[export.feedback_doc(sheet_tmp / f"{safe} – Feedback.docx", cls, a, s, sub, scale, tpl_lang)] = s["id"]
            if "marked" in what and sub.get("transcript"):
                k += 1
                report(step="export", i=k, n=n, name=s["name"])
                pictures, lost = self._originals(a, sub)
                if lost:
                    told.setdefault("sf_photos_missing", []).append(s["id"])
                _, left = export.marked_text_doc(out / f"{safe} – Text.docx", cls, a, s, sub, tpl_lang, pictures)
                if left:
                    told.setdefault("sf_marks_left_out", []).extend([s["id"]] * left)
        make_pdfs()  # the last ones – also after Stop: every sheet written so far has its PDF

        def say():
            for key, ids in told.items():
                names = ", ".join(shown[x] for x in dict.fromkeys(ids))  # a pupil missing twice is named once
                p = {} if key in ("sf_no_pdf", "sf_class_pdf_failed") else {"names": names}
                self._say(assignment_id, key, **({"n": len(ids)} if key == "sf_marks_left_out" else {}), **p)
        if self.cancelled():
            if sheet_tmp:
                shutil.rmtree(sheet_tmp, ignore_errors=True)
            self._log(None, "act_exported_n", n=k)
            say()
            report(step="exported", folder=str(out), partial=True, refresh=True)
            return
        if "classpdf" in what:  # overview with charts + every feedback sheet, one PDF
            from . import classreport
            report(step="export", i=max(n - ("overview" in what), 1), n=n, name=a["title"])
            dest = out / f"{library._slug(a['title'])} – Klasse.pdf"
            made, missing = classreport.class_pdf(dest, cls, a, scale, lang, list(sheets), self.cancelled)
            if not made:
                told.setdefault("sf_class_pdf_failed" if office else "sf_no_pdf", [])
            elif missing:
                told.setdefault("sf_pdf_missing", []).extend(sheets[f] for f in missing)
            if sheet_tmp:
                for f in missing:
                    shutil.move(f, out / f.name)
                shutil.rmtree(sheet_tmp, ignore_errors=True)
        if "overview" in what:
            report(step="export", i=n, n=n, name="Excel")
            export.overview_xlsx(out / f"{library._slug(a['title'])} – Übersicht.xlsx", cls, a, scale, lang)
        self._log(None, "act_exported_n", n=k + ("overview" in what) + ("classpdf" in what))
        say()
        report(step="exported", folder=str(out), refresh=True)
