"""Every submission has its own session (ADR 0017, #229): what happened to it, in order, and the conversation about it."""
import time

import pytest
from test_chat_answers import ask as _ask
from test_chat_answers import say, w  # noqa: F401 – w is the fixture

from penpal import library, privacy


@pytest.fixture
def two(w):  # noqa: F811
    """The world of the assistant's tests with a second pupil's work."""
    with library.editing(w.aid) as a:
        w.other = next(s["id"] for s in library.get_class(w.cid)["students"] if s["id"] != w.sid)
        library.submission(a, w.other).update(transcript="Anderer Text", assessment={"created": 1, "parts": {"A1": {"points": 3}}})
    w.sub = lambda sid: library.get_assignment(w.aid)["submissions"][sid]
    w.events = lambda sid: [e["k"] for e in w.api.session_events(w.aid, sid)]
    return w


def ask(w, monkeypatch, sid, text, *rounds):  # noqa: F811
    send = w.api.chat_send
    w.api.chat_send = lambda aid, t: send(aid, t, "assess", sid)
    try:
        return _ask(w, monkeypatch, *rounds, text=text)
    finally:
        w.api.chat_send = send


def _sent(requests) -> str:
    return str([m["content"] for r in requests for m in r["messages"]])


def test_what_is_said_about_one_pupil_is_not_sent_with_the_next(two, monkeypatch):
    ask(two, monkeypatch, two.sid, "Hatte eine Grippe", [say("Verstanden, Kamillentee.")])
    sent, events = ask(two, monkeypatch, two.other, "Und hier?", [say("Gut.")])
    assert "Grippe" not in _sent(sent) and "Kamillentee" not in _sent(sent)
    assert {e["sid"] for e in events if e["type"] == "chat"} == {two.other}
    sent, _ = ask(two, monkeypatch, "", "Allgemein?", [say("Ja.")])
    assert "Grippe" not in _sent(sent) and "Und hier" not in _sent(sent)
    assert [m["content"] for m in two.api.chat_history(two.aid, two.sid)] == ["Hatte eine Grippe", "Verstanden, Kamillentee."]
    assert [m["content"] for m in two.api.chat_history(two.aid)] == ["Allgemein?", "Ja."]
    assert "session" not in two.api.get_assignment(two.aid)["submissions"][two.sid]


def test_the_ai_knows_which_submission_is_open_and_what_happened_to_it(two, monkeypatch):
    two.api.update_assessment(two.aid, two.sid, {"parts": {"A1": {"points": 8}}})
    sent, _ = ask(two, monkeypatch, two.sid, "Was war hier?", [say("Punkte geändert.")])
    assert f"OPEN SUBMISSION: {two.pseudo}" in _sent(sent) and "changed (A1; points; 6 → 8" in _sent(sent)
    assert "Zyxa" not in _sent(sent)


def test_the_session_lists_what_happened_in_order(two):
    two.api.save_transcript(two.aid, two.sid, "Text, korrigiert", False)
    two.api.save_transcript(two.aid, two.sid, "Text, korrigiert!", True)
    two.api.update_assessment(two.aid, two.sid, {"parts": {"A1": {"points": 7}}})
    two.api.update_assessment(two.aid, two.sid, {"parts": {"A1": {"points": 9}}})       # typed on: one event
    two.api.update_assessment(two.aid, two.sid, {"confirmed": True})
    before = two.events(two.sid)
    assert before[-4:] == ["text", "checked", "changed", "confirmed"]
    [change] = [e for e in two.api.session_events(two.aid, two.sid) if e["k"] == "changed"]
    assert (change["task"], change["from"], change["to"]) == ("A1", 6, 9)
    with library.editing(two.aid) as a:                                                  # assessed again
        a["submissions"][two.sid]["assessment"] = {"created": time.time(), "model": "m", "parts": {"A1": {"points": 5}}}
    assert two.events(two.sid)[:len(before)] == before and two.events(two.sid)[len(before)] == "assessed"


def test_the_answer_lands_in_its_session_also_when_the_submission_went_to_the_bin(two, monkeypatch):
    def stream():
        two.api.delete_page(two.aid, two.pid)
        yield say("Zu spät?")
    ask(two, monkeypatch, two.sid, "Frage", stream())
    assert two.api.chat_history(two.aid, two.sid) == [] and two.events(two.sid) == []    # nothing foreign for the next work
    two.api.restore_trash(two.aid, library.get_assignment(two.aid)["trash"][0]["id"])
    assert [m["content"] for m in two.api.chat_history(two.aid, two.sid)] == ["Frage", "Zu spät?"]


def test_a_proposal_from_a_session_is_applied_and_undone(two, monkeypatch):
    call = ("tools", [{"function": {"name": "change_points", "arguments": {"pupil": two.pseudo, "task": "A1", "points": 9}}}])
    ask(two, monkeypatch, two.sid, "Mehr Punkte", [call], [say("Vorgeschlagen.")])
    [card] = two.api.chat_history(two.aid, two.sid)[-1]["changes"]
    assert two.api.chat_apply(two.aid, card["id"])["ok"] and two.sub(two.sid)["assessment"]["parts"]["A1"]["points"] == 9
    assert two.api.chat_undo(two.aid, card["id"])["ok"] and two.sub(two.sid)["assessment"]["parts"]["A1"]["points"] == 6


def test_an_older_library_starts_with_an_empty_session_and_keeps_its_conversation(two):
    with library.editing(two.aid) as a:
        a["chat"] = [{"role": "user", "content": "von früher"}]
        a["submissions"][two.sid].pop("session")
    assert two.events(two.sid) == [] and two.api.chat_history(two.aid)[0]["content"] == "von früher"
    two.api.update_assessment(two.aid, two.sid, {"confirmed": True})
    assert two.events(two.sid) == ["confirmed"]


def test_hidden_names_stay_hidden_in_a_session(two, monkeypatch):
    ask(two, monkeypatch, two.sid, "Wie steht Zyxa?", [say(f"{two.pseudo} steht gut.")])
    assert "Zyxa" in str(two.api.chat_history(two.aid, two.sid))
    two.api.set_pin("1234")
    two.api._session.lock()
    assert "Zyxa" not in str(two.api.chat_history(two.aid, two.sid)) and privacy.MASK in str(two.api.chat_history(two.aid, two.sid))
