"""Everything that talks to the engine that runs the AI model locally: Ollama – or the one the teacher chose instead
(engines.py), to which the functions here hand over.

Network use, so it can be explained honestly to users:
  * install(): downloads the official Ollama installer from ollama.com (once)
  * pull():    downloads the model through Ollama from ollama.com / huggingface.co (once)
  * everything else talks only to 127.0.0.1 (this computer)
"""

import contextlib
import http.client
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
import urllib.parse
import urllib.request
from pathlib import Path

from . import OLLAMA_URL, engines, openai_api

log = logging.getLogger("penpal.ollama")

DOWNLOADS = {
    "windows": "https://ollama.com/download/OllamaSetup.exe",
    "mac": "https://ollama.com/download/Ollama.dmg",
    "linux": "https://ollama.com/install.sh",
}

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class OllamaError(Exception):
    """Carries a translation key for the UI plus technical details for the log."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(f"{key}: {detail}")
        self.key = key
        self.detail = detail
        self.why = ""  # the engine's own words where they say more than the key


class Cancelled(OllamaError):
    """Stopped while the model was answering: the half answer is thrown away, never saved as a result."""

    def __init__(self):
        super().__init__("act_cancelled")


# ------------------------------------------------------------------ HTTP helpers

# models PenPal itself loaded in this session – unloaded again when PenPal closes
_USED: set[str] = set()
_LAST = {"use": time.time()}  # when the AI last did real work – idle time decides when it leaves the graphics memory
KEEP_ALIVE = "10m"  # renewed by a heartbeat while PenPal is open; after a crash memory is freed within 10 min
# ONE context size for every call: Ollama reloads the model whenever it changes (measured ~5 s each time on an
# RX 6800 – many minutes per class set). 16k fits the largest PenPal prompt (3 page photos + checklist); 32k leaves
# room for thinking before an assessment (#166) – used when the model still sits fully on the graphics chip with it.
CTX_SMALL, CTX_LARGE = 16384, 32768
NUM_CTX = CTX_LARGE
# Room for an answer (tokens) and the extra room for thinking first (#162). Measured on one expectation with Qwen 3.8:
# medium ≈ 1000, xhigh ≈ 3900 tokens of thought; a whole task with several expectations needs more. The thinking room
# is capped by what NUM_CTX leaves at call time, so it shrinks with the smaller working area.
ANSWER_ROOM = 4000
THINK_ROOM = {"medium": 6000, "high": 14000}


def _norm(name: str) -> str:
    return name if ":" in name else name + ":latest"  # Ollama reports "gemma4" as "gemma4:latest"


# Which model PenPal works with right now. A change (reading model → assessing model or back) is reported to the
# hook BEFORE the request goes out, so the teacher sees what is loaded, by whom and why – and the hook can free the
# graphics memory first when both do not fit at the same time.
_switch = {"hook": None, "model": None}


def set_switch_hook(fn) -> None:
    _switch["hook"] = fn


def before_use(model: str) -> None:
    m = _norm(model)
    if _switch["model"] == m:
        return
    prev, _switch["model"] = _switch["model"], m
    if _switch["hook"]:
        try:
            _switch["hook"](prev, m)
        except Exception as e:  # never let the announcement stop the work
            log.warning("switch hook failed: %s", e)


def unload(model: str) -> None:
    try:
        if e := engines.current():
            e.unload(model)
        else:
            _json("/api/generate", {"model": model, "prompt": "", "keep_alive": 0}, timeout=30)
    except Exception:
        pass
    if _switch["model"] == _norm(model):
        _switch["model"] = None


def _working(body: dict) -> None:
    """Real work for a model starts: the switch is announced, the idle clock starts anew."""
    before_use(body["model"])
    _LAST["use"] = time.time()
    _USED.add(_norm(body["model"]))


def _prep(path: str, body: dict | None) -> bytes | None:
    if body and body.get("model") and path in ("/api/chat", "/api/generate") and body.get("keep_alive") != 0:
        if path == "/api/chat" or body.get("prompt"):  # real work (not just renewing a model's stay in memory)
            before_use(body["model"])
            _LAST["use"] = time.time()
        _USED.add(_norm(body["model"]))
        body = dict(body, options={**(body.get("options") or {}), "num_ctx": NUM_CTX})  # never trigger a reload
    return json.dumps(body).encode() if body is not None else None


def _req(path: str, body: dict | None = None, timeout: float = 10, method: str | None = None):
    data = _prep(path, body)
    req = urllib.request.Request(OLLAMA_URL + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


# ------------------------------------------------------------------ stopping a call at once
# A stop must work at ANY moment – also while the model is being loaded or reads a photo before writing its
# first word (that can take a minute, and no answer arrives to check a stop flag in between). So the long calls
# keep their connection here, per thread; abort() cuts it: Ollama notices the closed connection and stops working,
# the waiting call ends with Cancelled at once. Until clear_abort(), every further call of that thread ends the
# same way – a job that stops does not start the next model call by mistake.
_open: dict[int, set] = {}
_aborted: set[int] = set()
_open_lock = threading.Lock()


def abort(thread_id: int) -> None:
    with _open_lock:
        _aborted.add(thread_id)
        calls = list(_open.get(thread_id, ()))
    for c in calls:
        c.cut()


def clear_abort(thread_id: int) -> None:
    with _open_lock:
        _aborted.discard(thread_id)


def aborted() -> bool:
    return threading.get_ident() in _aborted


class _Long:
    """A model call that abort() can cut off at any moment (context manager, yields an object with readline()/read()).
    The socket is read in a helper thread; the calling thread only waits on a queue and looks at the stop flag every
    50 ms. Cutting the connection alone is not enough: on Windows a thread blocked in a socket read does not wake up
    when another thread shuts the socket down (Linux does) – the stop would wait for the engine's first word."""

    POLL = 0.05

    def __init__(self, path: str, body: dict, timeout: float, base: str | None = None):
        """base: the address of another engine – the body is already in its own form then."""
        self.path, self.body, self.timeout, self.base = path, body, timeout, base
        self.ended, self.sock = False, None

    def cut(self) -> None:
        """Wakes the helper thread and tells the engine. The socket is kept here: where the engine closes the connection
        after its answer, http.client gives it up as soon as the answer begins – closing alone then waits for the end."""
        import socket
        if self.sock is not None:
            with contextlib.suppress(OSError):
                self.sock.shutdown(socket.SHUT_RDWR)

    def __enter__(self):
        import queue
        self.me = threading.get_ident()
        if self.me in _aborted:
            raise Cancelled()
        u = urllib.parse.urlsplit(self.base or OLLAMA_URL)
        cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        self.conn = cls(u.hostname, u.port or (443 if u.scheme == "https" else 80), timeout=self.timeout)
        data = json.dumps(self.body).encode() if self.base else _prep(self.path, self.body)
        with _open_lock:
            _open.setdefault(self.me, set()).add(self)
        self.q = queue.Queue()
        target = (u.path.rstrip("/") or "") + self.path
        threading.Thread(target=self._work, args=(target, data), daemon=True, name="penpal-ai-io").start()
        try:
            item = self._next()
        except Cancelled:
            self.__exit__(None, None, None)
            raise
        if item[0] == "exc":
            self.__exit__(None, None, None)
            if self.me in _aborted:
                raise Cancelled() from item[1]
            raise urllib.error.URLError(item[1]) from item[1]
        if item[0] == "status":
            _, status, reason, headers, msg = item
            self.__exit__(None, None, None)
            try:
                err = json.loads(msg).get("error")
            except ValueError:
                err = None
            if err:
                raise _told(err)
            raise urllib.error.HTTPError((self.base or OLLAMA_URL) + self.path, status, reason, headers, None)
        return self

    def _work(self, target, data):
        q = self.q
        try:
            self.conn.request("POST", target, body=data, headers={"Content-Type": "application/json"})
            self.sock = self.conn.sock
            r = self.conn.getresponse()
            if r.status >= 400:
                q.put(("status", r.status, r.reason, r.headers, r.read()[:500]))
                return
            q.put(("ok",))
            while True:
                line = r.readline()
                q.put(("line", line))
                if not line:
                    return
        except Exception as e:  # noqa: BLE001 – handed to the waiting thread
            q.put(("exc", e))

    def _next(self):
        import queue
        while True:
            try:
                return self.q.get(timeout=self.POLL)
            except queue.Empty:
                if self.me in _aborted:
                    raise Cancelled() from None

    def readline(self) -> bytes:
        if self.ended:
            return b""
        item = self._next()
        if item[0] == "exc":
            self.ended = True
            if self.me in _aborted:
                raise Cancelled() from item[1]
            raise item[1]
        if not item[1]:
            self.ended = True
        return item[1]

    def read(self) -> bytes:
        out = []
        while line := self.readline():
            out.append(line)
        return b"".join(out)

    def __exit__(self, *exc):
        with _open_lock:
            _open.get(self.me, set()).discard(self)
        self.cut()
        try:
            self.conn.close()
        except OSError:
            pass
        return False


