"""The assistant proposes every step of the assessment, the teacher applies it (#232, ADR 0010). Invented names."""
import pytest

from penpal import chat, library, ollama, privacy, proposals, session

LINES = [{"text": "Zyxa schreibt vom Bau", "box": [0, 0.1, 1, 0.14]}, {"text": "der grosen Pyramiden", "box": [0, 0.15, 1, 0.19]}]


@pytest.fixture
def w(sandbox, monkeypatch):
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", ["Zyxa Quorbel", "Brimo Talvek", "Cemo Lind"])
    ids = [s["id"] for s in c["students"]]
    tpl = {"teacher_focus": "streng", "blocks": [{"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"},
                                                  "parts": [{"id": "A1", "title": "", "max": 10, "expectations": ""}]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    a["pages"] = [{"id": f"p{i}", "file": f"p{i}.jpg", "original": f"p{i}.jpg", "status": "read", "order": i, "student_id": sid, "text": text, "lines": lines}
                  for i, (sid, text, lines) in enumerate([(ids[0], "\n".join(x["text"] for x in LINES), LINES), (ids[1], "Hallo", [{"text": "Hallo", "box": [0, 0, 1, 1]}]),
                                                          (None, "Lose Seite", [{"text": "Lose Seite", "box": [0, 0, 1, 1]}])])]
    for i in (0, 1):
        library.submission(a, ids[i]).update(pages=[f"p{i}"], transcript=a["pages"][i]["text"], transcript_status="auto")
    library.save_assignment(a)
    api = Api()
    api._session.until = 1e12
    jobs = []
    monkeypatch.setattr(api._runner, "submit", lambda kind, label, fn, *args, **kw: jobs.append((fn.__name__, args)) or "t1")
    x = type("W", (), {"api": api, "aid": a["id"], "ids": ids, "jobs": jobs, "cid": c["id"]})()
    x.a = lambda: library.get_assignment(x.aid)

    def ask(name, **args):
        a, cls = x.a(), library.get_class(x.cid)
        r = proposals.propose(name, args, a, cls, lambda who: chat.find_pupil({"pupil": who}, cls, True))
        if isinstance(r, str):
            return r
        with library.editing(x.aid) as now:
            session.say(now, "", {"role": "assistant", "content": "", "changes": [{"id": "c1", "status": "open", "reason": "r"} | r[0]]})
        return r[0]
    x.ask = ask
    x.apply = lambda **shown: x.api.chat_apply(x.aid, "c1", {"confirmed": False, "edits": []} | shown)
    x.sub = lambda i: x.a()["submissions"][ids[i]]
    return x


def test_a_passage_is_corrected_only_with_apply_and_comes_back(w):
    w.ask("correct_text", pupil="Zyxa", old="grosen", new="großen")
    assert "grosen" in w.sub(0)["transcript"]
    assert w.apply()["ok"] and w.sub(0)["transcript"].endswith("der großen Pyramiden") and w.a()["pages"][0]["lines"][1]["text"] == "der großen Pyramiden"
    assert w.api.chat_undo(w.aid, "c1")["ok"] and w.sub(0)["transcript"].endswith("der grosen Pyramiden")


def test_a_typed_text_is_corrected_as_a_whole(w):
    w.api.save_transcript(w.aid, w.ids[1], "Eigner Text", True)
    w.ask("correct_text", pupil="Brimo", old="Eigner", new="Eigener")
    assert w.apply()["ok"] and (w.sub(1)["transcript"], w.sub(1)["transcript_status"]) == ("Eigener Text", "checked")


@pytest.mark.parametrize("old, why", [("r", "times"), ("Sphinx", "not in the text"), ("Bau\nder", "within one line"), ("", "exact passage")])
def test_no_card_for_a_passage_that_is_not_there_exactly_once(w, old, why):
    assert why in w.ask("correct_text", pupil="Zyxa", old=old, new="x")


def test_a_passage_changed_meanwhile_is_left_alone(w):
    w.ask("correct_text", pupil="Zyxa", old="grosen", new="großen")
    w.api.save_lines(w.aid, "p0", [LINES[0], {"text": "der alten Pyramiden", "box": LINES[1]["box"]}])
    assert w.apply()["key"] == "ch_stale" and "alten" in w.sub(0)["transcript"]


def test_a_page_is_given_to_another_pupil_and_back(w):
    w.ask("give_page", page=1, to_pupil="Brimo")                                       # one without a pupil
    assert w.a()["pages"][2]["student_id"] is None
    assert w.apply()["ok"] and w.a()["pages"][2]["student_id"] == w.ids[1] and "Lose Seite" in w.sub(1)["transcript"]
    assert w.api.chat_undo(w.aid, "c1")["ok"] and w.a()["pages"][2]["student_id"] is None and w.sub(1)["transcript"] == "Hallo"


def test_the_page_or_the_pupil_is_gone_or_the_page_moved(w):
    w.ask("give_page", from_pupil="Zyxa", page=1, to_pupil="Brimo")
    w.api.assign_page(w.aid, "p0", w.ids[2])
    assert w.apply()["key"] == "ch_stale"
    w.api.delete_page(w.aid, "p0")
    assert w.apply()["key"] == "ch_page_gone"
    assert "No such page" in w.ask("read_page_again", pupil="Brimo", page=5)


def test_reading_again_does_what_the_window_does_and_warns_of_a_checked_text(w):
    w.ask("read_page_again", pupil="Zyxa", page=1)
    assert not w.jobs
    w.api.set_checked(w.aid, w.ids[0], True)
    w.jobs.clear()
    assert w.apply()["key"] == "ch_card_old" and not w.jobs
    assert w.apply(checked=True)["ok"] and w.jobs[-1][0] == "transcribe_pages" and w.jobs[-1][1][1] == ["p0"]
    assert w.apply(checked=True)["key"] == "ch_not_open" and len(w.jobs) == 1


def test_a_confirmed_work_is_warned_of_first(w):
    w.ask("correct_text", pupil="Zyxa", old="grosen", new="großen")
    with library.editing(w.aid) as a:
        a["submissions"][w.ids[0]].update(assessment={"parts": {}}, confirmed=True)
    assert w.apply()["key"] == "ch_card_old" and w.apply(confirmed=True)["ok"]


def test_the_class_is_assessed_read_and_compared(w, monkeypatch):
    assert w.ask("assess_class")["n"] == 2 and w.apply()["ok"]
    assert w.jobs[-1][0] == "assess_students" and w.jobs[-1][1][1] == w.ids[:2]
    assert "At least two" in w.ask("check_consistency")
    with library.editing(w.aid) as a:
        for i in (0, 1):
            a["submissions"][w.ids[i]]["assessment"] = {"parts": {}}
        a["chat"] = []
    assert "Nothing to assess" in w.ask("assess_class")
    w.ask("check_consistency")
    monkeypatch.setattr(w.api, "busy_assessing", lambda aid, sid: True)
    assert w.apply()["key"] == "ch_busy_class"
    monkeypatch.undo()


def test_without_guidance_no_assessment_is_proposed(w):
    with library.editing(w.aid) as a:
        a["template"]["teacher_focus"] = ""
    assert "guidance" in w.ask("assess_class")


def test_nothing_final_can_be_proposed():
    names = {x["function"]["name"] for x in chat.TOOLS}
    assert proposals.NAMES and set(proposals.NAMES) <= names
    assert not [n for n in names if any(x in n for x in ("confirm", "delete", "export", "setting", "output"))]


def test_the_card_comes_from_the_conversation_with_names_only_for_the_teacher(w, monkeypatch):
    import threading
    monkeypatch.setattr(threading, "Thread", lambda target, daemon=None: type("T", (), {"start": lambda self: target()})())
    monkeypatch.setattr(ollama, "start", lambda *a: None)
    from penpal import config
    config.update(model="fake")
    me = privacy.label(privacy.pseudonyms(library.get_class(w.cid))[w.ids[0]])
    rounds = [[("tools", [{"function": {"name": "correct_text", "arguments": {"pupil": me, "old": "grosen", "new": "großen", "reason": "Foto"}}}])],
              [("text", f"Vorschlag für {me}.")]]
    sent = []
    monkeypatch.setattr(ollama, "stream_chat", lambda m, messages, **kw: sent.append(str(messages)) or iter(rounds[len(sent) - 1]))
    w.api.chat_send(w.aid, "Lies noch einmal", "texts", w.ids[0])
    card = w.api.chat_history(w.aid, w.ids[0])[-1]["changes"][0]
    assert (card["kind"], card["before"], card["after"], card["status"], card["reason"]) == ("text", "grosen", "großen", "open", "Foto")
    assert "Quorbel" not in str(sent) and "grosen" in w.sub(0)["transcript"]
    rounds += [[("text", "Ja.")]]
    w.api.chat_send(w.aid, "Und?", "texts", w.ids[0])
    assert f"YOUR PROPOSAL {me} text „grosen“ → „großen“: not decided yet" in sent[-1]
