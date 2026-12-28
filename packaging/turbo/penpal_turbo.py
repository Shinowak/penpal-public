"""Handschrift-Turbo – PenPal's optional add-on for reading handwriting on the processor (Kraken, Apache-2.0).

A separate program because Kraken needs its own Python (3.10–3.13) and PyTorch (large). PenPal starts it once and
talks to it through stdin/stdout, one JSON object per line:

  {"cmd": "read", "image": "page.jpg" | "image_b64": "…", "model": "base.mlmodel" | null, "gpu": false}
      (image_b64: the page itself – PenPal never writes decrypted pupils' photos to disk for this;
       gpu: party may read on the graphics card – only asked for when the AI model has left it)
      → {"ok": true, "lines": [{"text", "box": [x1, y1, x2, y2] (0..1 of the page), "conf"}], "secs"}
  {"cmd": "train", "data": "lines.jsonl", "eval": "eval.jsonl" | null, "base": "base.mlmodel", "out": "dir", "epochs": 25}
      lines.jsonl: one {"image": "line.png", "text": "…"} per line to learn from (confirmed, and from version 4 also
      party's lines of pages not confirmed yet); eval.jsonl: confirmed lines only to measure on, never learnt
      (without it Kraken measures on a part of lines.jsonl)
      → progress lines {"progress": "stage", ...}, then {"ok": true, "model": "dir/best.safetensors", "accuracy"}
  {"cmd": "train_party", "data": "pages.jsonl", "base": "model.safetensors" | null, "out": "dir", "epochs": 2}
      only with a graphics card (the Grafikkarten-Lernpaket: this program built with CUDA or ROCm PyTorch);
      pages.jsonl: one {"image": "page.png", "lines": [{"box": [x1, y1, x2, y2] (0..1), "text"}]} per page
      → progress lines, then {"ok": true, "model": "dir/best_….safetensors", "accuracy"}
  {"cmd": "ping"} → {"ok": true, "version", "party", "gpu": {"name", "vram_gb", "kind": "cuda"|"rocm"} | null}

Without "serve" on the command line every argument is one JSON command (for tests)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape

VERSION = "4"  # 2: party (optional model) as a second way of reading · 3: party reads and learns on a graphics card
# · 4: "train" takes lines to measure on ("eval"), held out of the learning (#147)
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
BASE = HERE / "models" / "McCATMuS_nfd_nofix_V1.mlmodel"  # CC-BY-4.0, Alix Chagué et al. (zenodo 13788177)
_models: dict[str, object] = {}
# party (Apache-2.0, B. Kiessling): a page-wise recogniser that already knows modern handwriting – more accurate from
# the start, but minutes per page on the processor and not trained here. Optional: its model folder (~1 GB) lies in
# models/party next to this program, or PenPal passes its path ("party:<file>").
PARTY = Path(sys.executable).parent / "models" / "party" / "model.safetensors"


def _hf_offline() -> None:
    """party builds its model from two parts it would otherwise fetch from Hugging Face on first use (~0.5 GB: the
    bytellama decoder and the Swin image encoder). They lie next to its model (models/party/hf; PenPal names the
    folder if party is installed elsewhere) – nothing is ever fetched: no download behind the teacher's back, and it
    works without internet. Set when this program starts, before any library reads these settings."""
    for d in (os.environ.get("PENPAL_PARTY_DIR"), PARTY.parent):
        if d and (Path(d) / "hf").is_dir():
            os.environ["HF_HUB_CACHE"] = str(Path(d) / "hf")
            break
    os.environ["HF_HUB_OFFLINE"] = "1"


def party_file(spec: str | None = None) -> Path | None:
    p = Path(spec.split(":", 1)[1]) if spec and spec.startswith("party:") and len(spec) > 6 else PARTY
    return p if p.is_file() else None


def gpu() -> dict | None:
    """The graphics card this program can use – only in the Grafikkarten-Lernpaket (CUDA for NVIDIA, ROCm for AMD on
    Linux; ROCm also answers as 'cuda'). The processor build has none. Apple's graphics are left out on purpose: they
    lack an operator the models need."""
    if "gpu" not in _models:
        info = None
        try:
            import torch
            if torch.cuda.is_available():
                p = torch.cuda.get_device_properties(0)
                info = {"name": p.name, "vram_gb": round(p.total_memory / 2**30, 1),
                        "kind": "rocm" if getattr(torch.version, "hip", None) else "cuda"}
        except Exception:  # noqa: BLE001 – no usable card is an answer, not an error
            info = None
        _models["gpu"] = info
    return _models["gpu"]


CHUNK = 256  # queries per piece in party's attention on the graphics card


def _chunked_attention():
    """party attends over a whole page at once: on the graphics card that needs ~11 GB in one go and fails on 16 GB
    cards while learning. In pieces of CHUNK queries the result is the same and fits. Patched before any model is
    built (each attention layer takes the function when it is made)."""
    import torch
    from party.modules import attention
    if getattr(attention, "_penpal_chunked", False):
        return
    orig = attention._attention_call

    def call(q, k, v, mask, dropout_p, is_causal):
        s_q, s_k = q.shape[-2], k.shape[-2]
        if s_q <= CHUNK:
            return orig(q, k, v, mask, dropout_p, is_causal)
        if mask is not None:
            mask = mask[:, None, :, :]
        out = []
        for i in range(0, s_q, CHUNK):
            j = min(i + CHUNK, s_q)
            m = mask[..., i:j, :] if mask is not None and mask.shape[-2] == s_q else mask
            if is_causal and m is None:  # causal for this piece: row r may see columns up to r (+ any earlier keys)
                rows = torch.arange(i, j, device=q.device)[:, None] + (s_k - s_q)
                m = torch.arange(s_k, device=q.device)[None, :] <= rows
            out.append(torch.nn.functional.scaled_dot_product_attention(q[..., i:j, :], k, v, attn_mask=m,
                                                                        dropout_p=dropout_p, is_causal=False))
        return torch.cat(out, dim=-2)
    attention._attention_call = call
    attention._penpal_chunked = True


def _threads():
    import torch
    torch.set_num_threads(max(1, (os.cpu_count() or 2) - 2))  # leave room for the window and the AI


def _model(path: str | None):
    """The base model (.mlmodel) or a model trained here (.safetensors – Kraken 7's own format)."""
    from kraken.lib import models
    p = str(path or BASE)
    if p not in _models:
        if p.endswith(".safetensors"):
            from kraken.models import load_models
            _models[p] = models.TorchSeqRecognizer(load_models(p, tasks=["recognition"])[0])
        else:
            _models[p] = models.load_any(p)
    return _models[p]


FLAT = 1.5  # wider than this × its height = no page: landscape pages and double pages (1.41) stay as they are


def _find_lines(im):
    """Kraken finds the lines on a picture scaled to 1800 px height: a flat strip became huge – minutes on the
    processor, its letters too large to be recognised (#252, #145). It is searched on a sheet of page proportions,
    empty below the strip: positions stay the same. What reaches into the empty part is cut off there."""
    from kraken import blla
    w, h = im.size
    if w <= FLAT * h:
        return blla.segment(im)
    from PIL import Image
    rgb = im.convert("RGB")
    paper = rgb.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))  # its own colour: no edge that looks like a line
    sheet = Image.new("RGB", (w, round(w * 1.414)), paper)
    sheet.paste(rgb, (0, 0))
    seg = blla.segment(sheet)
    seg.lines = [l for l in seg.lines if min(y for _, y in l.baseline) < h]
    for l in seg.lines:  # Kraken leaves out a line whose outline is not wholly inside the picture
        l.baseline = [(x, min(y, h - 1)) for x, y in l.baseline]
        l.boundary = [(x, min(y, h - 1)) for x, y in l.boundary]
    return seg


