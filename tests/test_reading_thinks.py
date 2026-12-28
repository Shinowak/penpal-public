"""Reading handwriting can think first (#164): the reading request carries the model's value for the level and room
for the thought; without a level it stays as fast as before."""
import json
from penpal import ollama, transcribe

MODEL = "qwen3.5:9b-q8_0"  # a catalogue model that thinks ('medium' → True)


def _read(monkeypatch, think=None, model=MODEL):
    seen = {}

    def stream(path, body, timeout=900):
        seen["body"] = body
        yield {"message": {"content": json.dumps({"lines": [{"text": "Die Zele", "box": [10, 10, 200, 40]}]})}}
        yield {"done": True, "eval_count": 1, "eval_duration": 1e9}
    monkeypatch.setattr(ollama, "_stream", stream)
    res = transcribe.read_page_lines(model, "img", (1000, 1000), keep=True, think=think)
    return seen["body"], res


def test_without_a_level_reading_does_not_think(monkeypatch):
    body, res = _read(monkeypatch)
    assert body["think"] is False and res["text"] == "Die Zele"


def test_at_medium_reading_thinks_and_gets_room_for_it(monkeypatch):
    plain, _ = _read(monkeypatch)
    body, res = _read(monkeypatch, think="medium")
    assert body["think"] is True and res["text"] == "Die Zele"
    assert body["options"]["num_predict"] > plain["options"]["num_predict"]


def test_a_model_without_thinking_reads_as_before(monkeypatch):
    body, _ = _read(monkeypatch, think="medium", model="olmocr2:7b")
    assert body["think"] is False


def test_finding_language_errors_thinks_at_medium(monkeypatch):
    from penpal import assess
    seen = {}

    def chat_json(model, messages, schema, **kw):
        seen.update(kw)
        return {"errors": []}
    monkeypatch.setattr(ollama, "chat_json", chat_json)
    assess.language_errors(MODEL, "Die Zele teilt sich.", None, "biology", "de", text_lang="de")
    assert seen.get("think") == "medium"
