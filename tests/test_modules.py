"""The panel behind the AI switch: every part with its state – and switching off under a running job asks first."""
import threading
import time

from penpal import config, ollama


def _api(monkeypatch, loaded=()):
    from penpal.app import Api
    config.update(model="qwen3.8:27b", setup_done=True)
    monkeypatch.setattr(ollama, "is_running", lambda: True)
    monkeypatch.setattr(ollama, "loaded", lambda: [{"name": n} for n in loaded])
    return Api()


def test_the_model_shows_loading_while_the_start_loads_it(sandbox, monkeypatch):
    api = _api(monkeypatch)
    api._runner.current = {"kind": "ai", "name": "prepare_ai", "label": "ai"}
    api._runner.active = {"roles": list(config.ROLES), "loading": True}
    row = next(r for r in api.modules()["rows"] if r["id"].startswith("model:"))
    assert row["loading"] and not row["on"] and row["doing"]["kind"] == "ai"


def test_switching_off_a_working_model_asks_and_halts_only_when_told(sandbox, monkeypatch):
    api = _api(monkeypatch, loaded=["qwen3.8:27b"])
    r = api._runner
    r.current = r._task("t1", "assess", "assess", r.assess_students, ("a1", ["s1"]))
    r.q.queue.append(r._task("t2", "export", "export", r.export_all, ("a1", ["feedback"])))  # waits (worker not woken)
    r.active = {"roles": list(config.ROLES)}
    unloaded = []
    monkeypatch.setattr(ollama, "unload", lambda m: unloaded.append(m))
    monkeypatch.setattr(ollama, "abort", lambda tid: None)
    mid = next(x["id"] for x in api.modules()["rows"] if x["id"].startswith("model:"))
    res = api.module_set(mid, False)
    assert res["ask"]["pausable"] and res["ask"]["job"]["kind"] == "assess"
    assert not unloaded and not r.pause_flag.is_set() and len(r.q.queue) == 1          # nothing happened yet
    res = api.module_set(mid, False, force=True)
    assert res["ok"] and unloaded == ["qwen3.8:27b"]
    assert r.pause_flag.is_set() and not r.q.queue                                      # the job pauses …
    assert [j["fn"] for j in r.paused] == ["export_all"]                                # … the waiting one is set aside


def test_switching_learning_off_does_not_end_a_second_reading(sandbox, monkeypatch):
    from penpal import readers
    api = _api(monkeypatch)
    r = api._runner
    monkeypatch.setattr(readers, "turbo_available", lambda: True)
    monkeypatch.setattr(readers, "turbo_gpu", lambda wait=True: {"name": "Card", "vram_gb": 16})
    monkeypatch.setattr(readers, "gpu_can_learn", lambda wait=True: True)
    r.current = r._task("t1", "second", "second", r.second_read, ("a1", "s1"))
    res = api.module_set("party", False)
    assert res.get("ok") and not r.cancel_flag.is_set() and config.load()["party_learn"] is False


def test_an_idle_part_switches_off_without_asking(sandbox, monkeypatch):
    api = _api(monkeypatch, loaded=["qwen3.8:27b"])
    monkeypatch.setattr(ollama, "unload", lambda m: None)
    mid = next(r["id"] for r in api.modules()["rows"] if r["id"].startswith("model:"))
    assert api.module_set(mid, False)["ok"]


def test_a_model_that_cannot_be_loaded_says_why(sandbox, monkeypatch):
    api, seen = _api(monkeypatch), []

    def full(model):
        raise ollama.OllamaError("err_vram", "not enough GPU memory")
    monkeypatch.setattr(ollama, "warm_up", full)
    api._emit = seen.append
    mid = next(r["id"] for r in api.modules()["rows"] if r["id"].startswith("model:"))
    assert api.module_set(mid, True)["ok"]
    for _ in range(100):
        if seen:
            break
        time.sleep(0.02)
    assert seen == [{"type": "ai_failed", "key": "err_vram", "why": ""}]


def test_a_load_that_was_switched_off_is_no_failure(sandbox, monkeypatch):
    api, seen, gone = _api(monkeypatch), [], threading.Event()

    def load(model):
        gone.wait(5)
        raise OSError("connection reset")  # what is left when Ollama ends under it
    monkeypatch.setattr(ollama, "warm_up", load)
    monkeypatch.setattr(ollama, "unload", lambda m: None)
    monkeypatch.setattr(ollama, "abort", lambda tid, real=ollama.abort: (real(tid), gone.set()))
    api._emit = seen.append
    mid = next(r["id"] for r in api.modules()["rows"] if r["id"].startswith("model:"))
    api.module_set(mid, True)
    assert next(r for r in api.modules()["rows"] if r["id"] == mid)["loading"]
    after = api.module_set(mid, False)["modules"]
    assert not next(r for r in after["rows"] if r["id"] == mid)["loading"] and seen == []
