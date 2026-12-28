"""Start PenPal: open the window and connect it to the Python side."""

import logging
import os
import sys
from pathlib import Path

from . import APP_NAME, VERSION, config


def resource(*parts) -> Path:
    """Works both from source and inside the packaged app (PyInstaller)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)


def self_test(out: str | None = None, window: bool = False) -> int:
    """`PenPal --self-test`: is everything inside the (packaged) app? No window, no AI, no data touched.
    Used by the automatic builds on every system; prints one line per check.
    `window=True` (the command line, builds, install.sh) also loads the window toolkit for real – on Linux the
    system's GTK + WebKit. Importing `webview` alone succeeds even when the window would stay blank or not open."""
    import importlib
    import json
    checks = {}
    for f in ("web/index.html", "web/app.js", "web/i18n.js", "web/i18n-app.js", "web/style.css", "web/fonts/Inter.ttf",
              "penpal/data/es_human_sciences_descriptors.json", "penpal/data/es_biology_descriptors.json"):
        checks[f] = resource(*f.split("/")).is_file()
    for mod in ("webview", "docx", "openpyxl", "xlrd", "pypdfium2", "PIL.Image", "pi_heif", "numpy", "cryptography",
                "penpal.app", "penpal.pipeline", "penpal.export"):
        try:
            importlib.import_module(mod)
            checks[mod] = True
        except Exception as e:  # report, do not crash
            checks[mod] = f"{type(e).__name__}: {e}"
    try:  # a real piece of work: Word document in memory
        import io
        import docx
        buf = io.BytesIO()
        docx.Document().save(buf)
        checks["word"] = buf.tell() > 1000
    except Exception as e:
        checks["word"] = repr(e)
    if window and sys.platform.startswith("linux"):
        try:  # the GTK backend pywebview will use: Gtk 3 + WebKit2 4.1 typelibs and libraries, matching GLib
            importlib.import_module("webview.platforms.gtk")
            from gi.repository import GLib
            # the window is shown through GLib.idle_add – it failed with a mismatched (bundled) PyGObject
            src = GLib.idle_add(lambda *_: False)
            GLib.source_remove(src)
            checks["window_gtk_webkit"] = True
        except Exception as e:
            checks["window_gtk_webkit"] = f"{type(e).__name__}: {e}"
    if sys.platform == "darwin":  # Mac: Apple's text recognition must be inside – without it PenPal would quietly do without
        try:
            import io
            from PIL import Image, ImageDraw
            from . import readers
            img = Image.new("RGB", (900, 200), "white")
            ImageDraw.Draw(img).text((30, 70), "Klimadiagramm Palermo", fill="black", font_size=44)
            buf = io.BytesIO()
            img.save(buf, "JPEG")
            checks["apple_text_recognition"] = readers.apple_available() and "Palermo" in readers.apple_read(buf.getvalue())["text"]
        except Exception as e:
            checks["apple_text_recognition"] = repr(e)
    info = {}
    if sys.platform == "win32":  # Windows: the built-in recognition for printed text must be reachable from the package
        try:
            from winrt.windows.media.ocr import OcrEngine
            from . import printocr, typed
            checks["windows_text_recognition"] = printocr.engine() == "windows"
            info["windows_ocr_languages"] = [x.language_tag for x in OcrEngine.available_recognizer_languages]
            if info["windows_ocr_languages"]:  # a build server may have no recognition language – then only noted
                text = printocr._windows(typed.picture("Klimadiagramm Palermo\nDas Klima am Mittelmeer ist warm."), "de")
                checks["windows_text_reads"] = "Palermo" in text or text[:80]
        except Exception as e:
            checks["windows_text_recognition"] = repr(e)
    from . import readers
    turbo = readers.turbo_dir()  # optional parts: only noted – tools/try_package.py asks for them in the finished packages
    from . import licences
    info["licences"] = licences.files(resource(), turbo)
    info["turbo"], info["party"] = str(turbo / readers.TURBO_EXE) if turbo else None, bool(turbo and readers.party_model())
    ok = all(v is True for v in checks.values())
    report = json.dumps({"app": APP_NAME, "version": VERSION, "ok": ok, "checks": checks, "info": info}, indent=1)
    if out:  # windowed apps (Windows, macOS) have no console – write the result to a file
        Path(out).write_text(report, encoding="utf-8")
    elif sys.stdout:
        print(report)
    return 0 if ok else 1