def _json(path: str, body: dict | None = None, timeout: float = 10, method: str | None = None) -> dict:
    with _req(path, body, timeout, method) as r:
        return json.loads(r.read() or b"{}")


# ------------------------------------------------------------------ "What is the AI doing?" (live view)
# Every model call goes through _stream: the app can watch what PenPal hands over and what the model writes,
# and PenPal adds what it notices on the way (a quote that is not in the text, a loop, a refused correction …).
_trace = None
_live = False  # the panel is open: also send the answer piece by piece (otherwise only once, at the end)


def set_trace(fn) -> None:
    global _trace
    _trace = fn


def set_live(on: bool) -> None:
    global _live
    _live = bool(on)


_quiet = threading.local()


@contextlib.contextmanager
def unannounced():
    """In this thread nobody is told about single answers – the caller says what came out (the second opinion)."""
    _quiet.on = True
    try:
        yield
    finally:
        _quiet.on = False


def notice(key: str, **params) -> None:
    if _trace and not getattr(_quiet, "on", False):
        _trace({"ev": "note", "key": key, "p": params})


def _call_info(body: dict) -> dict:
    msgs = body.get("messages") or []
    system = next((m.get("content") or "" for m in msgs if m.get("role") == "system"), "")
    prompt = next((m.get("content") or "" for m in reversed(msgs) if m.get("role") == "user"), "")
    return {"model": body.get("model"), "images": sum(len(m.get("images") or []) for m in msgs), "turns": len(msgs),
            "json": bool(body.get("format")), "tools": len(body.get("tools") or []),
            "thinks": {True: "on", "medium": "medium", "high": "high", "xhigh": "high"}.get(body.get("think")),
            "system": system[:4000], "prompt": prompt[:12000], "cut": len(prompt) > 12000}


