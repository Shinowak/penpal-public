"""The AI thinks before it assesses (#162): what reaches Ollama for each kind of request.
A probe stands in for the connection to Ollama and records every request it is sent."""
import json

import pytest

from penpal import assess, ollama

QWEN = "qwen3.8:27b-ud-q3_k_xl"
PART = {"id": "A7", "title": "Aufgabe 7", "max": 2, "task": "Warum schützen Kondome doppelt?",
        "expectations": "- verhindern eine Schwangerschaft\n- schützen vor HIV"}
TEXT = "Weil man nicht schwanger wird und kein Aids bekommt."
CHECK = {"items": [{"n": 1, "status": "full", "quote": "nicht schwanger", "note": ""},
                   {"n": 2, "status": "full", "quote": "kein Aids", "note": ""}], "extra": "", "comment": "gut"}


@pytest.fixture
def probe(monkeypatch):
    """Answers every request with the next of the given answers; records the request bodies."""
    sent, answers = [], []

    def fake_stream(path, body, timeout=900):
        sent.append(body)
        ans = answers.pop(0) if len(answers) > 1 else answers[0]
        content, reason = (ans, "stop") if isinstance(ans, (dict, list)) else ans
        yield {"message": {"thinking": "…"}, "done": False}
        if content is not None:
            yield {"message": {"content": json.dumps(content)}, "done": False}
        yield {"done": True, "done_reason": reason, "eval_count": 10}

    monkeypatch.setattr(ollama, "_stream", fake_stream)
    return sent, answers


def test_a_checklist_is_assessed_after_thinking_at_medium(probe):
    sent, answers = probe
    answers.append(CHECK)
    r = assess.assess_part(QWEN, PART, assess.Context(TEXT, "", [], "de", "du"))
    assert r["points"] == 2.0
    assert sent[0]["think"] == "medium"


OPEN = {"points": 1.5, "positives": ["beide Wirkungen"], "negatives": [], "evidence": [], "comment": "gut"}


def test_open_questions_grid_criteria_and_scored_language_are_judged_at_high(probe):
    sent, answers = probe
    answers.append(OPEN)
    assess.assess_part(QWEN, dict(PART, expectations=""), assess.Context(TEXT, "", [], "de", "du"))  # no checklist: holistic
    grid = dict(PART, levels=[(2, "alles"), (0, "nichts")])
    assess.assess_grid_criterion(QWEN, grid, "Text schreiben", assess.Context(TEXT, "", [], "de", "du"))
    answers[:] = [{"categories": [{"id": "L1", "grade": 7, "comment": "ok"}]}]
    block = {"parts": [{"id": "L1", "title": "Accuracy", "hint": "grammar"}]}
    assess.assess_language_scored(QWEN, block, TEXT, [], None, "0–10", 0, 10, "de", "du")
    assert [b["think"] for b in sent] == ["xhigh", "xhigh", "xhigh"]  # Qwen 3.8 spells "high" as xhigh


def test_the_consistency_check_between_pupils_thinks_at_medium(probe):
    sent, answers = probe
    answers.append({"flags": []})
    entries = [{"n": 1, "status": "full", "quote": "kein Aids"}, {"n": 2, "status": "missing", "quote": "kein HIV"}]
    assess.consistency(QWEN, "schützen vor HIV", entries, "de")
    assert sent[0]["think"] == "medium"


def test_reading_the_marking_scheme_and_writing_feedback_do_not_think(probe):
    sent, answers = probe
    answers.append({"tasks": [], "parts": []})
    assess.read_marking_scheme(QWEN, "A1 (2 P): Kondome …", {"blocks": [], "criteria": []}, "de")
    assert sent and all(b["think"] is False for b in sent)


def test_a_model_without_thinking_is_asked_without_it(probe):
    sent, answers = probe
    answers.append(CHECK)
    assess.assess_part("qwen3-vl:8b-instruct", PART, assess.Context(TEXT, "", [], "de", "du"))
    assess.assess_part("ein-eigenes-modell:7b", PART, assess.Context(TEXT, "", [], "de", "du"))
    assert [b["think"] for b in sent] == [False, False]


