"""Model recommendation: never a model that failed our test, and realistic speeds."""
from penpal import catalog


def pick(hw):
    return next(m for m in catalog.recommend(hw) if m.get("recommended"))


def test_strong_graphics_card_gets_the_big_model():
    assert pick({"accel": "gpu", "vram_gb": 16, "ram_gb": 32, "disk_free_gb": 100})["key"] == "qwen38-q3"


def test_failed_models_are_never_recommended():
    for hw in ({"accel": "cpu", "ram_gb": 16, "disk_free_gb": 100}, {"accel": "gpu", "vram_gb": 8, "ram_gb": 16, "disk_free_gb": 100},
               {"accel": "apple", "ram_gb": 16, "disk_free_gb": 100}):
        m = pick(hw)
        assert (m.get("our_test") or {}).get("content", 100) >= 50, (hw, m["key"])


def test_measured_speed_is_used_on_a_fitting_graphics_card():
    m = next(x for x in catalog.recommend({"accel": "gpu", "vram_gb": 16, "ram_gb": 32, "disk_free_gb": 100}) if x["key"] == "qwen35-4b")
    assert m["sec_per_page"] == m["our_test"]["sec"]


def test_plan_on_a_16_gb_card_uses_own_readers():
    p = catalog.plan({"accel": "gpu", "vram_gb": 16, "ram_gb": 32, "disk_free_gb": 100})
    assert p["mode"] == "multi" and p["assess"] == "qwen38-q3"
    assert p["read_fix"] and p["read_fix"] != p["assess"]
    assert any(r["key"] == "pl_swap" for r in p["reasons"]["read_fix"])  # both do not fit into 16 GB at once


def test_plan_with_one_small_model_reads_with_it_too():
    p = catalog.plan({"accel": "gpu", "vram_gb": 8, "ram_gb": 16, "disk_free_gb": 100})
    assert p["mode"] == "single" and p["read"] is None and p["read_fix"] is None
    assert p["reasons"]["read_fix"][-1]["key"] == "pl_fix_same"


def test_plan_readers_never_read_the_content_clearly_worse():
    for hw in ({"accel": "gpu", "vram_gb": v, "ram_gb": 32, "disk_free_gb": 200} for v in (12, 16, 20, 24, 32, 48)):
        p = catalog.plan(hw)
        ref = catalog._measured(catalog.BY_KEY[p["assess"]]).get("content", 96)
        if p["read_fix"]:
            assert catalog.BY_KEY[p["read_fix"]]["our_test"]["content"] >= ref - 2, hw
        if p["read"]:
            assert catalog.BY_KEY[p["read"]]["our_test"]["content"] >= ref - 4, hw


def test_plan_reader_for_language_keeps_more_mistakes():
    p = catalog.plan({"accel": "gpu", "vram_gb": 16, "ram_gb": 32, "disk_free_gb": 100})
    if p["read"]:
        a = catalog._measured(catalog.BY_KEY[p["assess"]])
        assert catalog.BY_KEY[p["read"]]["our_test"]["keep"] >= a["keep"] - 3


def test_a_pure_reader_is_never_suggested_for_assessing():
    for hw in ({"accel": "gpu", "vram_gb": v, "ram_gb": 32, "disk_free_gb": 200} for v in (8, 12, 16, 24)):
        assert not catalog.BY_KEY[catalog.plan(hw)["assess"]].get("read_only")


def test_16_gb_card_reads_language_with_the_most_faithful_reader():
    p = catalog.plan({"accel": "gpu", "vram_gb": 16, "ram_gb": 32, "disk_free_gb": 200})
    assert p["read"] == "qwen35-9b"


# ---- which AI engine the setup proposes (#308)
def computer(accel, memory, ram=32, os="windows"):
    return {"os": os, "accel": accel, "vram_gb": memory if accel == "gpu" else 0, "ram_gb": memory if accel == "apple" else ram,
            "disk_free_gb": 300}


def proposed(hw):
    return [name for name, a in catalog.engine_advice(hw).items() if a["recommended"]]


def test_magnitude_is_proposed_where_the_model_we_tested_with_it_fits():
    assert proposed(computer("gpu", 16)) == ["magnitude"]
    assert proposed(computer("apple", 24, os="mac")) == ["magnitude"]
    assert proposed(computer("gpu", 12)) == ["ollama"]
    assert proposed(computer("apple", 16, os="mac")) == ["ollama"]
    assert proposed(computer("cpu", 0, ram=16)) == ["ollama"]


def test_nothing_is_proposed_where_no_model_runs():
    advice = catalog.engine_advice(computer("cpu", 0, ram=8))
    assert [a["model"] for a in advice.values()] == [None, None, None]
    assert not any(a["recommended"] for a in advice.values())


def test_the_advice_names_the_model_its_download_and_the_expected_time():
    a = catalog.engine_advice(computer("gpu", 16), "de")["magnitude"]
    assert (a["model"], a["download_gb"], a["sec_per_page"]) == ("Qwen 4 · 35B kompakt", 25.3, 18)
    assert a["from_measured"] is True


def test_only_the_kind_of_computer_we_measured_on_counts_as_tried():
    amd = {"best_gpu": {"name": "RX 6800", "vendor": "amd"}}
    tried = {k: catalog.engine_advice(hw)["magnitude"]["tried_here"] for k, hw in {
        "linux": computer("gpu", 16, os="linux") | amd, "windows": computer("gpu", 16) | amd, "mac": computer("apple", 24, os="mac"),
        "a card typed in by hand": computer("gpu", 16, os="linux")}.items()}
    assert tried == {"linux": True, "windows": False, "mac": False, "a card typed in by hand": False}


def test_ollama_too_counts_as_tried_only_on_the_computers_we_have():
    tried = [catalog.engine_advice(hw)["ollama"]["tried_here"] for hw in (
        computer("cpu", 0, os="linux"), computer("cpu", 0), computer("apple", 24, os="mac"),
        computer("gpu", 16, os="linux") | {"best_gpu": {"name": "RTX 4080", "vendor": "nvidia"}})]
    assert tried == [True, False, False, False]


def test_strata_is_not_offered_where_it_can_never_start():
    """It starts only with 18 GB of free memory (engines.Strata) – a computer with 16 GB never has that."""
    assert catalog.engine_advice(computer("gpu", 16, ram=16))["strata"]["model"] is None
    assert catalog.engine_advice(computer("gpu", 16, ram=32))["strata"]["model"]


def test_the_time_on_a_mac_is_called_an_estimate():
    assert catalog.engine_advice(computer("apple", 24, os="mac"))["magnitude"]["from_measured"] is False


def test_a_mac_is_not_promised_the_speed_of_our_graphics_card():
    page = lambda hw: next(m["sec_per_page"] for m in catalog.recommend(hw, engine="magnitude") if m["key"] == "qwen4-35b-s")
    assert page(computer("apple", 24, os="mac")) == 30 and page(computer("gpu", 16)) == 18  # an Apple chip: about 0.6 of its speed


def test_a_full_disk_does_not_look_like_a_weak_computer():
    a = catalog.engine_advice(computer("gpu", 16) | {"disk_free_gb": 3})
    assert a["magnitude"]["recommended"] and a["ollama"]["model"]