def read(image: str | None, model: str | None = None, image_b64: str | None = None, use_gpu: bool = False) -> dict:
    import base64
    import io
    from PIL import Image
    from kraken import rpred
    t0 = time.time()
    im = Image.open(io.BytesIO(base64.b64decode(image_b64)) if image_b64 else image)
    im.load()
    w, h = im.size
    seg = _find_lines(im)
    lines = []
    if model and str(model).startswith("party"):
        recs = _party_read(im, seg, model, use_gpu)
    else:
        recs = rpred.rpred(_model(model), im, seg)
    for rec in recs:
        xs = [x for x, _ in rec.boundary] if getattr(rec, "boundary", None) else [0, w]
        ys = [y for _, y in rec.boundary] if getattr(rec, "boundary", None) else [0, h]
        confs = getattr(rec, "confidences", None) or []
        conf = sum(confs) / len(confs) if confs else 0.0
        lines.append({"text": unicodedata.normalize("NFC", rec.prediction).strip(),
                      "box": [round(min(xs) / w, 4), round(min(ys) / h, 4), round(max(xs) / w, 4), round(max(ys) / h, 4)],
                      "conf": round(conf, 3)})
    return {"ok": True, "lines": [l for l in lines if l["text"]], "secs": round(time.time() - t0, 2)}