def _drag_names_gtk(window, log):
    """Linux: the names of files dragged over the window, shown at the pointer while dragging (app.js onDragNames).
    The page itself only learns them on the drop; the GTK window gets the file list as soon as the files come in.
    Elsewhere (Windows, Mac) the label at the pointer simply has no names."""
    if getattr(window, "_drag_names", False):  # each page load calls this – connect once
        return
    try:
        import json
        import threading
        import urllib.parse
        from gi.repository import GLib
        from webview.platforms.gtk import BrowserView
        webview = BrowserView.instances[window.uid].webview

        def received(_w, _ctx, _x, _y, data, _info, _time):
            names = [urllib.parse.unquote(u.strip().rstrip("/").rsplit("/", 1)[-1])
                     for u in (data.get_text() or "").splitlines() if u.strip().startswith(("file://", "/"))]
            if names:  # not from GTK's own thread: evaluate_js waits for the page, which needs this thread
                threading.Thread(target=window.evaluate_js, args=(f"PenPal.onDragNames({json.dumps(names)})",),
                                 daemon=True).start()
            return False

        GLib.idle_add(lambda: webview.connect("drag-data-received", received) and False)
        window._drag_names = True
    except Exception as ex:  # noqa: BLE001 – only the names at the pointer are missing then
        log.warning("file names while dragging not available: %s", ex)


def side_button_step(button: int) -> int | None:
    """GTK numbers the mouse's side buttons 8 (back) and 9 (forward)."""
    return {8: -1, 9: 1}.get(button)


def _side_buttons_gtk(window, log):
    """Linux (#4): WebKitGTK keeps the mouse's side buttons to itself – the page never sees them, so app.js's
    mouseup handler (Windows, Mac) cannot react. Here they go back / forward like PenPal's own buttons."""
    if getattr(window, "_side_buttons", False):  # each page load calls this – connect once
        return
    try:
        import threading
        from gi.repository import GLib
        from webview.platforms.gtk import BrowserView
        webview = BrowserView.instances[window.uid].webview

        def pressed(_w, event):
            step = side_button_step(event.button)
            if step is None:
                return False
            js = f"if (S.state && !S.wizard) navGo({step})"
            threading.Thread(target=window.evaluate_js, args=(js,), daemon=True).start()
            return True  # handled – WebKit does not get it (no second, own navigation)

        GLib.idle_add(lambda: webview.connect("button-press-event", pressed) and False)
        window._side_buttons = True
    except Exception as ex:  # noqa: BLE001 – the side buttons then do nothing, as before
        log.warning("mouse side buttons not available: %s", ex)


LINUX_APP_ID = "penpal"  # = penpal.desktop and its StartupWMClass


def _linux_app_id(log):
    """The taskbar finds the starter's icon by the window's app id (Wayland) / WM class (X11). Started as
    `python -m penpal`, GTK would report 'python3', no starter matches, and KDE shows its generic 'W'."""
    try:
        from gi.repository import GLib
        GLib.set_prgname(LINUX_APP_ID)
        GLib.set_application_name(APP_NAME)
    except Exception as ex:
        log.warning("app id not set: %s", ex)


def _linux_icon() -> str | None:
    """Window icon for desktops/X11 that don't take it from the starter."""
    for p in (resource("packaging", "icons", "penpal.png"),
              Path.home() / ".local/share/icons/hicolor/256x256/apps/penpal.png"):
        if p.is_file():
            return str(p)
    return None


ALREADY_OPEN = {
    "de": ("PenPal ist schon geöffnet", "Mit diesem Ordner arbeitet schon ein PenPal – auf diesem oder, wenn der Ordner geteilt ist, auf einem "
           "anderen Computer. Zwei gleichzeitig würden sich gegenseitig überschreiben. Bitte dort weiterarbeiten oder es dort schließen.",
           "Wurde PenPal gerade erst geschlossen, gibt es noch Speicher frei: In einer Minute erneut starten.", "OK"),
    "en": ("PenPal is already open", "A PenPal is already working with this folder – on this computer or, if the folder is shared, on another one. "
           "Two at the same time would overwrite each other's work. Please go on there, or close it there.",
           "If PenPal was closed just now, it is still freeing memory: start it again in a minute.", "OK")}


def _already_open(log, folder: Path) -> None:
    """The second start only says so, in a small window of its own (the same on every system), and ends."""
    from html import escape

    import webview
    title, what, closing, ok = ALREADY_OPEN["de" if config.load().get("language") == "de" else "en"]

    class Close:
        def close(self):
            webview.windows[0].destroy()
    gui = None
    if sys.platform.startswith("linux"):
        gui = "gtk"
        _linux_app_id(log)
    webview.create_window(APP_NAME, js_api=Close(), width=500, height=380, resizable=False, html=(
        f"<body style='font:15px system-ui,sans-serif;margin:24px;color:#1f2328'><h2 style='margin:0 0 12px'>{title}</h2>"
        f"<p>{what}</p><p style='font-size:13px;overflow-wrap:anywhere'>{escape(str(folder))}</p><p style='color:#59636e;font-size:13px'>{closing}</p>"
        f"<button autofocus style='float:right;font:inherit;padding:6px 20px' onclick='pywebview.api.close()'>{ok}</button></body>"))
    webview.start(gui=gui, icon=_linux_icon() if gui else None)