@pytest.fixture
def notes(monkeypatch):
    seen = []
    monkeypatch.setattr(ollama, "_trace", lambda ev: seen.append(ev) if ev.get("ev") == "note" else None)
    return seen


def test_thinking_that_uses_up_the_answer_room_is_asked_again_one_level_lower(probe, notes):
    sent, answers = probe
    answers[:] = [(None, "length"), CHECK]  # thought until the room ran out, no answer
    r = assess.assess_part(QWEN, PART, assess.Context(TEXT, "", [], "de", "du"))
    assert r["points"] == 2.0
    assert [b["think"] for b in sent] == ["medium", False]
    assert [n["key"] for n in notes] == ["nt_think_short"] and notes[0]["p"]["part"] == "A7"


def test_thinking_gets_more_room_for_its_answer_the_higher_the_level(probe):
    sent, answers = probe
    answers.append(OPEN)
    assess.assess_part(QWEN, PART, assess.Context(TEXT, "", [], "de", "du"))
    assess.assess_part(QWEN, dict(PART, expectations=""), assess.Context(TEXT, "", [], "de", "du"))
    medium, high = (b["options"]["num_predict"] for b in sent)
    assert 6000 <= medium < high


def test_a_second_run_out_is_reported_as_an_unreadable_answer(probe, notes):
    sent, answers = probe
    answers[:] = [(None, "length")]
    with pytest.raises(ollama.OllamaError):
        assess.assess_part(QWEN, PART, assess.Context(TEXT, "", [], "de", "du"))
    assert len(sent) == 2


def test_the_ai_protocol_shows_how_thoroughly_each_request_thinks():
    msg = [{"role": "user", "content": "x"}]
    assert ollama._call_info({"model": QWEN, "think": "xhigh", "messages": msg})["thinks"] == "high"
    assert ollama._call_info({"model": QWEN, "think": "medium", "messages": msg})["thinks"] == "medium"
    assert ollama._call_info({"model": "qwen3.5:9b-q8_0", "think": True, "messages": msg})["thinks"] == "on"
    assert ollama._call_info({"model": QWEN, "think": False, "messages": msg})["thinks"] is None


def test_the_model_penpal_installed_itself_thinks_too(probe):
    """On a colleague's computer PenPal sets Qwen 3.8 up under its own name (penpal-<key>)."""
    sent, answers = probe
    answers.append(CHECK)
    assess.assess_part("penpal-qwen38-q3", PART, assess.Context(TEXT, "", [], "de", "du"))
    assert sent[0]["think"] == "medium"


def test_a_cut_off_answer_of_a_model_that_did_not_think_is_not_blamed_on_thinking(probe, notes):
    sent, answers = probe
    answers[:] = [(None, "length")]
    with pytest.raises(ollama.OllamaError):
        assess.assess_part("ein-eigenes-modell:7b", PART, assess.Context(TEXT, "", [], "de", "du"))
    assert len(sent) == 1 and not notes


def test_gpt_oss_is_not_asked_again_with_the_same_thinking(probe, notes):
    """gpt-oss thinks at medium for 'high' too – the second try goes without thinking, not the same once more."""
    sent, answers = probe
    answers[:] = [(None, "length"), OPEN]
    assess.assess_part("gpt-oss:20b", dict(PART, expectations=""), assess.Context(TEXT, "", [], "de", "du"))
    assert [b["think"] for b in sent] == ["medium", False]


def test_high_is_asked_again_only_once(probe, notes):
    sent, answers = probe
    answers[:] = [(None, "length")]
    with pytest.raises(ollama.OllamaError):
        assess.assess_part(QWEN, dict(PART, expectations=""), assess.Context(TEXT, "", [], "de", "du"))
    assert [b["think"] for b in sent] == ["xhigh", "medium"] and len(notes) == 1


def test_the_room_for_thinking_never_exceeds_the_context_so_the_task_is_never_cut(probe):
    sent, answers = probe
    answers.append(OPEN)
    long_text = "Wort " * 6000
    assess.assess_part(QWEN, dict(PART, expectations=""), assess.Context(long_text, "", [], "de", "du"))
    b = sent[0]
    prompt_chars = sum(len(m["content"]) for m in b["messages"])
    assert b["options"]["num_predict"] + prompt_chars // 3 <= ollama.NUM_CTX
