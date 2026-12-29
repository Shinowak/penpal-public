"""Test bridge for screenshots and the layout audit: serves the web interface over HTTP with the real Python API
in a sandbox (own settings, no AI). Settings via PP_SETTINGS (JSON), hardware via PP_HW; PP_FAKE_AI (JSON list of files to
"pick") puts a stand-in in place of the AI (walk.py), PP_AI_ON shows the switch as with a loaded model (pictures only), PP_REPORT: where results are written. Not part of the app."""
import json, os, sys, tempfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
SB = Path(tempfile.mkdtemp(prefix="ppui-"))
(SB / "penpal").mkdir(); (SB / "lib").mkdir()
settings = {"library": str(SB / "lib"), "language": "de", "setup_done": True,
            "model": "qwen3.8:27b-ud-q3_k_xl", "model_key": "qwen38-q3"}
settings.update(json.loads(os.environ.get("PP_SETTINGS", "{}")))
(SB / "penpal" / "settings.json").write_text(json.dumps(settings))
os.environ["XDG_CONFIG_HOME"] = str(SB)
os.environ.update({f"PENPAL_{engine}_URL": "http://127.0.0.1:1" for engine in ("OLLAMA", "MAGNITUDE", "STRATA")})
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from penpal.app import Api
if os.environ.get("PP_FAKE_AI"):  # before the Api looks for it: a Handschrift-Turbo next to PenPal is never started
    from penpal import readers; readers.turbo_dir = lambda: None
api = Api()
HW = {"os": "linux", "cpu": "AMD Ryzen 7 5800X", "ram_gb": 32, "accel": "gpu", "vram_gb": 16, "disk_free_gb": 300,
      "best_gpu": {"name": "AMD Radeon RX 6800", "vram_gb": 16, "vendor": "amd"},
      "gpus": [{"name": "AMD Radeon RX 6800", "vendor": "amd"}]}
HW.update(json.loads(os.environ.get("PP_HW", "{}")))
import penpal.hardware as hwmod; hwmod.detect = lambda: dict(HW); hwmod.free_disk_gb = lambda *a: HW["disk_free_gb"]
api._runner._hw = dict(HW)
REPORT = Path(os.environ.get("PP_REPORT") or Path(__file__).parent / "report.jsonl")
def report(row):
    with open(REPORT, "a") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")
if os.environ.get("PP_FAKE_AI"):
    sys.path.insert(0, str(Path(__file__).parent))
    import fake_ai; fake_ai.install(api, json.loads(os.environ["PP_FAKE_AI"]), lambda text: report({"state": "FAILED", "error": text}))
if os.environ.get("PP_AI_ON"):  # pictures for the README: the AI as in use, although none runs here
    real_modules = api.modules
    api.modules = lambda: (lambda st: st | {"rows": [r | {"on": True, "can": True} if r["id"] == "engine" or r["id"].startswith("model:") else r
                                                     for r in st["rows"]]})(real_modules())
WEB = Path(__file__).resolve().parents[2] / "web"
SHIM = """<script>
window.__ev=[];window.pywebview={api:new Proxy({},{get:(_,n)=>(...a)=>fetch('/api/'+n,{method:'POST',body:JSON.stringify(a)}).then(r=>r.json())})};
addEventListener('load',()=>setTimeout(()=>window.dispatchEvent(new Event('pywebviewready')),50));
setInterval(()=>fetch('/events').then(r=>r.json()).then(e=>e.length&&window.PenPal&&PenPal.onEvents(e)),300);
addEventListener('load',()=>setTimeout(()=>{try{eval(new URLSearchParams(location.search).get('run')||'')}catch(e){document.title='ERR '+e}},1500));
</script>"""
EVENTS = []
api._emit.window = type("W", (), {"evaluate_js": lambda self, js: EVENTS.extend(json.loads(js[js.index("(") + 1:js.rindex(")")]))})()
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, body, ctype):
        self.send_response(200); self.send_header("Content-Type", ctype); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        p = self.path.split("?")[0]
        if p.startswith("/__x/"):  # test scripts from the scratchpad
            f = Path(__file__).parent / p[5:]
            return self._send(f.read_bytes(), "text/javascript")
        if p == "/events":
            out = EVENTS[:]; del EVENTS[:]; return self._send(json.dumps(out).encode(), "application/json")
        f = WEB / ("index.html" if p == "/" else p.lstrip("/"))
        if not f.exists(): self.send_response(404); self.end_headers(); return
        b = f.read_bytes()
        if f.name == "index.html": b = b.replace(b"<script src=\"i18n.js\">", SHIM.encode() + b"<script src=\"i18n.js\">")
        ct = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml", ".woff2": "font/woff2"}.get(f.suffix, "application/octet-stream")
        self._send(b, ct)
    def do_POST(self):
        name = self.path.split("/")[-1]
        args = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or "[]")
        if name == "__report":  # test: layout audit results
            report(args[0])
            return self._send(b"null", "application/json")
        if name == "__emit":  # test: push an event as if it came from Python
            EVENTS.append(args[0]); return self._send(b"null", "application/json")
        try: res = getattr(api, name)(*args)
        except Exception as e: res = {"__error": repr(e)}
        self._send(json.dumps(res, default=str).encode(), "application/json")
ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8765"))), H).serve_forever()
