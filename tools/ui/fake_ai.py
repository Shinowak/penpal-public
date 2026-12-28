"""A stand-in for the AI engine, only for the walk through the app (walk.py): answers every request at once in the form
that was asked for. It sits where PenPal talks to the engine, so everything above it is the real program. Not part of the app."""
import base64
import io
import json
import re

from PIL import Image, ImageStat

# on the first pupil's photo the paper is white, on the second's grey (walk.py) – so a page read twice stays the same
PAPER = {"Anna Berg": 255, "Ben Kaya": 170}
PUPILS = {"Anna Berg": "Die Dampfmaschine machte Fabriken unabhängig vom Wasser.",
          "Ben Kaya": "In England gab es viel Kohle und Eisen."}
MET = {"Anna Berg": 1, "Ben Kaya": 2}  # how many of the two expectations each pupil meets: 5 and 10 of 10 points
GUIDANCE = "Inhalt zählt am meisten."  # what the walk types as the teacher's guidance, and the thinking it chooses
THINKING = "high"


def _empty(schema: dict):
    """The smallest answer that fits the schema."""
    if schema.get("enum"):
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object":
        return {k: _empty(v) for k, v in (schema.get("properties") or {}).items()}
    return {"array": [], "string": "", "number": 0, "integer": 0, "boolean": False}.get(kind)


def _whose(image_b64: str) -> str:
    grey = ImageStat.Stat(Image.open(io.BytesIO(base64.b64decode(image_b64))).convert("L")).median[0]
    return min(PAPER, key=lambda name: abs(PAPER[name] - grey))


def answer(body: dict) -> str:
    schema = body.get("format")
    if not schema:
        return "ok"
    props, prompt = schema.get("properties", {}), "\n".join(m.get("content", "") for m in body["messages"])
    out = _empty(schema)
    if "lines" in props:                                       # reading a photo
        name = _whose(body["messages"][-1]["images"][0])
        out["lines"] = [{"bbox_2d": [100, 80 + 60 * i, 800, 120 + 60 * i], "text": x} for i, x in enumerate([name, PUPILS[name]])]
    elif "items" in props:                                     # a checklist: the first expectation met, the others not
        from penpal import catalog
        name = next(x for x, text in PUPILS.items() if text in prompt)
        assert GUIDANCE in prompt, "the teacher's guidance did not reach the AI"
        assert body["think"] and body["think"] == catalog.think_value(body["model"], THINKING), f"thinking: {body['think']}"
        n = len(re.findall(r"^\d+\. .* \[[\d.,]+ P\]$", prompt, re.M))
        out["items"] = [{"n": i, "quote": PUPILS[name] if i <= MET[name] else "", "note": "Testnotiz",
                         "status": "full" if i <= MET[name] else "missing", "points": 99 if i <= MET[name] else 0}
                        for i in range(1, n + 1)]
        out.update(points_reason="Testgrund.", comment=f"Kommentar: {PUPILS[name]}")
    elif "overall" in props:
        text = next(text for text in PUPILS.values() if text in prompt)
        out.update(overall=f"Rückmeldung: {text}", strengths=["Stärke"], development=["Nächster Schritt"])
    return json.dumps(out, ensure_ascii=False)


def install(api, files: list[str], failed) -> None:
    """The engine answers from here; the file dialog returns `files`; nothing is opened on this computer. failed(text):
    called when a request lacks what it needs."""
    from penpal import ollama

    def stream(path, body, timeout=900):
        try:
            said = answer(body)
        except Exception as e:
            failed(f"request to the AI: {e!r}")
            raise
        yield {"message": {"content": said}, "done": False}
        yield {"done": True, "done_reason": "stop", "eval_count": 1, "eval_duration": 1_000_000}
    ollama._stream = stream
    ollama.start = lambda *a, **k: None
    ollama.warm_up = lambda *a, **k: 0.0
    api.pick_files = lambda typed_work=False: list(files)
    api.open_path = api.open_url = lambda target: None
    api.ollama_update_check = lambda *a: None
