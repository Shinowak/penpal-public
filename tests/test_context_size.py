"""One context size for every request, as large as the computer allows (#166): 32k when the model still sits fully on
the graphics chip with it, otherwise 16k – found out once when the model is loaded, never by reloading per request."""
import pytest

from penpal import ollama


@pytest.fixture
def engine(monkeypatch):
    """Stands in for Ollama: loads report how much of the model ended up on the graphics chip."""
    state = {"loads": [], "on_chip": {32768: 0.8, 16384: 1.0}, "notes": []}

    class Load:
        def __init__(self, path, body, timeout):
            state["loads"].append(ollama.NUM_CTX)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b""

    def ps(timeout=10):
        share = state["on_chip"][ollama.NUM_CTX]
        return [{"name": "qwen3.8:27b-ud-q3_k_xl", "size": 16_000_000_000, "size_vram": int(16_000_000_000 * share)}]

    monkeypatch.setattr(ollama, "_Long", Load)
    monkeypatch.setattr(ollama, "loaded", ps)
    monkeypatch.setattr(ollama, "unload", lambda m: None)
    monkeypatch.setattr(ollama, "before_use", lambda m: None)
    monkeypatch.setattr(ollama, "_trace", lambda ev: state["notes"].append(ev["key"]) if ev.get("ev") == "note" else None)
    monkeypatch.setattr(ollama, "NUM_CTX", ollama.CTX_LARGE)
    return state


def test_a_model_that_does_not_fit_with_the_large_context_is_loaded_once_more_with_the_small_one(engine):
    ollama.warm_up("qwen3.8:27b-ud-q3_k_xl")
    assert engine["loads"] == [32768, 16384] and ollama.NUM_CTX == 16384
    assert engine["notes"] == ["nt_context_small"]


def test_a_model_that_fits_keeps_the_large_context(engine):
    engine["on_chip"][32768] = 1.0
    ollama.warm_up("qwen3.8:27b-ud-q3_k_xl")
    assert engine["loads"] == [32768] and ollama.NUM_CTX == 32768 and not engine["notes"]


def test_without_a_graphics_chip_the_small_context_spares_the_memory(engine):
    engine["on_chip"] = {32768: 0.0, 16384: 0.0}
    ollama.warm_up("qwen3.8:27b-ud-q3_k_xl")
    assert ollama.NUM_CTX == 16384 and not engine["notes"]  # nothing to tell: a computer without one always works so
