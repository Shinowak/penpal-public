"""Which program runs the AI on this computer: Ollama (the default, ollama.py itself) or an engine that speaks the OpenAI
interface – each one a class here with the same few methods. ollama.py asks current() and hands the work over.

Network use: install() and pull() download from the engine's own site and from huggingface.co (once, in the setup);
everything else talks only to 127.0.0.1 (this computer)."""

import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config

log = logging.getLogger("penpal.engines")
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_chosen = threading.local()
tell = lambda key, p=None: None  # noqa: E731 – set by the Api: something the teacher must know (a notice)


def name() -> str:
    return getattr(_chosen, "name", None) or config.load().get("engine") or "ollama"


def current():
    """The engine in use – None: Ollama."""
    return ENGINES.get(name())


@contextlib.contextmanager
def using(engine: str, folder: str | None = None):
    """Only this thread works with another engine (the setup tries it, while running jobs keep the one in use).
    folder: where the teacher wants its models – saved only when the engine is taken over."""
    before = getattr(_chosen, "name", None), getattr(_chosen, "folder", None)
    _chosen.name, _chosen.folder = engine, folder
    try:
        yield
    finally:
        _chosen.name, _chosen.folder = before


def folder_of(engine: str) -> str | None:
    """The folder the teacher chose for this engine's models (None: the engine's own)."""
    if getattr(_chosen, "name", None) == engine and getattr(_chosen, "folder", None):
        return _chosen.folder
    return (config.load().get("engine_dirs") or {}).get(engine)


def _fail(key: str, detail: str = ""):
    from . import ollama
    return ollama.OllamaError(key, detail)


