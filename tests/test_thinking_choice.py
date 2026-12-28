"""The teacher chooses how much the AI thinks before it assesses, and sees the time of each choice (#217)."""
import pytest
from PIL import Image

from penpal import assess, config, library, ollama, plan

CHECK = "• Zellkern steuert die Zelle\n• Membran schützt die Zelle"
QWEN = "qwen3.8:27b-ud-q3_k_xl"


def _part(expectations="", **more):
    return {"id": "A1", "title": "", "max": 4, "task": "Erkläre", "expectations": expectations, **more}


@pytest.fixture
def asked(sandbox, monkeypatch):
    seen = []

    def chat_json(model, messages, schema=None, think=None, **kw):
        seen.append(think)
        return {"errors": [], "items": [{"n": n, "status": "full", "quote": "", "note": ""} for n in (1, 2)], "positives": ["g"],
                "negatives": [], "evidence": [], "comment": "c", "points": 3}
    monkeypatch.setattr(ollama, "chat_json", chat_json)

    def ask(level, part):
        seen.clear()
        if level:
            config.update(assess_thinking=level)
        assess.assess_part("m", part, assess.Context("Text", "", [], "de", "du"))
        return seen[0]
    return ask


@pytest.mark.parametrize("level, open_task, checklist", [
    (None, "high", "medium"), ("auto", "high", "medium"), ("medium", "medium", "medium"), ("none", None, None), ("high", "high", "high")])
def test_the_choice_decides_how_long_a_task_is_thought_about(asked, level, open_task, checklist):
    assert asked(level, _part()) == open_task
    assert asked(level, _part(CHECK)) == checklist


@pytest.mark.parametrize("level", ["none", "medium", "auto", "high"])
def test_a_task_marked_thorough_keeps_thinking_long(asked, level):
    assert asked(level, _part(CHECK, thorough=True)) == "high"


@pytest.mark.parametrize("level", ["none", "medium", "auto", "high"])
def test_a_thorough_task_with_a_single_expectation_thinks_long_too(asked, work, level):
    part = _part("• Zellkern", thorough=True)
    assert asked(level, part) == "high"
    assert [r.think for r in plan.requests({"language": {"mark_errors": False}, "blocks": [{"kind": "parts", "parts": [part]}]}, {})] == ["high", None]


def test_an_unknown_choice_counts_as_automatic(asked):
    assert asked("sehr viel", _part()) == "high"


@pytest.fixture
def work(sandbox, tmp_path):
    from penpal.app import Api
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Eins"])
    tpl = {"language": {"mark_errors": False}, "blocks": [{"id": "b", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [
        _part(), _part(CHECK, id="A2"), _part(CHECK, id="A3", thorough=True)]}]}
    a, sid = library.create_assignment(c["id"], "KA", "", tpl), c["students"][0]["id"]
    img = tmp_path / "p.png"
    Image.new("RGB", (60, 60), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    page.update(student_id=sid, text="eins zwei", status="read")
    library.submission(a, sid).update(pages=[page["id"]], transcript="eins zwei")
    library.save_assignment(a)

    def forecast(**settings):
        config.update(**{"model": QWEN, "assess_step_secs": {QWEN: 10}, **settings})
        got = Api().get_assignment(a["id"])
        return got["assess_thinking"], got["assess_secs"][sid], sid
    return forecast


def test_every_choice_comes_with_its_time(work):
    t, _, sid = work()
    # open, checklist, thorough, summary; a step at medium takes 10 s, at high 2.5 times, without thinking half of it
    assert {k: v[sid]["new"] for k, v in t["secs"].items()} == {"none": 5 + 5 + 25 + 10, "medium": 10 + 10 + 25 + 10, "auto": 25 + 10 + 25 + 10, "high": 25 * 3 + 10}
    assert t["level"] == "auto" and t["measured"]


def test_the_time_to_assess_is_the_one_of_the_choice(work):
    t, secs, sid = work(assess_thinking="medium")
    assert t["level"] == "medium" and secs == t["secs"]["medium"][sid]


def test_before_the_first_measurement_the_time_is_marked_as_rough(work):
    assert not work(assess_step_secs={})[0]["measured"]


def test_a_model_that_cannot_think_offers_no_choice(work):
    assert work(model="ein-eigenes-modell:7b")[0] is None


def test_a_model_that_thinks_no_longer_at_high_does_not_offer_it(work):
    t, _, sid = work(model="gpt-oss:20b", assess_step_secs={"gpt-oss:20b": 10})  # thinks at medium for high, too
    assert list(t["secs"]) == ["none", "medium"] and t["level"] == "medium"
    assert t["secs"]["medium"][sid]["new"] == 40


def test_the_choice_can_be_made_in_the_window(work):
    from penpal.app import Api
    assert Api().set_setting("assess_thinking", "medium")["assess_thinking"] == "medium"
    assert plan.think("open") == "medium"


def test_quick_marking_shows_the_choice_with_the_time_for_one_work_before_it_starts(sandbox):
    """Nothing is read yet: no pupils, no tasks – the time is for one work, from the subject's own template (#219)."""
    from penpal.app import Api
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Eins"])
    config.update(model=QWEN, assess_step_secs={QWEN: 10}, assess_thinking="medium")
    t = Api().thinking_for_new(c["id"])
    assert t["level"] == "medium" and t["measured"] and list(t["secs"]) == ["none", "medium", "auto", "high"]
    assert 0 < t["secs"]["none"] < t["secs"]["medium"] <= t["secs"]["auto"] <= t["secs"]["high"]
    assert not library.class_assignments(c["id"])  # asking for the time creates nothing


def test_quick_marking_offers_no_choice_for_a_model_that_cannot_think(sandbox):
    from penpal.app import Api
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Eins"])
    config.update(model="ein-eigenes-modell:7b")
    assert Api().thinking_for_new(c["id"]) is None


def test_quick_marking_counts_on_the_expectations_it_drafts_itself(sandbox):
    """Without a scheme it drafts several expectations per task first – automatic then thinks at medium, not long (#219)."""
    from penpal.app import Api
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Eins"])
    config.update(model=QWEN, assess_step_secs={QWEN: 10})
    secs = Api().thinking_for_new(c["id"])["secs"]
    assert secs["auto"] == secs["medium"] < secs["high"]