def _party_read(im, seg, spec: str, use_gpu: bool = False):
    """party reads the lines Kraken found (it cannot find lines itself). On the graphics card only when asked
    (use_gpu): reading next to the AI model – which sits in the same memory – stays on the processor."""
    from kraken.tasks import RecognitionTaskModel
    from party.configs import PartyRecognitionInferenceConfig
    f = party_file(spec)
    if not f:
        raise RuntimeError("party model not installed")
    card = gpu() if use_gpu else None
    if card:
        _chunked_attention()
    key = f"{f}|{'gpu' if card else 'cpu'}"
    if _models.get("party_file") != key:  # the base model or one learned on the teacher's pages, on this device
        _models.pop("party", None)
        _models["party"], _models["party_file"] = RecognitionTaskModel.load_model(str(f)), key
    cfg = PartyRecognitionInferenceConfig(accelerator="gpu" if card else "cpu", device=1, precision="32-true",
                                          num_threads=max(1, (os.cpu_count() or 2) - 2), batch_size=8)
    return list(_models["party"].predict(im=im, segmentation=seg, config=cfg))


def _page_xml(png: Path, text: str) -> Path:
    """Kraken 7 trains from PAGE XML (its binary format fails in 7.0.1): one page per line picture."""
    from PIL import Image
    with Image.open(png) as im:
        w, h = im.size
    bl = int(h * 0.72)
    xml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15">'
           f'<Page imageFilename="{png.name}" imageWidth="{w}" imageHeight="{h}"><TextRegion id="r"><Coords points="0,0 {w-1},0 {w-1},{h-1} 0,{h-1}"/>'
           f'<TextLine id="l"><Coords points="0,0 {w-1},0 {w-1},{h-1} 0,{h-1}"/><Baseline points="0,{bl} {w-1},{bl}"/>'
           f'<TextEquiv><Unicode>{escape(unicodedata.normalize("NFD", text))}</Unicode></TextEquiv></TextLine></TextRegion></Page></PcGts>')
    out = png.with_suffix(".xml")
    out.write_text(xml, encoding="utf-8")
    return out


