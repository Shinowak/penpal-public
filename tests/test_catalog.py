"""Model recommendation: never a model that failed our test, and realistic speeds."""
import re
from pathlib import Path

import pytest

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
    assert proposed(computer("apple", 16, os="mac")) == ["ollama"]
    assert proposed(computer("cpu", 0, ram=16)) == ["ollama"]


@pytest.mark.parametrize("vram, ram, engine", [(8, 16, "magnitude"), (7.8, 15.4, "magnitude"), (12, 32, "magnitude"),
                                              (6, 32, "ollama"), (8, 12, "ollama")])
def test_magnitude_is_proposed_from_8_gb_of_graphics_memory_with_16_gb_of_ram(vram, ram, engine):
    """It spreads Qwen 4 over the card, RAM and disk: measured with 8 GB; with 6 GB it did not start (#322)."""
    assert proposed(computer("gpu", vram, ram=ram)) == [engine]


def test_a_spread_model_names_its_own_measured_time_and_reason():
    a = catalog.engine_advice(computer("gpu", 8, ram=16), "de")["magnitude"]
    assert (a["model"], a["sec_per_page"], a["from_measured"], a["spread"]) == ("Qwen 4 · 35B kompakt", 31, True, True)
    assert catalog.engine_advice(computer("gpu", 16))["magnitude"]["spread"] is False
    assert "pl_assess_spread" in [r["key"] for r in catalog.plan(computer("gpu", 8, ram=16), "magnitude")["reasons"]["assess"]]


def test_nothing_is_proposed_where_no_model_runs():
    advice = catalog.engine_advice(computer("cpu", 0, ram=4))
    assert [a["model"] for a in advice.values()] == [None, None, None]
    assert not any(a["recommended"] for a in advice.values())


# ---- small models for computers with 8 GB (#315)
@pytest.mark.parametrize("hw", [computer("cpu", 0, ram=8), computer("cpu", 0, ram=7.7), computer("apple", 8, os="mac")])
def test_a_computer_with_8_gb_gets_a_small_model_and_the_teacher_reads_what_it_cannot_do(hw):
    p = catalog.plan(hw, "ollama")
    assert catalog.BY_KEY[p["assess"]]["small"]
    assert "pl_small" in [r["key"] for r in p["reasons"]["assess"]]


@pytest.mark.parametrize("hw", [computer("cpu", 0, ram=16), computer("gpu", 8, ram=16), computer("gpu", 16), computer("apple", 16, os="mac")])
def test_a_small_model_is_never_proposed_where_a_full_one_runs(hw):
    p = catalog.plan(hw, "ollama")
    assert not catalog.BY_KEY[p["assess"]].get("small")
    assert "pl_small" not in [r["key"] for r in p["reasons"]["assess"]]


def test_a_small_graphics_card_gets_the_better_one_of_the_small_models():
    assert catalog.plan(computer("gpu", 6, ram=16), "ollama")["assess"] == "qwen35-4b-s"


def test_a_slow_strong_model_goes_before_a_fast_small_one_when_a_page_stays_within_three_minutes():
    p = catalog.plan(computer("gpu", 6, ram=64), "ollama")
    assert not catalog.BY_KEY[p["assess"]].get("small")


def test_with_8_gb_the_teacher_can_choose_between_the_small_models_and_the_one_that_leaves_more_memory_is_proposed():
    hw = computer("cpu", 0, ram=8)
    runs = {m["key"]: m["need_gb"] for m in catalog.recommend(hw, engine="ollama") if m["fit"] != "no" and m.get("small")}
    assert set(runs) == {"qwen35-2b", "qwen35-4b-s"}
    assert catalog.plan(hw, "ollama")["assess"] == min(runs, key=runs.get)


@pytest.mark.parametrize("ram", [8, 16])
def test_a_graphics_card_of_an_unknown_kind_counts_as_none(ram):
    """hardware.detect says "gpu-maybe" for e.g. an Intel Arc card."""
    maybe = {**computer("cpu", 0, ram=ram), "accel": "gpu-maybe", "vram_gb": 4}
    assert catalog.plan(maybe, "ollama")["assess"] == catalog.plan(computer("cpu", 0, ram=ram), "ollama")["assess"]


def test_the_limits_fit_the_computer():
    """Hours for a class set and closing other programs: only where the processor works, not with a small graphics card."""
    said = {name: [r["key"] for r in catalog.plan(hw, "ollama")["reasons"]["assess"]] for name, hw in
            {"laptop": computer("cpu", 0, ram=8), "mac": computer("apple", 8, os="mac"), "card": computer("gpu", 6, ram=16)}.items()}
    assert {k: ("pl_small" in v, "pl_small_slow" in v) for k, v in said.items()} == {"laptop": (True, True), "mac": (True, False), "card": (True, False)}


def test_a_small_model_partly_on_the_processor_counts_as_slow():
    """The setup advises the Handschrift-Turbo only where the AI is slow."""
    m = next(m for m in catalog.recommend(computer("gpu", 4, ram=8), engine="ollama") if m["key"] == "qwen35-2b")
    assert (m["fit"], m["sec_per_page"]) == ("slow", 210)


def test_every_reason_has_its_text_in_both_languages():
    texts = (Path(__file__).parents[1] / "web" / "i18n-app.js").read_text(encoding="utf-8")
    for hw in (computer("cpu", 0, ram=8), computer("apple", 8, os="mac"), computer("gpu", 6, ram=16), computer("gpu", 16)):
        for r in (r for job in catalog.plan(hw, "ollama")["reasons"].values() for r in job):
            assert len(re.findall(rf"\b{re.sub('_(apple|ram)$', '', r['key'])}: ", texts)) == 2, r["key"]


def test_no_question_mark_stands_for_a_value_that_was_not_measured():
    reasons = catalog.plan(computer("cpu", 0, ram=8), "ollama")["reasons"]
    assert "?" not in [v for job in reasons.values() for r in job for v in r["vars"].values()]


def test_the_teacher_is_asked_to_close_other_programs_where_the_memory_is_tight():
    tight = lambda hw: {m["key"]: m["tight"] for m in catalog.recommend(hw, engine="ollama") if m.get("small") and m["fit"] != "no"}
    assert tight(computer("cpu", 0, ram=8)) == {"qwen35-2b": True, "qwen35-4b-s": True}
    assert tight(computer("apple", 8, os="mac")) == {"qwen35-2b": False, "qwen35-4b-s": True}
    assert not any(tight(computer("cpu", 0, ram=16)).values())


def test_a_small_model_assesses_without_thinking():
    """The 2B thought to the very end of its room (18 000 tokens) about one task: more than an hour on a laptop."""
    small = [m for m in catalog.MODELS if m.get("small")]
    assert small and not any(catalog.think_value(m["pull"], level) for m in small for level in ("medium", "high"))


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
