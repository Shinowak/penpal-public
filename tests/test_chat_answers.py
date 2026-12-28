"""One question to the assistant, from the window's call to what is stored and shown (#243): every answer arrives whole,
or it is said why not. Invented names."""
import time

import pytest

from penpal import config, library, ollama, privacy

FIRST, LAST = "Zyxa", "Quorbel"


@pytest.fixture
def w(sandbox, tmp_path, monkeypatch):
    from PIL import Image
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", [f"{FIRST} {LAST}", "Brimo Talvek"])
    ids = [s["id"] for s in c["students"]]
    tpl = {"teacher_focus": "streng", "language": {"mark_errors": False}, "blocks": [
        {"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [
            {"id": x, "title": f"Aufgabe {x[1]}", "max": 10, "task": "Erkläre.", "expectations": "- Grund"} for x in ("A1", "A2")]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    img = tmp_path / "p.jpg"
    Image.new("RGB", (300, 400), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    page.update(student_id=ids[0], text="Text", status="read", lines=[{"text": "Text", "box": [0, .1, 1, .2]}])
    library.submission(a, ids[0]).update(pages=[page["id"]], transcript="Text", assessment={
        "parts": {x: {"points": 6, "ai_points": 6, "comment": "alt", "ai_comment": "alt"} for x in ("A1", "A2")}})
    library.save_assignment(a)
    config.update(model="fake", setup_done=True)
    monkeypatch.setattr(ollama, "start", lambda *a, **k: None)
    api = Api()
    api._session.until = 1e12  # names visible
    pseudo = privacy.label(privacy.pseudonyms(c)[ids[0]])
    return type("W", (), {"api": api, "aid": a["id"], "cid": c["id"], "sid": ids[0], "pid": page["id"], "pseudo": pseudo,
                          "last": lambda s: library.get_assignment(a["id"])["chat"][-1]})()


def ask(w, monkeypatch, *rounds, text="Frage"):
    """One question; rounds: what the stand-in AI does in each request. → (requests to the AI, events to the window)"""
    sent, events, rounds = [], [], list(rounds)

    def stream(model, messages, tools=None, cancel=None):
        sent.append({"messages": [dict(m) for m in messages], "tools": tools})
        for piece in rounds.pop(0):
            if isinstance(piece, Exception):
                raise piece
            yield piece
    monkeypatch.setattr(ollama, "stream_chat", stream)
    w.api._emit = events.append
    assert w.api.chat_send(w.aid, text)
    end = time.time() + 5
    while w.api._chatting and time.time() < end:
        time.sleep(0.01)
    assert not w.api._chatting
    return sent, events


def say(text):
    return ("text", text)


def call(name, **args):
    return ("tools", [{"function": {"name": name, "arguments": args}}])


def live(events):
    return "".join(e["text"] for e in events if e.get("state") == "delta")


def test_an_engine_that_does_not_start_is_said_in_the_conversation(w, monkeypatch):
    def broken(*a, **k):
        raise ollama.OllamaError("err_start", "no answer within 60 s")
    monkeypatch.setattr(ollama, "start", broken)
    _, events = ask(w, monkeypatch)
    assert (events[-1]["state"], events[-1]["key"]) == ("error", "err_start")
    assert w.last()["error"]["key"] == "err_start"


def test_what_is_written_before_a_look_up_stays_as_it_was_shown(w, monkeypatch):
    _, events = ask(w, monkeypatch, [say("In A1 fehlt die Quelle."), call("overview")], [say("Die Klasse liegt darüber.")])
    assert w.last()["content"] == live(events) == "In A1 fehlt die Quelle.\nDie Klasse liegt darüber."


def test_after_the_last_look_up_the_assistant_must_answer(w, monkeypatch):
    sent, events = ask(w, monkeypatch, *[[call("overview")]] * 4, [say("Im Schnitt 6 Punkte.")])
    assert w.last()["content"] == "Im Schnitt 6 Punkte."
    assert [bool(s["tools"]) for s in sent] == [True] * 4 + [False]
    assert "no more look-ups" in sent[-1]["messages"][-1]["content"].lower()
    assert events[-1]["limited"] and w.last()["limited"]                                  # said under the answer (#231)


@pytest.mark.parametrize("rounds", [[[]], [[say(" \n")]], [[call("overview")]] * 5], ids=["nothing", "blank", "only look-ups"])
def test_an_empty_answer_is_said_as_an_error(w, monkeypatch, rounds):
    _, events = ask(w, monkeypatch, *rounds)
    assert (events[-1]["state"], events[-1]["key"]) == ("error", "err_chat_empty")
    assert w.last()["error"]["key"] == "err_chat_empty"
    assert len(w.last()["tools"]) == len([e for e in events if e["state"] == "tool"])   # the look-ups stay listed


def test_a_proposal_without_words_is_an_answer(w, monkeypatch):
    ask(w, monkeypatch, [call("change_points", pupil=w.pseudo, task="A1", points=4, reason="r")], [])
    assert "error" not in w.last() and w.last()["changes"][0]["after"] == 4


def test_an_answer_that_breaks_off_keeps_what_was_shown(w, monkeypatch):
    _, events = ask(w, monkeypatch, [say("In A1 fehlt die Quelle."), call("overview")],
                    [say("Die Klasse "), ollama.OllamaError("err_ollama", "gone")])
    assert w.last()["error"]["key"] == "err_ollama"
    assert w.last()["content"] == live(events).strip() == "In A1 fehlt die Quelle.\nDie Klasse"
    assert [t["name"] for t in w.last()["tools"]] == ["overview"]


# ------------------------------------------------------------------ anonymous marking: #01 both ways, no names

@pytest.fixture(params=["names visible elsewhere", "names hidden"])
def anonymous(w, request):
    a = w.api.set_anonymous(w.aid, True)
    if request.param == "names hidden":
        w.api._session.until = 0
    return f"#{a['anon_numbers'][w.sid]:02d}"  # as the list of pupils shows it


def test_anonymous_marking_the_assistant_speaks_of_the_number(w, monkeypatch, anonymous):
    with library.editing(w.aid) as a:   # a conversation from before
        a["chat"] = [{"role": "user", "content": f"Wie steht {FIRST}?", "at": 1}, {"role": "assistant", "content": f"{w.pseudo}: gut.", "at": 2}]
    _, events = ask(w, monkeypatch, [say(f"{w.pseudo[:2]}"), say(f"{w.pseudo[2:]} hat zwei Gründe."), call("pupil_work", pupil=w.pseudo),
                                     ], [call("change_comment", pupil=w.pseudo, task="A1", comment=f"{w.pseudo} nennt zwei.")], [say("Bitte ansehen.")])
    assert live(events).startswith(f"{anonymous} hat zwei Gründe.")
    history = w.api.chat_history(w.aid)
    assert history[1]["content"] == f"{anonymous}: gut."
    for shown in (events, history):
        s = str(shown)
        assert FIRST not in s and LAST not in s and w.pseudo not in s
    assert history[-1]["tools"][0]["args"]["pupil"] == anonymous
    assert history[-1]["changes"][0]["sid"] == w.sid and w.last()["changes"][0]["after"] == f"{FIRST} {LAST} nennt zwei."


def test_the_number_in_a_question_means_that_pupil(w, monkeypatch, anonymous):
    sent, _ = ask(w, monkeypatch, [say("Gut.")], text=f"Warum hat {anonymous} in Aufgabe #9 nur 6 Punkte?")
    assert sent[0]["messages"][-1]["content"] == f"Warum hat {w.pseudo} in Aufgabe #9 nur 6 Punkte?"
    assert w.api.chat_history(w.aid)[0]["content"] == f"Warum hat {anonymous} in Aufgabe #9 nur 6 Punkte?"


# ------------------------------------------------------------------ proposals

@pytest.mark.parametrize("tasks, on_card", [(["a1"], ["A1"]), ("A1", ["A1"]), ("A1, a2", ["A1", "A2"]), (["A1", "a1"], ["A1"]),
                                            ([], []), (None, [])])
def test_assess_again_names_the_tasks_as_they_are_called(w, monkeypatch, tasks, on_card):
    ask(w, monkeypatch, [call("assess_again", pupil=w.pseudo, tasks=tasks)], [say("Bitte ansehen.")])
    assert [c["tasks"] for c in w.last()["changes"]] == [on_card]


@pytest.mark.parametrize("tasks", [["Aufgabe 7"], "alle", ["A1", "A7"], [1]])
def test_assess_again_for_a_task_that_does_not_exist_shows_no_card(w, monkeypatch, tasks):
    sent, _ = ask(w, monkeypatch, [call("assess_again", pupil=w.pseudo, tasks=tasks)], [say("Welche Aufgabe?")])
    assert w.last()["changes"] == []
    assert "A1, A2" in sent[1]["messages"][-1]["content"]   # the assistant learns what the tasks are called


# ------------------------------------------------------------------ looking at photos

def test_all_pages_of_a_work_are_looked_at(w, monkeypatch):
    """The AI that sees gets 4 photos at a time; of six pages the last two used to be left out without a word."""
    with library.editing(w.aid) as a:
        src = library.page_path(a, w.pid)
        for _ in range(5):
            library.add_page(a, src, src.read_bytes()).update(student_id=w.sid, text="x", lines=[{"text": "x", "box": [0, .5, 1, .6]}])
    asked = []

    def look(model, messages, **k):
        asked.append(messages[0])
        return ("Nichts gezeichnet.", "Eine Karte.")[len(asked) - 1], {}
    monkeypatch.setattr(ollama, "chat", look)
    sent, _ = ask(w, monkeypatch, [call("look_at_photo", pupil=w.pseudo, question="Gibt es eine Zeichnung?")], [say("Ja, auf Seite 5.")])
    assert [len(m["images"]) for m in asked] == [4, 2]
    assert "pages 5–6 of 6" in asked[1]["content"]
    assert sent[1]["messages"][-1]["content"] == "Pages 1–4 of 6: Nichts gezeichnet.\nPages 5–6 of 6: Eine Karte."