def _child(cmd: list[str], log: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    """Learning runs in a child process of this program. It gets a pipe as its input that nobody writes to: when
    this program ends (PenPal's Stop), the pipe closes and the child ends too – on every system."""
    with open(log, "w", encoding="utf-8") as f:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=f, stderr=subprocess.STDOUT, env=env,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return subprocess.CompletedProcess(cmd, p.wait())


def _end_with_parent():
    """In the learning child: end as soon as the program that started it is gone (its pipe closes). The pipe is taken
    away from everything else – the libraries see an empty input instead (a library touching the input while this
    thread waits on it would wait for ever). Its output goes to the log in UTF-8 – on Windows it would be the old
    code page, which cannot hold the progress bar's lines."""
    import threading
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    pipe = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    sys.stdin = open(0, encoding="utf-8", closefd=False)

    def watch():
        try:
            while os.read(pipe, 1024):
                pass
        except OSError:
            pass
        os._exit(1)
    threading.Thread(target=watch, daemon=True).start()


def _xmls(data: str) -> list[str]:
    rows = [json.loads(l) for l in Path(data).read_text(encoding="utf-8").splitlines() if l.strip()]
    return [str(_page_xml(Path(r["image"]), r["text"])) for r in rows if r.get("text", "").strip()]


def train(data: str, out: str, base: str | None = None, epochs: int = 25, emit=print, eval_data: str | None = None) -> dict:
    xmls = _xmls(data)
    if len(xmls) < 50:
        return {"ok": False, "error": "too_few_lines", "n": len(xmls)}
    lst = Path(out) / "train.lst"
    lst.parent.mkdir(parents=True, exist_ok=True)
    lst.write_text("\n".join(xmls) + "\n", encoding="utf-8")
    emit(json.dumps({"progress": "train", "lines": len(xmls)}), flush=True)
    # on the CPU like reading: Apple's GPU (MPS) lacks an operator the model needs, and the bundled torch has no CUDA
    # training runs in a child process of this same program ('--ketos'): packaged or not, no other Python needed
    me = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
    # several processor cores (Kraken's default is one): measured 2026-11-15, two rounds on 120 lines – 100 s with
    # one thread, 41 s with six. Two cores stay free for the window and the AI, eight are enough.
    threads = max(1, min(8, (os.cpu_count() or 2) - 2))
    cmd = [*me, "--ketos", "-d", "cpu", "--threads", str(threads), "train", "-f", "page", "-i", str(base or BASE), "--resize", "union",
           "-o", str(out), "-q", "early", "--min-epochs", "5", "-N", str(epochs), "--lag", "4", "-B", "8",
           "--augment", "-t", str(lst)]
    base_acc = None
    if eval_data:  # measured only on these lines (#147) – not on a part of what it learns from
        (ev := Path(out) / "eval.lst").write_text("\n".join(_xmls(eval_data)) + "\n", encoding="utf-8")
        cmd += ["-e", str(ev)]
        base_acc = _measure(me, str(base or BASE), ev, threads)  # the model before, on the same lines
        # the base model never learnt any of these lines: a fair floor while the model before may have learnt them
        start_acc = _measure(me, str(BASE), ev, threads) if base and Path(base) != BASE else base_acc
    log = Path(out) / "train.log"
    r = _child(cmd, log)
    best = sorted(Path(out).glob("best_*.safetensors"))
    if r.returncode != 0 or not best:
        return {"ok": False, "error": "train_failed", "log": str(log)}
    acc = float(best[-1].stem.split("_")[-1])
    if base_acc is not None:
        acc = _measure(me, str(best[-1]), ev, threads)
        if acc is None:
            return {"ok": False, "error": "measure_failed", "log": str(Path(out) / "measure.log")}
        return {"ok": True, "model": str(best[-1]), "accuracy": acc, "base_accuracy": base_acc, "start_accuracy": start_acc}
    return {"ok": True, "model": str(best[-1]), "accuracy": acc}


def _measure(me: list[str], model: str, lst: Path, threads: int) -> float | None:
    """How many characters a model reads right on the lines in `lst` (Kraken's 'test'), 0..1 – None if it failed."""
    log = lst.parent / "measure.log"
    r = _child([*me, "--ketos", "-d", "cpu", "--threads", str(threads), "test", "-f", "page", "-m", model, "-e", str(lst)], log)
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines() if r.returncode == 0 and log.exists() else []:
        if line.split("\t")[-1].strip() == "Character Accuracy":  # "88.89%<TAB>Character Accuracy"
            return round(float(line.split("%")[0]) / 100, 4)
    return None


def _party_page_xml(png: Path, lines: list[dict], out: Path) -> Path:
    """One pupil's page as PAGE XML for party: every confirmed line with its box and a baseline near its bottom."""
    from PIL import Image
    with Image.open(png) as im:
        w, h = im.size
    tl = []
    for n, l in enumerate(lines):
        x1, y1, x2, y2 = (round(l["box"][0] * w), round(l["box"][1] * h), round(l["box"][2] * w), round(l["box"][3] * h))
        bl = round(y1 + 0.8 * (y2 - y1))
        tl.append(f'<TextLine id="l{n}"><Coords points="{x1},{y1} {x2},{y1} {x2},{y2} {x1},{y2}"/>'
                  f'<Baseline points="{x1},{bl} {x2},{bl}"/><TextEquiv><Unicode>{escape(l["text"])}</Unicode></TextEquiv></TextLine>')
    xml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15">'
           f'<Page imageFilename="{escape(str(png))}" imageWidth="{w}" imageHeight="{h}"><TextRegion id="r">'
           f'<Coords points="0,0 {w-1},0 {w-1},{h-1} 0,{h-1}"/>{"".join(tl)}</TextRegion></Page></PcGts>')
    out.write_text(xml, encoding="utf-8")
    return out


def learn_batch(card: dict | None) -> int:
    """Lines per learning step for this card – measured 2026-11-15 on an RX 6800 (peak incl. ~1.6 GB desktop):
    8 → 10.7 GB, 4 → 8.5 GB, 2 → 6.3 GB. Below 6.5 GB party only reads (0)."""
    gb = float((card or {}).get("vram_gb") or 0)
    return 8 if gb >= 12 else 4 if gb >= 9 else 2 if gb >= 6.5 else 0