class Magnitude:
    """magnitude.dev: its command manages the models, its service answers (default port 10100)."""
    label = "Magnitude"
    OURS = False  # its service may work for other programs, too
    SCRIPTS = {"windows": "https://magnitude.dev/install.ps1", "mac": "https://magnitude.dev/install.sh",
               "linux": "https://magnitude.dev/install.sh"}
    STUCK = 900.0  # seconds without any change after which a download counts as failed
    LIST_FOR = 5.0  # seconds one answer of the (slow) list command is used for the top bar and the panel

    def __init__(self):
        self._seen = {"at": 0.0, "models": []}

    @property
    def url(self) -> str:
        return os.environ.get("PENPAL_MAGNITUDE_URL", "http://127.0.0.1:10100/inference/v1")

    # ---- the program

    def find_binary(self) -> str | None:
        exe = "magnitude.exe" if sys.platform == "win32" else "magnitude"
        own = Path.home() / ".magnitude" / "bin" / exe
        places = [own, Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Magnitude CLI" / exe]
        return next((str(p) for p in places if p.is_file()), None) or shutil.which("magnitude")

    @staticmethod
    def _env() -> dict:
        return dict(os.environ, DO_NOT_TRACK="1")

    def _command(self, *args, timeout: float = 60) -> dict:
        exe = self.find_binary()
        if not exe:
            raise _fail("err_not_installed", self.label)
        try:
            r = subprocess.run([exe, *args, "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, env=self._env(), creationflags=NO_WINDOW)
        except (OSError, subprocess.SubprocessError) as e:
            raise _fail("err_ollama", f"{self.label}: {e}") from e
        for text in (r.stdout, r.stderr):
            try:
                got = json.loads(text)
            except ValueError:
                continue
            if isinstance(got, dict) and got.get("error"):
                from . import openai_api
                raise _fail("err_ollama", openai_api.message_of(got["error"]))
            return got
        if r.returncode:
            raise _fail("err_ollama", (r.stderr or r.stdout).strip()[:500])
        return {}

    def version(self) -> str | None:
        """Running? Then its version ("" if it does not say), else None."""
        try:
            with urllib.request.urlopen(self.url + "/models", timeout=2) as r:
                r.read()
        except (OSError, ValueError):
            return None
        exe = self.find_binary()
        try:
            return subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10, env=self._env(),
                                  creationflags=NO_WINDOW).stdout.strip() if exe else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    def serving(self) -> bool:
        return self.is_running()

    def loading(self) -> bool:
        return False  # it loads the model with a request

    def is_running(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/models", timeout=2) as r:
                r.read()
            return True
        except (OSError, ValueError):
            return False

    def start(self, log=lambda *_: None, wait: float = 60) -> None:
        if self.is_running():
            return
        from . import ollama
        exe = self.find_binary()
        if not exe:
            raise _fail("err_not_installed", self.label)
        log(f"starting Magnitude from {exe}")
        kw = {"creationflags": NO_WINDOW | 0x00000008} if sys.platform == "win32" else {"start_new_session": True}
        try:
            subprocess.Popen([exe, "serve"], env=self._env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, **kw)
        except OSError as e:
            raise _fail("err_start", str(e)) from e
        t0 = time.time()
        while time.time() - t0 < wait:
            if self.is_running():
                return
            if ollama.aborted():
                raise ollama.Cancelled()
            time.sleep(0.5)
        raise _fail("err_start", f"Magnitude did not answer within {wait:.0f} s")

    def stop(self, log=lambda *_: None, wait: float = 20) -> bool:
        if not self.is_running():
            return True
        log("stopping Magnitude")
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/IM", "magnitude.exe"], creationflags=NO_WINDOW, capture_output=True)
        else:
            subprocess.run(["pkill", "-f", "magnitude serve"], capture_output=True)
        t0 = time.time()
        while time.time() - t0 < wait:
            if not self.is_running():
                return True
            time.sleep(0.5)
        return False

    def install(self, os_name: str, step, progress, log, target_dir: str | None = None) -> None:
        """The official script, for this user only (no administrator rights). It checks the download's signature."""
        from . import ollama
        url = self.SCRIPTS[os_name]
        file = Path(tempfile.mkdtemp(prefix="penpal-")) / Path(url).name
        log(f"downloading {url}")
        step("inst_download")
        ollama._download(url, file, progress)
        step("inst_run")
        fresh = not (Path.home() / ".magnitude" / "config.json").exists()
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(file)] if os_name == "windows" else ["sh", str(file)]
        r = subprocess.run(cmd, env=self._env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                           creationflags=NO_WINDOW)
        if r.returncode or not self.find_binary():
            raise _fail("err_install", (r.stderr or r.stdout).strip()[-500:])
        if fresh:  # a Magnitude the teacher set up before keeps its settings
            self._settings(autoDownloadUpdates=False, **self._models_folder())
        step("inst_start")
        self.start(log, wait=120)

    def models_dir(self) -> Path:
        """Where this engine keeps its models on this computer."""
        try:
            d = json.loads((Path.home() / ".magnitude" / "config.json").read_text(encoding="utf-8")).get("modelsDirectory")
        except (OSError, ValueError, AttributeError):
            d = None
        return Path(d or self._models_folder().get("modelsDirectory") or Path.home() / ".magnitude" / "models")

    @staticmethod
    def _models_folder() -> dict:
        d = folder_of("magnitude")
        return {"modelsDirectory": str(Path(d) / "magnitude")} if d else {}

    @staticmethod
    def _settings(**changes) -> None:
        f = Path.home() / ".magnitude" / "config.json"
        try:
            have = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
            f.write_text(json.dumps({**have, **changes}, indent=2), encoding="utf-8")
        except (OSError, ValueError) as e:
            log.warning("could not write Magnitude's settings: %s", e)

    # ---- models

    def _models(self, fresh: bool = True) -> list[dict]:
        if fresh or time.time() - self._seen["at"] > self.LIST_FOR:
            self._seen = {"models": self._command("models", "list").get("models") or [], "at": time.time()}
        return self._seen["models"]

    @staticmethod
    def _state(m: dict) -> dict:
        return m.get("acquisitionState") or {}

    def installed_models(self) -> list[str]:
        return [m["modelId"] for m in self._models() if self._state(m).get("residencyState") or self._state(m).get("installation")]

    def loaded(self) -> list[dict]:
        return [{"name": m["modelId"], "model": m["modelId"]} for m in self._models(fresh=False)
                if (self._state(m).get("residencyState") or {}).get("_tag") == "Ready"]

    def unload(self, model: str) -> None:
        self._command("models", "stop", model)
        self._seen["at"] = 0.0

    def ready(self, model: str, stopped=lambda: False) -> None:
        """Nothing to do: it loads the model with the request."""

    def changed(self) -> None:
        """A model was loaded or used: ask again before saying what is loaded."""
        self._seen["at"] = 0.0

    def pull(self, ref: str, progress, log, stopped=lambda: False) -> str:
        """Download a model with the accelerator Magnitude recommends for it; PenPal's one context size. Returns its id."""
        from . import ollama
        log(f"pulling {ref} with Magnitude")
        got = self._command("models", "pull", ref, timeout=300)
        got = got.get("added") or got  # a model from Hugging Face is described one level deeper than a recommended one
        mid = got.get("modelId")
        if not mid:
            raise _fail("err_ollama", f"Magnitude named no model for {ref}")
        if str(got.get("outcome")).startswith("Already") and all(m["modelId"] != mid for m in self._models()):
            shown = (self._command("models", "show", ref, timeout=300).get("inspection") or {}).get("versions") or []
            mid = next((v["onThisComputer"] for v in shown if v.get("modelId") == mid and v.get("onThisComputer")), mid)
        started, moved = False, (None, time.time())
        while True:
            m = next((x for x in self._models() if x["modelId"] == mid), None)
            st = self._state(m or {})
            if stopped():
                with contextlib.suppress(ollama.OllamaError):
                    self._command("models", "cancel", mid)
                raise ollama.Cancelled()
            p = st.get("progress") or {}
            if st.get("_tag") == "Installing":
                started = True
                try:
                    progress(p.get("completedBytes") or 0, p.get("totalBytes") or 0, p.get("stage") or "")
                except ollama.Cancelled:
                    with contextlib.suppress(ollama.OllamaError):
                        self._command("models", "cancel", mid)
                    raise
            elif m and (st.get("residencyState") or st.get("installation")):
                if not m.get("drafterPending"):
                    break
            elif started or "Fail" in str(st.get("_tag")):
                raise _fail("err_ollama", f"The download did not finish ({st.get('_tag') or 'model gone'}).")
            if moved[0] != (now := json.dumps([st, bool(m)], sort_keys=True)):
                moved = (now, time.time())
            elif time.time() - moved[1] > self.STUCK:
                raise _fail("err_ollama", "The download has not moved for a long time.")
            time.sleep(0.5)
        self._command("models", "context", mid, str(ollama.CTX_LARGE))
        return mid


def free_ram_gb() -> float:
    from . import hardware
    return hardware.free_ram_gb()


class Strata:
    """github.com/Niko1221/Strata: one command that downloads, prepares and serves ONE model. It serves only while its
    model is loaded – so is_running() means installed, serving() loaded; the model is started when work comes. Its port is
    PenPal's own: a Strata the teacher runs for other programs (8090) is neither used nor stopped.

    Measured on 2026-12-19/20 (32 GB RAM, RX 6800): without limits it filled the RAM until the system closed other
    programs. With 7 GB of experts in RAM and no conversation cache it took about 13 GB; it starts only when that much
    and a reserve is free. Its default of 300 tokens for a picture reads badly (82 % instead of 90 %)."""
    label = "Strata"
    OURS = True  # what runs on PenPal's own port is PenPal's – also what a crash left behind
    FEED = "https://github.com/Niko1221/Strata/releases/latest/download/"
    FAMILY, PORT = "qwen4-35b-a3b", 8097
    EXPERTS_GB, REST_GB, RESERVE_GB = 7, 7, 4
    PICTURE_TOKENS = 3000
    ACCELERATOR = "dflash2"  # named at the start, it is downloaded once (0.8 GB)

    def __init__(self):
        self._lock = threading.Lock()
        self._child = None  # a download or start that runs right now
        self._model = None  # what is served
        self._drafting = None  # … and with which accelerator
        self._loading = False  # its server is being started: it runs already, but does not answer yet
        self._cancelled = 0  # loads that were stopped: who waited for one of them does not start it again
        self._closed = False  # PenPal closes: nothing is started any more

    @property
    def url(self) -> str:
        return os.environ.get("PENPAL_STRATA_URL", f"http://127.0.0.1:{self.PORT}/v1")

    # ---- the program: PenPal's own copy in a folder of its own, a Strata the teacher uses elsewhere stays untouched

    def home(self) -> Path:
        d = folder_of("strata")
        if d:
            return Path(d) / "strata"
        if sys.platform == "win32":
            return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PenPal-Strata"
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "PenPal-Strata"
        return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "penpal-strata"

    def models_dir(self) -> Path:
        return self.home() / "models"

    def _env(self) -> dict:
        h = self.home()
        return dict(os.environ, DO_NOT_TRACK="1", STRATA_DATA_DIR=str(h), STRATA_HOME=str(h / "home"), STRATA_BIN_DIR=str(h / "bin"),
                    STRATA_INSTALL_DIR=str(h / "install"))

    def find_binary(self) -> str | None:
        h, exe = self.home(), "strata.exe" if sys.platform == "win32" else "strata"
        places = [h / "bin" / exe, h / "bin" / "strata.cmd", h / "terminal" / "current" / "bin" / exe, h / "terminal" / "current" / "bin" / "strata.cmd"]
        return next((str(p) for p in places if p.is_file()), None)

    def is_running(self) -> bool:
        return self.find_binary() is not None

    def version(self) -> str | None:
        exe = self.find_binary()
        if not exe:
            return None
        try:
            out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20, env=self._env(), creationflags=NO_WINDOW).stdout
            found = re.search(r"\d+(\.\d+)+", out)  # "strata 0.1.85 (/path/to/python)"
            return found.group(0) if found else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    def start(self, log=lambda *_: None, wait: float = 60) -> None:
        if not self.find_binary():
            raise _fail("err_not_installed", self.label)

    def stop(self, log=lambda *_: None, wait: float = 60) -> bool:
        if not self.find_binary() or not (self._loading or self._serving()):
            return True
        log("stopping Strata")
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run([self.find_binary(), "launch", "--stop", "--port", str(self.PORT)], env=self._env(), stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=wait, creationflags=NO_WINDOW)
        return not self._serving()

    def install(self, os_name: str, step, progress, log, target_dir: str | None = None) -> None:
        """The official script, into PenPal's folder for Strata. It checks the release's signature."""
        from . import ollama
        url = self.FEED + ("install.ps1" if os_name == "windows" else "install.sh")
        file = Path(tempfile.mkdtemp(prefix="penpal-")) / Path(url).name
        log(f"downloading {url}")
        step("inst_download")
        ollama._download(url, file, progress)
        step("inst_run")
        self.home().mkdir(parents=True, exist_ok=True)
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(file)] if os_name == "windows" else ["sh", str(file)]
        r = subprocess.run(cmd, env=self._env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                           creationflags=NO_WINDOW)
        if r.returncode or not self.find_binary():
            raise _fail("err_install", (r.stderr or r.stdout).strip()[-500:])

    # ---- its one model

    @staticmethod
    def _size(model: str) -> str:
        return model.split(":", 1)[-1]

    def _config(self, model: str) -> Path:
        return self.home() / "install" / f"strata-{self.FAMILY}-{self._size(model).lower()}.json"

    def installed_models(self) -> list[str]:
        known = (config.load().get("engine_models") or {}).get("strata") or {}
        return [m for m in known.values() if self._config(m).is_file()]

    def _serving(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/models", timeout=2) as r:
                r.read()
            return True
        except (OSError, ValueError):
            return False

    def loaded(self) -> list[dict]:
        m = self._model or config.load().get("model")
        return [{"name": m, "model": m}] if m and str(m).startswith("strata:") and self._serving() else []

    def serving(self) -> bool:
        return self._serving()

    def end(self) -> None:
        """PenPal closes: a download that still runs ends with it (the next one goes on from there), and so does a server
        that is still loading – it is a program of its own and would go on."""
        self._closed = True
        self._end_child(self._child)
        if self._loading:
            self.stop()
            t0 = time.time()
            while self._loading and time.time() - t0 < 5:  # until the thread that started it has cleared up
                time.sleep(0.05)

    def loading(self) -> bool:
        return self._loading

    @staticmethod
    def _end_child(p) -> None:
        if p and p.poll() is None:
            p.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(5)

    def unload(self, model: str) -> None:
        self.stop()

    def changed(self) -> None:
        pass

    def _limited(self, cmd: list[str]) -> list[str]:
        """Linux with systemd: a hard limit on top – if it is ever reached, only Strata is ended, no other program."""
        if sys.platform.startswith("linux") and shutil.which("systemd-run") and (Path(os.environ.get("XDG_RUNTIME_DIR", "/nonexistent")) / "systemd").is_dir():
            return ["systemd-run", "--user", "--scope", "--quiet", "-p", f"MemoryMax={self.EXPERTS_GB + self.REST_GB + 2}G", "-p", "MemorySwapMax=0", "--", *cmd]
        return cmd

    def _wanted(self) -> str:
        return self.ACCELERATOR if config.load().get("strata_accelerator") else "off"

    def settings_changed(self) -> None:
        """The accelerator was switched: what is served without (or with) it ends, the next work starts it as chosen."""
        with self._lock:
            if self._drafting != self._wanted():
                self.stop()

    def _launch(self, model: str, stopped) -> None:
        free = free_ram_gb()
        need = self.EXPERTS_GB + self.REST_GB + self.RESERVE_GB
        if free < need:
            raise _fail("err_ram", f"{free:.0f} GB free, {need} GB needed")
        drafting = self._wanted()
        self._loading = True
        try:
            self._start_server(model, drafting, stopped)
        except BaseException as e:  # stopped, failed or too slow: nothing of it stays in the memory
            from . import ollama
            self._cancelled += isinstance(e, ollama.Cancelled)
            self.stop()
            raise
        finally:
            self._loading = False
        self._model, self._drafting = model, drafting
        if drafting != "off" and not any((self.models_dir() / drafting).glob("*.pack")):  # it starts without and says so only in its own output
            log.warning("Strata runs without the accelerator: it could not be downloaded")
            tell("nt_accelerator_missing")

    def _start_server(self, model: str, drafting: str, stopped) -> None:
        self._run(self._limited([self.find_binary() or "strata", "launch", "--family", self.FAMILY, "--model", self._size(model), "--data-dir", str(self.models_dir()),
                                 "--context", "32k", "--vision", "on", "--parallel", "1", "--tune", "skip", "--access", "local", "--port", str(self.PORT),
                                 "--drafting", drafting, *(["--mtp", "off"] if drafting == "off" else []), "--set", f"resident-budget-gib={self.EXPERTS_GB}", "--set", "conversation-cache-mib=0",
                                 "--yes", "--no-tui"]), stopped, lambda: None, 900 if drafting == "off" else 3600)
        if not self._serving():
            raise _fail("err_start", "Strata does not answer")

    def _run(self, cmd: list[str], stopped, tick, wait: float, **env) -> None:
        """One of its long commands; a stop, an error or too long a wait leaves nothing of it running."""
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out:
            try:
                p = self._child = subprocess.Popen(cmd, env={**self._env(), **env}, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
            except OSError as e:
                raise _fail("err_start", str(e)) from e
            t0 = time.time()
            try:
                while p.poll() is None:
                    if stopped():
                        from . import ollama
                        raise ollama.Cancelled()
                    tick()
                    if time.time() - t0 > wait:
                        raise _fail("err_start", f"Strata was not ready within {wait:.0f} s")
                    time.sleep(0.25)
                if stopped():  # its command ended because of that
                    from . import ollama
                    raise ollama.Cancelled()
                out.seek(0)
                if p.returncode:
                    said = out.read().strip()
                    why = [x.strip()[3:].strip() for x in said.splitlines() if x.strip().startswith("[X]")]  # how it marks what stopped it
                    err = _fail("err_start", " ".join(why) or said[-500:])
                    err.why = " ".join(why)
                    raise err
            except BaseException:
                self._end_child(p)
                raise
            finally:
                self._child = None

    def ready(self, model: str, stopped=lambda: False) -> None:
        """Before every request: the model is served (started now if it is not)."""
        if self._serving():
            return
        if not self.find_binary():
            raise _fail("err_not_installed", self.label)
        from . import ollama
        end, before = lambda: stopped() or self._closed, self._cancelled
        while not self._lock.acquire(timeout=0.1):  # another thread loads it
            if end():
                raise ollama.Cancelled()
        try:
            if end() or self._cancelled != before:
                raise ollama.Cancelled()
            if not self._serving():
                self._launch(model, end)
        finally:
            self._lock.release()

    def pull(self, ref: str, progress, log, stopped=lambda: False) -> str:
        """Download and prepare, without starting it – how far it is shows in the size of its folder. Its settings file is
        written last: where it is, the model is complete."""
        from . import storage
        if self._config(ref).is_file():
            self._see_pictures_well(ref)
            return f"strata:{ref}"
        log(f"pulling {ref} with Strata")
        model, folder, last = f"strata:{ref}", self.models_dir(), [0.0]
        folder.mkdir(parents=True, exist_ok=True)
        total = self._to_download(ref)
        before = storage.size_gb(folder) * 1e9

        def tick():
            if total and time.time() - last[0] > 2:
                last[0] = time.time()
                progress(min(total, int(storage.size_gb(folder) * 1e9 - before)), total, "downloading")
        self._run([self.find_binary() or "strata", "update", "--yes", "--no-control"], stopped, lambda: None, 3600)  # its engine for this graphics card
        # the way its own start installs a model, only without the start
        self._run([*self._installer(), "--yes", "--no-start", "--family", self.FAMILY, "--model", ref, "--data-dir", str(folder),
                   "--context", "32768", "--vision", "cpu", "--vision-tokens", str(self.PICTURE_TOKENS), "--mtp", "off"], stopped, tick, 24 * 3600,
                  STRATA_CONTROL_INSTALL="1", PYTHONNOUSERSITE="1")
        if not self._config(ref).is_file():
            raise _fail("err_install", "Strata wrote no settings for the model")
        self._see_pictures_well(ref)
        return model

    def _installer(self) -> list[str]:
        here = self.home() / "terminal" / "current"
        python = next((p for p in [here / "python" / "python.exe", *sorted((here / "python" / "bin").glob("python3*"))] if p.is_file()), None)
        if not python or not (here / "setup.py").is_file():
            raise _fail("err_not_installed", self.label)
        return [str(python), str(here / "setup.py")]

    def _see_pictures_well(self, ref: str) -> None:
        f = self._config(ref)
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if c["vision"]["max_tokens"] != self.PICTURE_TOKENS:
                c["vision"]["max_tokens"] = self.PICTURE_TOKENS
                f.write_text(json.dumps(c, indent=1), encoding="utf-8")
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("Strata's picture setting could not be set: %s", e)

    def _to_download(self, ref: str) -> int:
        try:
            r = subprocess.run([self.find_binary() or "strata", "launch", "--plan", "--output", "json", "--family", self.FAMILY, "--model", ref, "--data-dir",
                                str(self.models_dir()), "--vision", "on", "--drafting", "off", "--mtp", "off"], capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=60, env=self._env(), creationflags=NO_WINDOW)
            return int(float(json.loads(r.stdout)["plan"]["download"]["gb"]) * 1e9)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            return 0


ENGINES = {"magnitude": Magnitude(), "strata": Strata()}
NAMES = ["ollama", *ENGINES]