def _told(error) -> OllamaError:
    """What the engine itself reports – a graphics card that another program holds has words of its own (#212)."""
    said = openai_api.message_of(error)
    if re.search(r"not enough (gpu|graphics|video) memory", said, re.I):
        return OllamaError("err_vram", said)
    err = OllamaError("err_ollama", said)
    err.why = said
    return err


def _from_engine(e, body: dict, timeout: float):
    """Another engine's answer as Ollama's events. One that the engine itself refused because the model missed the form
    (Strata checks at the end) is asked for once more – nothing of it was handed on."""
    for attempt in (1, 2):
        handed = False
        try:
            _working(body)
            e.ready(body["model"], aborted)
            with _Long("/chat/completions", openai_api.request(body), timeout, e.url) as r:
                answer = openai_api.Answer(time.time)
                while line := _line(r):
                    for obj in answer.feed(line.strip().decode(errors="replace")):
                        if "error" in obj:
                            raise _told(obj["error"])
                        handed = True
                        yield obj
                if not answer.ended:
                    raise OllamaError("err_ollama", f"{e.label} stopped in the middle of the answer.")
            return
        except OllamaError as err:
            if handed or attempt == 2 or not body.get("format") or not openai_api.missed_the_form(err.detail):
                raise
            log.info("%s refused the model's answer (%s) – asked once more", e.label, err.detail[:200])


def _line(r) -> bytes:
    try:
        line = r.readline()
    except (OSError, ValueError):  # connection cut by abort() (or the engine went away)
        if aborted():
            raise Cancelled() from None
        raise
    if not line and aborted():  # cut off before the answer was complete
        raise Cancelled()
    return line


def _from_ollama(path: str, body: dict, timeout: float):
    complete = False  # Ollama's last line says so: "done" for an answer, "success" for a model
    with _Long(path, body, timeout) as r:
        while line := _line(r):
            if line := line.strip():
                try:
                    obj = json.loads(line)
                except ValueError:  # cut off within the line
                    break
                if "error" in obj:
                    raise _told(obj["error"])
                complete = bool(obj.get("done")) or obj.get("status") == "success"
                yield obj
    if not complete:
        raise OllamaError("err_ollama", "Ollama stopped before it was finished.")


def _stream(path: str, body: dict, timeout: float = 900):
    """Yields one JSON object per line from Ollama's streaming answers (another engine's are translated into them)."""
    e = engines.current() if path == "/api/chat" else None
    cid = f"{time.time():.4f}" if _trace and path == "/api/chat" else None
    if cid:
        _trace({"ev": "start", "id": cid, **_call_info(body)})
    final, out, think = {}, [], []
    try:
        with contextlib.closing(_from_engine(e, body, timeout) if e else _from_ollama(path, body, timeout)) as events:
            for obj in events:
                if cid:
                    msg = obj.get("message") or {}
                    if msg.get("content") or msg.get("thinking"):
                        out.append(msg.get("content") or "")
                        think.append(msg.get("thinking") or "")
                        if _live:
                            _trace({"ev": "text", "id": cid, "text": out[-1], "think": think[-1]})
                    if obj.get("done"):
                        final = obj
                yield obj
    finally:  # also when the caller stops early (cancel, loop detected)
        if cid:
            secs = final.get("eval_duration", 0) / 1e9
            _trace({"ev": "end", "id": cid, "done": bool(final), "tokens": final.get("eval_count"),
                    "out": "".join(out)[:20000], "think": "".join(think)[-6000:],
                    "in_tokens": final.get("prompt_eval_count"), "secs": round(final.get("total_duration", 0) / 1e9, 1),
                    "tps": round(final.get("eval_count", 0) / secs, 1) if secs else None})


# ------------------------------------------------------------------ status

def version() -> str | None:
    if e := engines.current():
        return e.version()
    try:
        return _json("/api/version", timeout=2).get("version")
    except Exception:
        return None


def is_running() -> bool:
    if e := engines.current():
        return e.is_running()
    return version() is not None


def find_binary() -> str | None:
    """Path to the installed engine (even if it isn't running), or None."""
    if e := engines.current():
        return e.find_binary()
    from . import config
    own = config.load().get("ollama_dir")  # installed by PenPal into a folder the teacher chose
    if own:
        for cand in (Path(own) / "ollama.exe", Path(own) / "Ollama.app", Path(own) / "ollama", Path(own) / "bin" / "ollama"):
            if cand.exists():
                return str(cand)
    exe = shutil.which("ollama")
    if exe:
        return exe
    if sys.platform == "win32":
        p = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        return str(p) if p.exists() else None
    if sys.platform == "darwin":
        for base in (Path("/Applications"), Path.home() / "Applications"):
            p = base / "Ollama.app"
            if p.exists():
                return str(p)
    return None