def train_party(data: str, out: str, base: str | None = None, epochs: int = 2, emit=print) -> dict:
    """party learns the teacher's pupils' handwriting on the graphics card: a few rounds with the image side frozen
    (tested 2026-11-14 on an RX 6800: 2 rounds, 13 min, biology 81 → 88 %). One page in ten is kept back to measure."""
    if not gpu():
        return {"ok": False, "error": "no_gpu"}
    batch = learn_batch(gpu())
    if not batch:
        return {"ok": False, "error": "gpu_small"}
    start = Path(base) if base and Path(base).is_file() else party_file()
    if not start:
        return {"ok": False, "error": "party_missing"}
    rows = [json.loads(l) for l in Path(data).read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if any((l.get("text") or "").strip() for l in r.get("lines", []))]
    n_lines = sum(len(r["lines"]) for r in rows)
    if n_lines < 50 or len(rows) < 2:
        return {"ok": False, "error": "too_few_lines", "n": n_lines}
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    xmls = [str(_party_page_xml(Path(r["image"]), [l for l in r["lines"] if (l.get("text") or "").strip()], o / f"p{i:04d}.xml"))
            for i, r in enumerate(rows)]
    val = xmls[::10]
    train = [x for x in xmls if x not in val]
    emit(json.dumps({"progress": "train_party", "pages": len(xmls), "lines": n_lines}), flush=True)
    from party.dataset import compile as compile_
    compile_(train, str(o / "train.arrow"))
    compile_(val, str(o / "val.arrow"))
    (o / "val.lst").write_text(str(o / "val.arrow") + "\n", encoding="utf-8")  # -e takes a list of files
    me = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
    cmd = [*me, "--party", "-d", "cuda:0", "--workers", "1", "train", "-i", str(start), "--freeze-encoder",
           "-r", "1e-4", "--warmup", "20", "-q", "fixed", "-N", str(epochs), "-B", str(batch), "-o", str(o / "ckpt"),
           "-e", str(o / "val.lst"), str(o / "train.arrow")]
    log = o / "train.log"
    r = _child(cmd, log, os.environ | {"TORCHDYNAMO_DISABLE": "1"})  # compiling first costs more than these rounds
    best = sorted((o / "ckpt").glob("best_*.safetensors"))
    if r.returncode != 0 or not best:
        return {"ok": False, "error": "train_failed", "log": str(log)}
    return {"ok": True, "model": str(best[-1]), "accuracy": round(1 - float(best[-1].stem.split("_")[-1]), 4)}


def handle(msg: dict, emit=print) -> dict:
    cmd = msg.get("cmd")
    if cmd == "ping":
        return {"ok": True, "version": VERSION, "party": party_file(msg.get("party")) is not None, "gpu": gpu(),
                "learn_batch": learn_batch(gpu())}
    if cmd == "read":
        return read(msg.get("image"), msg.get("model"), msg.get("image_b64"), bool(msg.get("gpu")))
    if cmd == "train":
        return train(msg["data"], msg["out"], msg.get("base"), int(msg.get("epochs", 25)), emit, msg.get("eval"))
    if cmd == "free":  # party leaves the graphics card: the AI model needs the memory
        for k in ("party", "party_file"):
            _models.pop(k, None)
        if gpu():
            import gc
            import torch
            gc.collect()
            torch.cuda.empty_cache()
        return {"ok": True}
    if cmd == "train_party":
        return train_party(msg["data"], msg["out"], msg.get("base"), int(msg.get("epochs", 2)), emit)
    return {"ok": False, "error": "unknown_command"}


def main(argv: list[str]) -> int:
    _hf_offline()
    if argv[:1] in (["--ketos"], ["--party"]):  # a learning subprocess inside the packaged helper
        _end_with_parent()
        if argv[0] == "--party":  # party learns on the graphics card only
            _chunked_attention()
            from party.cli import cli
        else:
            from kraken.ketos import cli
        sys.argv = [argv[0][2:], *argv[1:]]
        try:
            code = cli() or 0
        except SystemExit as e:  # click ends with sys.exit
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        # end at once: the thread watching the pipe holds it – a normal shutdown would wait for it or crash
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    for stream in (sys.stdin, sys.stdout):  # Windows pipes are not UTF-8 by default – umlauts must arrive intact
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    _threads()
    if argv[:1] == ["serve"]:
        print(json.dumps({"ok": True, "ready": True, "version": VERSION}), flush=True)
        for line in sys.stdin:
            try:
                res = handle(json.loads(line))
            except Exception as e:  # noqa: BLE001 – one bad page must not end the helper
                res = {"ok": False, "error": repr(e)}
            print(json.dumps(res, ensure_ascii=False), flush=True)
        return 0
    for a in argv:
        print(json.dumps(handle(json.loads(a)), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    # Mac/Windows start training's data-loader workers as fresh copies of this packaged program – they must be
    # recognised here, before main() takes their arguments for a command
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main(sys.argv[1:]))
