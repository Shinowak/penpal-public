"""Where PenPal keeps things – chosen by the teacher during setup, changeable later.

    library   classes, photos, assessments            (default: Documents/PenPal)
    output    feedback sheets, Excel, texts, prints   (default: inside each assignment's folder)
    models    the AI models – several GB              (default: Ollama's own folder)
    ollama    the AI engine program                   (default: the system's program folder)
    app       PenPal itself – chosen in the installer (shown only)

Moving keeps everything: same drive = instant rename, other drive = copy, check, switch over, then delete the old copy.
"""

import contextlib
import filecmp
import json
import logging
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from . import config, instance

log = logging.getLogger("penpal")

KINDS = ("library", "output", "models", "ollama")


def _existing(path: Path) -> Path:
    p = Path(path).expanduser()
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


def free_gb(path) -> float:
    try:
        return round(shutil.disk_usage(_existing(Path(path))).free / 1e9, 1)
    except OSError:
        return 0.0


def size_gb(path) -> float:
    total = 0
    p = Path(path)
    if not p.exists():
        return 0.0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                pass
    return round(total / 1e9, 2)


def writable(path) -> bool:
    """Can PenPal create files there? (Creates the folder if needed; leaves nothing behind.)"""
    p = Path(path).expanduser()
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / f".penpal-{uuid.uuid4().hex[:8]}"
        probe.write_bytes(b"ok")
        probe.unlink()
        return True
    except OSError:
        return False


def same_drive(a, b) -> bool:
    try:
        return _existing(Path(a)).stat().st_dev == _existing(Path(b)).stat().st_dev
    except OSError:
        return False


def inside(child, parent) -> bool:
    try:
        Path(child).resolve().relative_to(Path(parent).resolve())
        return True
    except ValueError:
        return False


# ------------------------------------------------------------------ the AI engine and its models

_service = {"at": 0.0, "on": False}


def system_service() -> bool:
    """Linux: Ollama runs as a system service (own user) – its folders are set by the administrator, not by PenPal.
    Asked at most once a minute (the window asks often; the answer changes rarely)."""
    import time
    if not sys.platform.startswith("linux") or not shutil.which("systemctl"):
        return False
    if time.time() - _service["at"] < 60:
        return _service["on"]
    try:
        r = subprocess.run(["systemctl", "is-active", "ollama"], capture_output=True, text=True, timeout=5)
        on = r.stdout.strip() == "active"
    except (OSError, subprocess.SubprocessError):
        on = False
    _service.update(at=time.time(), on=on)
    return on


def default_models_dir() -> Path:
    if os.environ.get("OLLAMA_MODELS"):
        return Path(os.environ["OLLAMA_MODELS"])
    if system_service():
        return Path("/usr/share/ollama/.ollama/models")
    return Path.home() / ".ollama" / "models"


def models_dir() -> Path:
    s = config.load().get("models_dir")
    return Path(s) if s else default_models_dir()


def default_ollama_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / "Ollama"
    if sys.platform == "darwin":
        return Path("/Applications") if os.access("/Applications", os.W_OK) else Path.home() / "Applications"
    return Path("/usr/local")  # the official Linux installer decides (administrator rights)


def ollama_dir() -> Path:
    s = config.load().get("ollama_dir")
    return Path(s) if s else default_ollama_dir()