def main():
    arg =next((a for a in sys.argv[1:] if a.startswith("--self-test")), None)
    if arg:
        sys.exit(self_test(arg.partition("=")[2] or None, window=True))
    logging.basicConfig(
        filename=config.log_file(), level=logging.INFO, encoding="utf-8",
        format="%(asctime)s %(levelname)s %(message)s",
    )
    log = logging.getLogger("penpal")
    log.info("---- %s %s starting (%s)", APP_NAME, VERSION, sys.platform)

    from . import instance, library
    if not instance.take(library.root(), wait=3):  # before anything in the library is read or cleared
        log.info("PenPal is already open – this start ends")
        _already_open(log, library.root())
        return

    import webview
    from .app import Api

    api = Api()
    window = webview.create_window(
        APP_NAME,
        url=str(resource("web", "index.html")),
        js_api=api,
        width=1120, height=780, min_size=(900, 660),
        background_color="#FFFFFF",
        text_select=True,
    )
    api._attach(window)

    def on_drop(e):
        """Dropped photos/folders: the browser part can't see real paths, pywebview can."""
        try:
            files = e["dataTransfer"]["files"]
            paths = [f.get("pywebviewFullPath") for f in files]
            if not all(paths):  # the window gave no path for a file: logged, and the page shows the drop failed
                log.warning("drop: no path for %d of %d file(s)", paths.count(None), len(files))
            items = api.classify_paths([p for p in paths if p])
            window.evaluate_js(f"PenPal.onDropped({__import__('json').dumps(items)})")
        except Exception as ex:
            log.warning("drop failed: %s", ex)
            window.evaluate_js("PenPal.onDropped({photos: [], documents: [], pdfs: [], typed: []})")  # the page shows it

    def on_loaded():
        try:
            from webview.dom import DOMEventHandler
            # only on the empty helper element, never on the document: pywebview sends the whole event to Python,
            # and for the document that is the whole page – on every dragover many times a second (the window froze).
            # Dragover is stopped in app.js; app.js passes each real drop on to the helper.
            window.dom.get_element("#dropSink").events.drop += DOMEventHandler(on_drop, True, True)
        except Exception as ex:
            log.warning("drag & drop not available: %s", ex)
        if sys.platform.startswith("linux"):
            _drag_names_gtk(window, log)
            _side_buttons_gtk(window, log)

    window.events.loaded += on_loaded
    gui = None
    icon = None
    if sys.platform.startswith("linux"):
        try:  # GTK is preinstalled on most Linux desktops; avoids pywebview trying Qt first on KDE
            import gi  # noqa: F401
            gui = "gtk"
            _linux_app_id(log)
        except ImportError:
            gui = None
        icon = _linux_icon()
    _free_ai_memory_on_exit(log, api)
    # WebKit keeps a disk cache of the interface files and would otherwise keep running an old
    # app.js after an update. The cache only holds our own files (no data) – settings and
    # local storage live elsewhere and stay.
    import shutil
    shutil.rmtree(config.config_dir() / "webview" / "cache", ignore_errors=True)
    webview.start(gui=gui, debug=bool(os.environ.get("PENPAL_DEBUG")), private_mode=False,
                  storage_path=str(config.config_dir() / "webview"), icon=icon)
    _unload(log, api)  # window closed normally


_closing = {"done": False}


def _unload(log, api=None):
    """Closing: first keep the running AI work (how far it got) for the next start, then free the graphics memory.
    Runs once – whether the window was closed, the system ended PenPal or Python exits."""
    if _closing["done"]:
        return
    _closing["done"] = True
    if api is not None:
        try:
            n = api._runner.keep_on_exit()
            if n:
                log.info("kept %d running/waiting job(s) to continue at the next start", n)
        except Exception as ex:
            log.warning("could not keep the running work: %s", ex)
    try:  # the Handschrift-Turbo (and a training it runs) ends with PenPal
        from . import readers
        readers.turbo.stop()
    except Exception as ex:
        log.warning("could not stop the Handschrift-Turbo: %s", ex)
    from . import ollama
    from . import notices
    notices.flush()  # also when ended from outside: the last lines of the log
    try:
        from . import engines
        engines.ENGINES["strata"].end()
        gone = ollama.unload_used()
        if gone:
            log.info("unloaded AI model(s) on exit: %s", ", ".join(gone))
    except Exception as ex:
        log.warning("could not unload models: %s", ex)


def _free_ai_memory_on_exit(log, api=None):
    """Also when PenPal is ended from outside (logout, kill, Ctrl+C): free the graphics memory.
    Only a hard crash can skip this – then Ollama unloads by itself after 15 minutes."""
    import atexit
    import signal
    atexit.register(_unload, log, api)

    def stop(signum, _frame):
        _unload(log, api)
        os._exit(0)
    for sig in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGHUP", None)):
        if sig is not None:
            try:
                signal.signal(sig, stop)
            except (ValueError, OSError):
                pass
    if sys.platform.startswith("linux"):  # the GTK main loop only sees signals through GLib
        try:
            from gi.repository import GLib
            try:
                from gi.repository import GLibUnix
                add = GLibUnix.signal_add
            except ImportError:
                add = GLib.unix_signal_add
            for sig in (signal.SIGTERM, signal.SIGHUP):
                add(GLib.PRIORITY_HIGH, sig, lambda *_: stop(None, None))
        except Exception:
            pass


if __name__ == "__main__":
    main()
