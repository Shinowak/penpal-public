import time

from penpal import hardware


def test_live_load_never_raises_and_has_shape():
    hardware.live_load()
    time.sleep(0.2)
    d = hardware.live_load([{"name": "m", "size": 2 * hardware.GB, "size_vram": hardware.GB}])
    assert set(d) == {"cpu", "cores", "ram_used_gb", "ram_total_gb", "gpu", "ai"}
    assert d["ai"] == [{"name": "m", "gb": 2.0, "gpu_gb": 1.0}]
    if d["cpu"] is not None:
        assert 0 <= d["cpu"] <= 100
    if d["ram_total_gb"]:
        assert 0 < d["ram_used_gb"] <= d["ram_total_gb"]


def test_cpu_first_reading_is_none_not_garbage(monkeypatch):
    hardware._CPU_PREV.clear()
    monkeypatch.setattr(hardware, "_cpu_times", lambda: (50, 100))
    assert hardware._cpu_percent() is None
    monkeypatch.setattr(hardware, "_cpu_times", lambda: (80, 200))
    assert hardware._cpu_percent() == 30