def app_dir() -> Path:
    """Where this PenPal runs from (packaged app or source folder)."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        for p in exe.parents:  # macOS: …/PenPal.app/Contents/MacOS/PenPal → the .app
            if p.suffix == ".app":
                return p
        return exe.parent
    return Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------ overview for setup and settings

def default_path(kind: str):
    from . import library
    return {"library": library._documents() / "PenPal", "output": None, "models": default_models_dir(),
            "ollama": default_ollama_dir()}[kind]


def overview(need_models_gb: float = 0.0, engine: str | None = None) -> dict:
    """engine: the one being set up (default: the one in use) – each keeps its models in a folder of its own."""
    from . import engines, library, ollama
    with engines.using(engine or engines.name()):
        other = engines.current()
        rows = _overview(need_models_gb, library, ollama)
        if not other:
            return rows
        here, there = other.models_dir(), bool(other.find_binary())
        rows.pop("ollama")
        rows["models"] = {"path": str(here), "default": str(here), "custom": False,
                          "free_gb": free_gb(here), "need_gb": need_models_gb, "used_gb": size_gb(here) if here.exists() else 0.0,
                          "changeable": not there, "why_fixed": "engine" if there else None}
        return rows


def _overview(need_models_gb: float, library, ollama) -> dict:
    s = config.load()
    lib = library.root()
    out = s.get("output_dir")
    service = system_service()
    installed = bool(ollama.find_binary())
    mdir = models_dir()
    rows = {
        "library": {"path": str(lib), "default": str(default_path("library")), "custom": bool(s.get("library")),
                    "free_gb": free_gb(lib), "used_gb": size_gb(lib), "changeable": True},
        "output": {"path": out, "default": None, "custom": bool(out), "free_gb": free_gb(out or lib), "changeable": True},
        "models": {"path": str(mdir), "default": str(default_models_dir()), "custom": bool(s.get("models_dir")),
                   "free_gb": free_gb(mdir), "need_gb": need_models_gb, "used_gb": size_gb(mdir) if mdir.exists() else 0.0,
                   "changeable": not service, "why_fixed": "service" if service else None},
        "ollama": {"path": str(ollama_dir() if not installed else Path(ollama.find_binary()).parent),
                   "default": str(default_ollama_dir()), "custom": bool(s.get("ollama_dir")), "installed": installed,
                   "free_gb": free_gb(ollama_dir()),
                   "changeable": not installed and sys.platform in ("win32", "darwin"),
                   "why_fixed": "installed" if installed else ("linux" if sys.platform.startswith("linux") else None)},
        "app": {"path": str(app_dir()), "changeable": False},
    }
    return rows


def check(kind: str, path: str, need_gb: float = 0.0) -> dict:
    """Is this a good place? Returns {"ok": bool, "key": text key of the problem, "free_gb"}."""
    p = Path(path).expanduser()
    from . import library
    if kind == "output" and p.resolve() == library.root().resolve():
        return {"ok": False, "key": "pl_err_same_as_library", "free_gb": free_gb(p)}
    # an installed PenPal's folder is emptied on every update: the packaged app, or Linux's install from source
    installed = getattr(sys, "frozen", False) or (app_dir() / ".penpal-install").is_file()
    if kind in ("library", "output", "models") and inside(p, app_dir()) and installed:
        return {"ok": False, "key": "pl_err_in_app", "free_gb": free_gb(p)}
    if not writable(p):
        return {"ok": False, "key": "pl_err_not_writable", "free_gb": free_gb(p)}
    f = free_gb(p)
    if need_gb and f < need_gb + 1:
        return {"ok": False, "key": "pl_err_space", "free_gb": f}
    return {"ok": True, "key": None, "free_gb": f}


# ------------------------------------------------------------------ moving

LOG = ".penpal-umzug.json"  # in the target while something moves there: what PenPal itself put there, or is about to
PART = ".umzug"             # a file that is just being copied


class MoveFailed(OSError):
    """The move failed and not everything could be put back. split: some of the data is in the new place only."""

    def __init__(self, stuck: int, split: bool):
        super().__init__(f"{stuck} file(s) or folder(s) not put back")
        self.stuck, self.split = stuck, split


def move_tree(src: Path, dst: Path, progress=None, lock=None, switch=None) -> dict:
    """Move everything inside src into dst (merging). Same drive: rename; else copy file by file, then delete.
    progress(done_bytes, total_bytes). lock: held while files are saved. switch() – from now on dst counts – is called
    when everything is there and before anything is deleted (#240). Fails: everything is as before (else MoveFailed).
    Cut off: called again it goes on, by the list in the target. Returns {'aside': files of dst with another content,
    kept under a new name, 'left': files that stayed in src}."""
    src, dst = Path(src), Path(dst)
    if not src.exists() or src.resolve() == dst.resolve():
        return {"aside": 0, "left": 0}
    if inside(dst, src):
        raise ValueError("target is inside the source folder")
    dst.mkdir(parents=True, exist_ok=True)
    way = _rename_all if same_drive(src, dst) else _copy_all
    out = way(src, dst, progress or (lambda d, t: None), lock or contextlib.nullcontext(), switch or (lambda: None))
    _remove_empty(src)
    return out


def move_begun(src, dst) -> bool:
    """Has PenPal put something from src into dst, or was about to?"""
    return _read_log(Path(src), Path(dst)) is not None


def forget_move(dst: Path) -> None:
    """The move into dst is finished or undone."""
    with contextlib.suppress(OSError):
        (dst / LOG).unlink(missing_ok=True)


def _read_log(src: Path, dst: Path) -> dict | None:
    try:
        data = json.loads((dst / LOG).read_text(encoding="utf-8"))
        return data if data["from"] == str(src) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_log(src: Path, dst: Path, **data) -> None:
    config.write_safely(dst / LOG, json.dumps({"from": str(src), **data}).encode("utf-8"))


def _same_file(a: Path, b: Path) -> bool:
    return a.is_file() and b.is_file() and filecmp.cmp(a, b, shallow=False)


def _free_name(path: Path) -> Path:
    n, p = 2, path
    while p.exists():
        p = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return p


# same drive: a list of renames, written down first – it can be finished or taken back, also after a power cut

def _rename_all(src: Path, dst: Path, progress, lock, switch) -> dict:
    with lock:
        steps = [(Path(a), Path(b)) for a, b in (_read_log(src, dst) or {}).get("steps", [])]
        try:
            _rename(steps)
            steps += _plan(src, dst)  # after a cut-off move: what is still there
            _write_log(src, dst, steps=[(str(a), str(b)) for a, b in steps])
            _rename(steps)
            switch()
        except Exception as e:  # e.g. a file open in another program: everything back, never half here and half there
            stuck = _take_back(steps)
            if stuck:
                raise MoveFailed(stuck, split=True) from e  # the list stays: the next start tries again
            forget_move(dst)
            raise
    forget_move(dst)
    progress(1, 1)
    return {"aside": sum(a.parent == b.parent for a, b in steps), "left": 0}


def _plan(src: Path, dst: Path) -> list[tuple[Path, Path]]:
    """The renames that bring everything in src into dst; a file of dst with another content gets a new name first."""
    steps = []
    for item in sorted(src.iterdir()):
        target = dst / item.name
        if item.name in (LOG, instance.LOCK):
            continue
        if item.is_dir() and target.is_dir():
            steps += _plan(item, target)
            continue
        if target.exists() and not _same_file(item, target):
            steps.append((target, _free_name(target)))
        steps.append((item, target))
    return steps


def _rename(steps: list) -> None:
    for a, b in steps:
        if not a.exists():
            continue  # done before
        if not b.exists():
            a.rename(b)
        elif _same_file(a, b):
            a.replace(b)


def _take_back(steps: list) -> int:
    """Undo the renames, the last one first. One that fails does not stop the others. Returns how many failed."""
    stuck = 0
    for a, b in reversed(steps):
        if a.exists() or not b.exists():
            continue
        try:
            b.rename(a)
        except OSError as e:
            log.warning("not moved back (%s)", type(e).__name__)
            stuck += 1
    return stuck


# other drive: copy, catch up with what changed meanwhile, switch over, delete

def _files(folder: Path) -> list[Path]:
    return [Path(r) / f for r, _, fs in os.walk(folder) for f in fs if f not in (LOG, instance.LOCK)]


def _stamp(f: Path) -> tuple:
    st = f.stat()
    return st.st_size, st.st_mtime_ns, st.st_ino


def _changed(f: Path, was: tuple | None) -> bool:
    try:
        return _stamp(f) != was
    except FileNotFoundError:
        return False  # gone just now


class _Copies:
    """The copies PenPal makes in dst. Each is written down in the target before it is made, with the size and time it
    will have, so that a later try knows them as its own; files that were there before are only ever renamed."""

    def __init__(self, src: Path, dst: Path):
        self.src, self.dst = src, dst
        before = _read_log(src, dst) or {}
        self.own: dict[str, list] = before.get("own", {})  # relative path → [[size, time], …]
        self.aside: list[list[str]] = before.get("aside", [])
        self.done: dict[Path, tuple] = {}  # copied in this run, as the original was then

    def target(self, f: Path) -> Path:
        return self.dst / f.relative_to(self.src)

    def save(self) -> None:
        _write_log(self.src, self.dst, own=self.own, aside=self.aside)

    def _is_own(self, rel: str) -> bool:
        """Made by PenPal and unchanged since (some drives keep times only to two seconds)."""
        with contextlib.suppress(FileNotFoundError):
            size, at, _ = _stamp(self.dst / rel)
            return any(size == s and abs(at - t) <= 2e9 for s, t in self.own.get(rel, []))
        return False

    def announce(self, files: list[Path]) -> None:
        """Write down what is copied next. What another file of the target is in the way of gets a new name."""
        changed = False
        for f in files:
            with contextlib.suppress(FileNotFoundError):  # deleted meanwhile
                rel, t, (size, at, _) = str(f.relative_to(self.src)), self.target(f), _stamp(f)
                if t.exists() and not self._is_own(rel):
                    if _same_file(f, t):
                        if rel not in self.own:
                            continue  # already there, and not PenPal's to delete
                    elif not any(a == str(t) and not Path(b).exists() for a, b in self.aside):
                        self.aside.append([str(t), str(_free_name(t))])
                        changed = True
                if [size, at] not in self.own.setdefault(rel, []):
                    self.own[rel].append([size, at])
                    changed = True
        if changed:
            self.save()
        for a, b in self.aside:
            if Path(a).exists() and not Path(b).exists() and not self._is_own(str(Path(a).relative_to(self.dst))):
                Path(a).rename(b)

    def copy(self, f: Path) -> None:
        t = self.target(f)
        try:
            was = _stamp(f)
            if not _same_file(f, t):
                if list(was[:2]) not in self.own.get(str(f.relative_to(self.src)), []):
                    self.announce([f])
                t.parent.mkdir(parents=True, exist_ok=True)
                part = t.with_name(t.name + PART)
                shutil.copy2(f, part)
                if part.stat().st_size != was[0] and _stamp(f) == was:
                    raise OSError(f"copy of {f} incomplete")
                with open(part, "rb+") as h:
                    os.fsync(h.fileno())
                part.replace(t)
            self.done[f] = was
        except FileNotFoundError:
            if f.exists():
                raise  # else deleted meanwhile

    def drop(self, rels) -> int:
        """Delete these copies again. Returns how many are still there: changed since, or not to be deleted now."""
        left = 0
        for rel in rels:
            t = self.dst / rel
            try:
                t.with_name(t.name + PART).unlink(missing_ok=True)
                if self._is_own(rel):
                    t.unlink()
                left += rel in self.own and t.exists()
            except OSError:
                left += 1
        for top in {Path(rel).parts[0] for rel in rels if len(Path(rel).parts) > 1}:
            _remove_empty(self.dst / top)
        return left

    def undo(self) -> int:
        left = self.drop(list(self.own))
        for a, b in self.aside:
            if Path(b).exists() and not Path(a).exists():
                try:
                    Path(b).rename(a)
                except OSError:
                    left += 1
        if not left:
            forget_move(self.dst)
        return left


def _copy_all(src: Path, dst: Path, progress, lock, switch) -> dict:
    copies = _Copies(src, dst)
    try:
        todo = _files(src)
        copies.announce(todo)
        sizes = {f: f.stat().st_size for f in todo if f.exists()}
        total, done = sum(sizes.values()) or 1, 0
        for r, _, _ in os.walk(src):  # empty folders too
            (dst / Path(r).relative_to(src)).mkdir(parents=True, exist_ok=True)
        for f in todo:  # copy everything first – nothing is deleted until all copies are complete
            copies.copy(f)
            done += sizes.get(f, 0)
            progress(done, total)
        with lock:
            now = _files(src)
            new = [f for f in now if _changed(f, copies.done.get(f))]
            copies.announce(new)
            for f in new:
                copies.copy(f)
            # deleted by the teacher since it was copied, now or before a cut-off: must not come back
            if copies.drop(set(copies.own) - {str(f.relative_to(src)) for f in now}):
                raise OSError("copies of deleted files cannot be removed")
            for r, _, _ in os.walk(dst):
                config.sync_dir(Path(r))
            switch()
    except Exception as e:
        left = copies.undo()
        if left:
            raise MoveFailed(left, split=False) from e
        raise
    forget_move(dst)
    return {"aside": len(copies.aside), "left": _delete_copied(src, copies, lock)}


def _delete_copied(src: Path, copies: _Copies, lock) -> int:
    left = 0
    for f in _files(src):
        try:
            with lock:
                t = copies.target(f)
                if _changed(f, copies.done.get(f)) and (not t.exists() or f.stat().st_mtime_ns > t.stat().st_mtime_ns):
                    t.parent.mkdir(parents=True, exist_ok=True)  # saved into the old folder at the moment of the switch
                    shutil.copy2(f, t)
                f.unlink()
        except FileNotFoundError:
            continue
        except OSError:  # open in another program: the data is in the new place, the rest is named to the teacher
            left += 1
    return left


def _remove_empty(folder: Path) -> None:
    for root, dirs, files in os.walk(folder, topdown=False):
        if not files and not os.listdir(root):
            try:
                os.rmdir(root)
            except OSError:
                pass
