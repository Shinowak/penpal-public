"""Model jobs: one model for everything, or own models for reading – depending on whether language is assessed."""
from penpal import config
from penpal.app import Api
from penpal.pipeline import Runner


def test_one_model_does_everything_unless_readers_are_set():
    config.update(model="big", model_key="qwen38-q3")
    assert Runner.read_model(True) == Runner.read_model(False) == "big"
    config.update(read_model="keeper", read_model_key="qwen35-9b")
    assert Runner.read_model(True) == "keeper" and Runner.read_model(False) == "keeper"  # no own fast reader → the same
    config.update(read_model_fix="fast", read_model_fix_key="qwen35-4b")
    assert Runner.read_model(True) == "keeper" and Runner.read_model(False) == "fast"
    assert Runner.model() == "big"


def test_single_mode_ignores_the_readers_but_keeps_them_for_later():
    config.update(model="big", model_key="qwen38-q3", read_model="keeper", read_model_key="qwen35-9b",
                  read_model_fix="fast", read_model_fix_key="qwen35-4b", model_mode="single")
    assert Runner.read_model(True) == Runner.read_model(False) == "big"
    config.update(model_mode="multi")
    assert Runner.read_model(False) == "fast"


def test_a_reader_equal_to_the_assessing_model_means_no_separate_one(monkeypatch):
    config.update(model="big", model_key="qwen38-q3")
    api = Api()
    monkeypatch.setattr(api, "_have", lambda key: {"qwen38-q3": "big", "qwen35-4b": "fast"}.get(key))
    assert api.set_models("multi", "qwen38-q3", "qwen38-q3", "qwen35-4b") == {"ok": True, "switched": True}
    s = config.load()
    assert s["read_model"] is None and s["read_model_fix"] == "fast" and s["model_mode"] == "multi"


def test_back_to_the_same_model_for_reading(monkeypatch):
    config.update(model="big", model_key="qwen38-q3", read_model="keeper", read_model_key="qwen35-9b", model_mode="multi")
    api = Api()
    monkeypatch.setattr(api, "_have", lambda key: {"qwen38-q3": "big", "qwen35-9b": "keeper"}.get(key))
    assert api.use_model(None, "read") == {"ok": True, "switched": True}
    s = config.load()
    assert s["read_model"] is None and s["model_mode"] == "single"


def _runner(events, vram):
    r = Runner(events.append)
    r._hw = {"accel": "gpu", "vram_gb": vram, "ram_gb": 32}
    return r


def test_switching_frees_memory_and_says_why(monkeypatch):
    from penpal import ollama
    config.update(model="big:1", model_key="qwen38-q3", read_model="small:1", read_model_key="qwen35-4b", model_mode="multi")
    events, unloaded = [], []
    r = _runner(events, 16)
    monkeypatch.setattr(ollama, "loaded", lambda: [{"name": "small:1"}])
    monkeypatch.setattr(ollama, "unload", unloaded.append)
    r._on_switch("small:1", "big:1")
    ev = events[-1]
    assert ev["type"] == "ai_model" and ev["roles"] == ["assess"] and ev["loading"]
    assert ev["swap"]["from"] == "Qwen 3.5 · 4B" and ev["swap"]["mem"] == 16
    assert unloaded == ["small:1"]


def test_no_unloading_when_both_fit(monkeypatch):
    from penpal import ollama
    config.update(model="big:1", model_key="qwen38-q3", read_model="small:1", read_model_key="qwen35-4b", model_mode="multi")
    events, unloaded = [], []
    r = _runner(events, 24)
    monkeypatch.setattr(ollama, "loaded", lambda: [{"name": "small:1"}])
    monkeypatch.setattr(ollama, "unload", unloaded.append)
    r._on_switch("small:1", "big:1")
    assert "swap" not in events[-1] and unloaded == []


def test_one_model_for_everything_is_reported_with_all_its_jobs(monkeypatch):
    from penpal import ollama
    config.update(model="big:1", model_key="qwen38-q3")
    events = []
    r = _runner(events, 16)
    monkeypatch.setattr(ollama, "loaded", lambda: [])
    r._on_switch(None, "big:1")
    assert events[-1]["roles"] == ["assess", "read", "read_fix"] and not events[-1]["separate"]