def installed_models() -> list[str]:
    try:
        if e := engines.current():
            return e.installed_models()
        return [m["name"] for m in _json("/api/tags").get("models", [])]
    except Exception:
        return []


def has_model(name: str) -> bool:
    names = installed_models()
    return name in names or f"{name}:latest" in names


def loaded(timeout: float = 10) -> list[dict]:
    """What's in memory right now, and how much of it sits on the graphics chip (only Ollama says that)."""
    try:
        if e := engines.current():
            return e.loaded()
        return _json("/api/ps", timeout=timeout).get("models", [])
    except Exception:
        return []


# ------------------------------------------------------------------ start

_STARTED = {"by_us": False}


def _models_env() -> dict:
    """OLLAMA_MODELS for the engine when the teacher chose a folder for the models."""
    from . import config
    d = config.load().get("models_dir")
    return {"OLLAMA_MODELS": d} if d else {}


def remember_models_dir() -> None:
    """Make the chosen models folder stick – also for an Ollama that starts by itself at login."""
    env = _models_env()
    if sys.platform == "win32":
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE)
            if env:
                winreg.SetValueEx(k, "OLLAMA_MODELS", 0, winreg.REG_SZ, env["OLLAMA_MODELS"])
            else:
                try:
                    winreg.DeleteValue(k, "OLLAMA_MODELS")
                except OSError:
                    pass
        except OSError:
            pass
    elif sys.platform == "darwin":
        if env:
            subprocess.run(["launchctl", "setenv", "OLLAMA_MODELS", env["OLLAMA_MODELS"]])
        else:
            subprocess.run(["launchctl", "unsetenv", "OLLAMA_MODELS"])


def stop(log=lambda *_: None, wait: float = 20) -> bool:
    """Stop the engine (to move the models or switch their folder). False if it is a system service PenPal may
    not stop."""
    if not is_running():
        return True
    if e := engines.current():
        return e.stop(log, wait)
    from . import storage
    if storage.system_service():
        return False
    log("stopping Ollama")
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/IM", "ollama app.exe", "/IM", "ollama.exe"], creationflags=NO_WINDOW,
                       capture_output=True)
    elif sys.platform == "darwin":
        subprocess.run(["osascript", "-e", 'quit app "Ollama"'], capture_output=True)
        subprocess.run(["pkill", "-x", "ollama"], capture_output=True)
    else:
        subprocess.run(["pkill", "-x", "ollama"], capture_output=True)
    t0 = time.time()
    while time.time() - t0 < wait:
        if not is_running():
            _STARTED["by_us"] = False
            return True
        time.sleep(0.5)
    return False


def ensure_models_dir(log=lambda *_: None) -> None:
    """If the teacher chose a models folder but the engine was started by someone else (at login, before PenPal),
    it may still use its old folder – restart it once with the chosen one."""
    if engines.current() or not _models_env() or _STARTED["by_us"] or not is_running():
        return
    remember_models_dir()
    if stop(log):
        start(log)


def start(log=lambda *_: None, wait: float = 60) -> None:
    """Make sure the engine is running. Starts it if necessary."""
    if e := engines.current():
        return e.start(log, wait)
    if is_running():
        return
    exe = find_binary()
    if not exe:
        raise OllamaError("err_not_installed")
    env = dict(os.environ, OLLAMA_NO_CLOUD="1", **_models_env())
    log(f"starting Ollama from {exe}" + (f" (models in {env['OLLAMA_MODELS']})" if _models_env() else ""))
    remember_models_dir()
    _STARTED["by_us"] = True
    try:
        if sys.platform == "win32":
            app = Path(exe).with_name("ollama app.exe")
            target = [str(app)] if app.exists() else [exe, "serve"]
            subprocess.Popen(target, env=env, creationflags=NO_WINDOW | 0x00000008)  # DETACHED_PROCESS
        elif sys.platform == "darwin" and exe.endswith(".app"):
            subprocess.Popen(["open", "-g", "-a", exe])  # launchctl setenv above hands OLLAMA_MODELS to the app
        else:
            subprocess.Popen([exe, "serve"], env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        raise OllamaError("err_start", str(e))
    t0 = time.time()
    while time.time() - t0 < wait:
        if is_running():
            return
        if aborted():
            raise Cancelled()
        time.sleep(1)
    raise OllamaError("err_start", "Ollama did not answer within %d s" % wait)


# ------------------------------------------------------------------ install

def _download(url: str, dest: Path, progress) -> None:
    """The whole file or an error: what is loaded here is run afterwards."""
    req = urllib.request.Request(url, headers={"User-Agent": "PenPal-installer"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done, t0 = 0, time.time()
            while True:
                try:
                    chunk = r.read(1 << 20)
                except (OSError, http.client.HTTPException) as e:
                    raise OllamaError("err_offline", f"broke off after {done} bytes: {e}") from e
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                progress(done, total, done / max(time.time() - t0, 0.1))
        if done < total:  # a connection that ends early is no error for urllib
            raise OllamaError("err_offline", f"broke off after {done} of {total} bytes")
    except urllib.error.URLError as e:
        raise OllamaError("err_offline", str(e))


def _set_no_cloud_windows() -> None:
    """Persistently switch off Ollama's cloud features for this user."""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(k, "OLLAMA_NO_CLOUD", 0, winreg.REG_SZ, "1")
    except OSError:
        pass


def install(os_name: str, step, progress, log, target_dir: str | None = None) -> None:
    """Download and install Ollama – into target_dir if the teacher chose one (Windows, macOS).
    `step(key)` names the phase for the UI. Linux: the distribution's package manager (see linux_plan)."""
    if e := engines.current():
        return e.install(os_name, step, progress, log, target_dir)
    tmp = Path(tempfile.mkdtemp(prefix="penpal-"))
    url = DOWNLOADS[os_name]
    log(f"downloading {url}")
    step("inst_download")
    target = tmp / Path(url).name
    try:
        _download(url, target, progress)
    except OllamaError:
        # Linux with a package manager: the official script is only the fallback – its mirror may still answer
        if os_name != "linux" or choose_linux_plan()["manager"] == "script":
            raise
        target = None

    step("inst_run")
    if os_name == "windows":
        _set_no_cloud_windows()
        # Ollama's installer is per-user (no admin needed); run it without any questions
        args = [str(target), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
        if target_dir:
            args.append(f"/DIR={target_dir}")  # Ollama's setup is an Inno Setup installer: /DIR sets the folder
        r = subprocess.run(args, creationflags=NO_WINDOW)
        if r.returncode != 0:
            raise OllamaError("err_install", f"installer exit code {r.returncode}")
    elif os_name == "mac":
        mnt = tmp / "mnt"
        subprocess.run(["hdiutil", "attach", "-nobrowse", "-quiet", "-mountpoint", str(mnt), str(target)], check=True)
        try:
            dest = Path(target_dir) if target_dir else Path("/Applications")
            if not os.access(dest, os.W_OK) and not target_dir:
                dest = Path.home() / "Applications"
            dest.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ditto", str(mnt / "Ollama.app"), str(dest / "Ollama.app")], check=True)
        finally:
            subprocess.run(["hdiutil", "detach", "-quiet", str(mnt)])
        subprocess.run(["launchctl", "setenv", "OLLAMA_NO_CLOUD", "1"])
    else:
        _install_linux(target, log)
    step("inst_start")
    start(log, wait=120)


OFFICIAL_LINUX = "curl -fsSL https://ollama.com/install.sh | sh"


def linux_plan(vendor: str | None = None, which=shutil.which) -> dict:
    """How Ollama gets onto this Linux. Where the distribution itself packages Ollama, from there – then the
    system's normal updates keep it current: pacman (Arch, CachyOS, Manjaro, EndeavourOS – the graphics card's
    variant), dnf (Fedora), zypper (openSUSE). Everywhere else (Debian, Ubuntu, Mint, …) the official script from
    ollama.com; it does not update by itself, PenPal offers its updates (update_available).
    `fallback`: the package may be missing (older Fedora, openSUSE Leap) – then the official script instead. Not on
    Arch: there the package always exists, a failure (stale package list, lock) needs the teacher's terminal.
    Returns {"manager", "install" (shell, run as root; None = official script), "fallback", "command" (by hand)}."""
    if which("pacman"):
        pkg = {"nvidia": "ollama-cuda", "amd": "ollama-rocm"}.get(vendor or "", "ollama")
        return {"manager": "pacman", "install": f"pacman -S --needed --noconfirm {pkg}",
                "fallback": False, "command": f"sudo pacman -Syu --needed {pkg} && sudo systemctl enable --now ollama"}
    if which("dnf"):
        return {"manager": "dnf", "install": "dnf install -y ollama", "fallback": True,
                "command": "sudo dnf install ollama && sudo systemctl enable --now ollama"}
    if which("zypper"):
        return {"manager": "zypper", "install": "zypper --non-interactive install ollama", "fallback": True,
                "command": "sudo zypper install ollama && sudo systemctl enable --now ollama"}
    return {"manager": "script", "install": None, "fallback": False, "command": OFFICIAL_LINUX}


# Oldest Ollama PenPal's model catalogue is known to run with (tested: 0.40.15, CachyOS, 2026-11-18). A distribution
# package older than this is not used (Fedora 43 ships 0.9.4) – the official script installs a current one instead.
MIN_VERSION = "0.40.0"


def repo_version(manager: str, pkg: str = "ollama") -> str | None:
    """Version the distribution's package sources offer (asked without administrator rights), None if unknown."""
    cmd = {"pacman": ["pacman", "-Si", pkg], "dnf": ["dnf", "-q", "info", pkg],
           "zypper": ["zypper", "--non-interactive", "--no-refresh", "info", pkg]}.get(manager)
    if not cmd:
        return None
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                             env=dict(os.environ, LANG="C", LC_ALL="C")).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        key, _, val = line.partition(":")
        if key.strip() == "Version" and val.strip():
            return val.strip().split(":")[-1]  # without an epoch ("1:0.40.15-1" → "0.40.15-1")
    return None


def choose_linux_plan(vendor: str | None = None, which=shutil.which, offered=repo_version) -> dict:
    """linux_plan, but a distribution package only if it is new enough for PenPal – else the official script."""
    plan = linux_plan(vendor, which)
    if plan["install"]:
        pkg = plan["install"].split()[-1]
        v = offered(plan["manager"], pkg)
        if not v or _vt(v) < _vt(MIN_VERSION):
            return dict(linux_plan(None, lambda _n: False), too_old=v)
    return plan


def linux_root_script(plan: dict, official: Path | None) -> str:
    """The one script run with administrator rights (one password prompt). Exit 3: nothing could be installed."""
    lines = ["set -u"]
    if plan["install"]:
        # the package's service (where it brings one) starts now and with every boot
        lines.append(f"if {plan['install']}; then systemctl enable --now ollama.service 2>/dev/null; exit 0; fi")
        if plan["fallback"] and official:
            lines.append(f"echo 'PenPal: no {plan['manager']} package for Ollama here – official script from ollama.com'")
    if official and (not plan["install"] or plan["fallback"]):
        lines.append(f"exec sh '{official}'")
    else:
        lines.append("exit 3")
    return "\n".join(lines) + "\n"


def _gpu_vendor() -> str | None:
    try:
        from . import hardware
        return (hardware.detect().get("best_gpu") or {}).get("vendor")
    except Exception:
        return None


def _install_linux(official: Path | None, log, plan: dict | None = None) -> None:
    """Administrator rights through the desktop's own password prompt (pkexec); one prompt for everything."""
    plan = plan or choose_linux_plan(_gpu_vendor())
    if "too_old" in plan:
        log(f"the distribution's Ollama package is missing or too old ({plan['too_old']} < {MIN_VERSION}) – official script")
    log(f"installing Ollama via {plan['manager']}" + (" (fallback: official script)" if plan["fallback"] else ""))
    if not shutil.which("pkexec") or (not plan["install"] and not official):
        raise OllamaError("err_linux_manual", plan["command"])
    run = Path(tempfile.mkdtemp(prefix="penpal-")) / "install-ollama.sh"
    run.write_text(linux_root_script(plan, official))
    r = subprocess.run(["pkexec", "sh", str(run)])
    if r.returncode in (3, 126, 127):  # nothing installed / password prompt cancelled: the teacher does it by hand
        raise OllamaError("err_linux_manual", plan["command"])
    if r.returncode != 0:
        raise OllamaError("err_install", f"{plan['manager']} exit code {r.returncode} – by hand: {plan['command']}")


# ------------------------------------------------------------------ updates (Linux, official script only)

def from_official_script() -> bool:
    """Linux: Ollama installed by the official script (/usr/local) – nothing else updates it. A package of the
    distribution (/usr/bin), an Ollama the teacher set up elsewhere or one PenPal does not know stay untouched."""
    exe = find_binary() if sys.platform.startswith("linux") and not engines.current() else None
    return bool(exe) and os.path.realpath(exe).startswith("/usr/local/")


def _vt(v: str) -> tuple:
    import re
    return tuple(int(x) for x in re.findall(r"\d+", v.split("-")[0])[:3])


def latest_release(timeout: float = 5) -> str | None:
    """Newest released Ollama version (GitHub; no pre-releases). Only the version number is asked for – nothing
    about the computer or the teacher is sent."""
    req = urllib.request.Request("https://api.github.com/repos/ollama/ollama/releases/latest",
                                 headers={"User-Agent": "PenPal", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return (json.loads(r.read()).get("tag_name") or "").lstrip("v") or None
    except (OSError, ValueError):
        return None


def update_available() -> dict | None:
    """{"current", "latest", "command"} when a script-installed Ollama is behind the newest release, else None."""
    if not from_official_script():
        return None
    cur, new = version(), latest_release()
    if not cur or not new or _vt(new) <= _vt(cur):
        return None
    return {"current": cur, "latest": new, "command": OFFICIAL_LINUX}


def update_linux(log) -> None:
    """Run the official script again – it replaces Ollama in place and restarts its service. Models stay."""
    tmp = Path(tempfile.mkdtemp(prefix="penpal-")) / "install.sh"
    _download(DOWNLOADS["linux"], tmp, lambda *_: None)
    _install_linux(tmp, log, {"manager": "script", "install": None, "fallback": False, "command": OFFICIAL_LINUX})
    start(log, wait=120)


# ------------------------------------------------------------------ models

def pull(name: str, progress, log, create: dict | None = None, alias: str | None = None) -> str:
    """Download a model. progress(done_bytes, total_bytes, status). Returns the name to use."""
    if e := engines.current():
        return e.pull(name, progress, log, aborted)
    log(f"pulling {name}")
    layers: dict[str, tuple[int, int]] = {}
    for ev in _stream("/api/pull", {"model": name, "stream": True}, timeout=3600):
        digest = ev.get("digest")
        if digest and ev.get("total"):
            layers[digest] = (ev.get("completed", 0), ev["total"])
        done = sum(c for c, _ in layers.values())
        total = sum(t for _, t in layers.values())
        progress(done, total, ev.get("status", ""))
    if create and alias:
        # Some models (Hugging Face imports) need the right chat format attached.
        log(f"creating {alias} from {name} with {create}")
        progress(1, 1, "creating")
        for _ in _stream("/api/create", {"model": alias, "from": name, **create, "stream": True}, timeout=600):
            pass
        return alias
    return name


def warm_up(model: str) -> float:
    """Load the model into memory (the first time takes a while). Returns seconds."""
    if e := engines.current():  # the shortest possible answer: it comes when the model is ready
        t0 = time.time()
        for _ in _stream("/api/chat", {"model": model, "messages": [{"role": "user", "content": "."}],
                                       "options": {"num_predict": 1}}, timeout=900):
            pass
        e.changed()
        return time.time() - t0
    before_use(model)
    t0 = time.time()
    with _Long("/api/generate", {"model": model, "prompt": "", "keep_alive": KEEP_ALIVE}, timeout=600) as r:
        try:
            r.read()
        except (OSError, ValueError):
            if aborted():
                raise Cancelled() from None
            raise
    if aborted():
        raise Cancelled()
    _fit_context(model)
    return time.time() - t0


def _fit_context(model: str) -> None:
    """With the large context the model must still sit fully on the graphics chip, else every answer slows down: then
    once back to the small context for the rest of the session, and the teacher is told. Without a graphics chip the
    small one spares the memory – nothing is lost there, so no notice. The second warm_up returns at once here
    (NUM_CTX is no longer the large one)."""
    global NUM_CTX
    if NUM_CTX != CTX_LARGE:
        return
    m = next((x for x in loaded() if _norm(x.get("name", "")) == _norm(model)), None)
    if not m or m.get("size_vram", 0) >= m.get("size", 0):
        return
    NUM_CTX = CTX_SMALL
    if m.get("size_vram", 0) > 0:
        notice("nt_context_small", model=model)
    unload(model)
    warm_up(model)


def keep_warm(model: str) -> bool:
    """Renew the model's stay in memory (only if it is loaded – never loads it). Cheap: no text is generated."""
    if _norm(model) not in _USED:  # loaded by another program (e.g. Open WebUI) – not PenPal's to keep
        return False
    if engines.current():  # it keeps its model by itself; PenPal lets it go after the idle minutes
        return is_loaded(model)
    try:
        if _norm(model) not in {_norm(m.get("name", "")) for m in _json("/api/ps", timeout=3).get("models", [])}:
            return False
        _json("/api/generate", {"model": model, "prompt": "", "keep_alive": KEEP_ALIVE}, timeout=15)
        return True
    except Exception:
        return False


def idle_minutes() -> float:
    return (time.time() - _LAST["use"]) / 60


def is_loaded(model: str) -> bool:
    try:
        if e := engines.current():
            return _norm(model) in {_norm(m["name"]) for m in e.loaded()}
        return _norm(model) in {_norm(m.get("name", "")) for m in _json("/api/ps", timeout=3).get("models", [])}
    except Exception:
        return False


def unload_used() -> list[str]:
    """Free the graphics memory: unload every model PenPal loaded – but only if it is
    still loaded (models the user runs elsewhere, e.g. in Open WebUI, stay untouched). An engine that is PenPal's alone
    is freed in any case, also when it was left over from a crash."""
    done = []
    e = engines.current()
    try:
        if e:
            e.changed()
        loaded_now = {_norm(m["name"]) for m in e.loaded()} if e else {_norm(m.get("name", "")) for m in _json("/api/ps", timeout=3).get("models", [])}
    except Exception:
        return done
    for m in sorted(loaded_now if e and e.OURS else _USED & loaded_now):
        try:
            e.unload(m) if e else _json("/api/generate", {"model": m, "prompt": "", "keep_alive": 0}, timeout=15)
            done.append(m)
        except Exception:
            pass
    _USED.clear()
    _switch["model"] = None
    return done


def gpu_share(model: str) -> float | None:
    """0..1 how much of the model sits on the graphics chip (None = unknown)."""
    for m in loaded():
        if m.get("name", "").split(":")[0] == model.split(":")[0] or m.get("model") == model:
            size = m.get("size") or 0
            return (m.get("size_vram", 0) / size) if size else None
    return None


def chat(model: str, messages: list[dict], options: dict | None = None, schema: dict | None = None,
         on_token=None, cancel=None, think: str | None = None) -> tuple[str, dict]:
    """One answer from the model. With `schema` the answer is forced into that JSON shape.

    on_token(n) is called while the model writes (so the UI can show it's working);
    cancel() returning True stops it early.
    """
    from . import catalog
    thinks = catalog.think_value(model, think)
    body = {"model": model, "stream": True, "think": thinks, "keep_alive": KEEP_ALIVE,
            "messages": messages, "options": {"temperature": 0.2, **(options or {})}}
    if thinks:  # the thinking counts against the room for the answer: more room, still a limit against endless thought –
        # and never more than the context leaves after the request, or Ollama would drop the start of the task
        room = body["options"].get("num_predict", ANSWER_ROOM) + THINK_ROOM[think]
        body["options"]["num_predict"] = max(1000, min(room, (CTX_LARGE if engines.current() else NUM_CTX) - _tokens_of(messages)))
    if schema:
        body["format"] = schema
    text, final, n = "", {}, 0
    gen = _stream("/api/chat", body, timeout=1800)
    try:
        for ev in gen:
            if ev.get("done"):
                final = ev
                break
            piece = ev.get("message", {}).get("content", "")
            if piece:
                text += piece
            if piece or ev.get("message", {}).get("thinking"):  # thinking is work too: the progress keeps moving
                n += 1
                if on_token and n % 8 == 0:
                    on_token(n)
            if cancel and cancel():
                break
    finally:
        gen.close()
    if not final and cancel and cancel():  # stopped mid-answer: a half answer is never used as a result
        raise Cancelled()
    return text, final


def _parses(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except ValueError:
        return False


def salvage_json(text: str):
    """A cut-off JSON answer (model stopped mid-list): keep every element that is complete and close the
    open brackets. Returns the object or None."""
    stack, in_str, esc, last_cut = [], False, False, None
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "[{":
            stack.append(ch)
        elif ch in "]}":
            if stack:
                stack.pop()
            if stack and stack[-1] == "[":  # an element of a list just ended → safe place to cut
                last_cut = (i, list(stack))
    if last_cut is None:
        return None
    i, st = last_cut
    closing = "".join("]" if c == "[" else "}" for c in reversed(st))
    try:
        return json.loads(text[:i + 1] + closing)
    except ValueError:
        return None


def stream_chat(model: str, messages: list[dict], tools: list | None = None, options: dict | None = None, cancel=None):
    """Streaming chat that may call tools: yields ("text", piece) and finally ("tools", [tool calls])."""
    body = {"model": model, "stream": True, "think": False, "keep_alive": KEEP_ALIVE, "messages": messages,
            "options": {"temperature": 0.3, **(options or {})}}
    if tools:
        body["tools"] = tools
    calls = []
    gen = _stream("/api/chat", body, timeout=900)
    try:
        for ev in gen:
            msg = ev.get("message") or {}
            if msg.get("content"):
                yield "text", msg["content"]
            calls += msg.get("tool_calls") or []
            if ev.get("done") or (cancel and cancel()):
                break
    finally:
        gen.close()
    yield "tools", calls


THINK_STEP_DOWN = {"high": "medium", "medium": None}


def _tokens_of(messages: list[dict]) -> int:
    """A generous estimate of the tokens a request takes (about 3 characters a token, a photo ≈ 1500)."""
    return sum(len(m.get("content") or "") // 3 + 1500 * len(m.get("images") or []) for m in messages)


def _less_thinking(model: str, level: str | None) -> str | None:
    """The next lower level that really thinks less with this model (gpt-oss thinks at medium for high, too)."""
    from . import catalog
    now, lower = catalog.think_value(model, level), THINK_STEP_DOWN.get(level)
    while lower and catalog.think_value(model, lower) == now:
        lower = THINK_STEP_DOWN.get(lower)
    return lower


def chat_json(model: str, messages: list[dict], schema: dict, salvage: bool = False, part: str = "",
              retried: bool = False, again: bool = False, **kw) -> dict:
    """part: the task the request is about – named when the teacher is told something about it. Engines other than Ollama
    are not taken at their word: an answer in the wrong form is asked for once more, then it is an error."""
    from . import catalog
    text, final = chat(model, messages, schema=schema, **kw)
    if kw.get("cancel") and kw["cancel"]():
        raise Cancelled()
    if not retried and catalog.think_value(model, kw.get("think")) and final.get("done_reason") == "length" \
            and not _parses(text):
        # thought until the room for the answer ran out: once more, thinking less – and the teacher knows
        notice("nt_think_short", part=part, level=kw["think"])
        return chat_json(model, messages, schema, salvage, part, retried=True,
                         **dict(kw, think=_less_thinking(model, kw["think"])))
    got, trouble = _object_in(text, salvage)
    if engines.current():
        bad = trouble or openai_api.wrong_form(got, schema)
        if bad and not again:
            log.info("answer in the wrong form (%s) – asked once more", bad)
            return chat_json(model, messages, schema, salvage, part, retried, again=True, **kw)
        if bad and not trouble and not bad.endswith("missing"):  # what is missing is told by those who asked (#27)
            trouble = f"The model's answer does not have the form that was asked for ({bad})."
    if trouble:
        raise OllamaError("err_ollama", trouble)
    if got.get("_salvaged"):
        notice("nt_salvaged")
    return got


def _object_in(text: str, salvage: bool) -> tuple[dict, str]:
    """The JSON object of an answer, or what is wrong with it."""
    try:
        got = json.loads(text)
        if isinstance(got, dict):
            return got, ""
        return {}, "The model's answer does not have the form that was asked for."  # valid JSON, but '3' or a bare list
    except ValueError:
        pass
    if salvage and isinstance(got := salvage_json(text), dict):
        return got | {"_salvaged": True}, ""
    # very rarely the answer is cut off; try to salvage the outermost object
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        try:
            return json.loads(text[start:end + 1]), ""
        except ValueError:
            pass
    return {}, "The model's answer could not be read (invalid JSON)."


def chat_stream(model: str, prompt: str, image_b64: str, options: dict):
    """Yields text pieces; the final item is the full 'done' record from Ollama."""
    body = {
        "model": model,
        "stream": True,
        "think": False,
        "keep_alive": KEEP_ALIVE,
        "messages": [{"role": "user", "content": prompt, "images": [image_b64]}],
        "options": options,
    }
    for ev in _stream("/api/chat", body, timeout=900):
        if ev.get("done"):
            yield ev
            return
        piece = ev.get("message", {}).get("content", "")
        if piece:
            yield piece
