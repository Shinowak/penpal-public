"""'Ganze Klasse neu lesen' (#214): all handwriting is read once more, and what the teacher checked or typed in stays."""
import pytest
from PIL import Image

from penpal import library

OPEN, CHECKED, CONFIRMED, TYPED_IN, FILE = range(5)


@pytest.fixture
def klasse(sandbox, tmp_path, monkeypatch):
    """Five pupils, one page each: text not checked, checked, assessment confirmed, whole text typed in by the teacher,
    handed in as a typed file. The AI now reads 'neu' everywhere."""
    from penpal import ollama, pipeline, transcribe
    from penpal.app import Api
    c = library.create_class("S5", "history", "S5", "es-s4-6", ["Anna Berg", "Ben Kurz", "Cem Lind", "Dana Moor", "Emil Nau"])
    a = library.create_assignment(c["id"], "Klima", "", {"blocks": []})
    img = tmp_path / "p.jpg"
    Image.new("RGB", (300, 400), "white").save(img)
    ids = [s["id"] for s in c["students"]]
    for k, sid in enumerate(ids):
        page = library.add_page(a, img, img.read_bytes())
        page.update(student_id=sid, sorted_by="teacher", text="alt", status="read", lines=[{"text": "alt", "box": [0, 0, 1, .1]}])
        library.submission(a, sid).update(pages=[page["id"]], transcript="alt", transcript_status="auto")
        if k == FILE:
            page["typed"] = True
    subs = a["submissions"]
    subs[ids[CHECKED]]["transcript_status"] = "checked"
    subs[ids[CONFIRMED]].update(confirmed=True, assessment={"parts": {}, "text_hash": library.text_hash("alt")})
    subs[ids[TYPED_IN]].update(free_text=True, transcript="von Hand")
    library.save_assignment(a)
    monkeypatch.setattr(transcribe, "read_page_lines", lambda *x, **kw: {"text": "neu", "lines": [{"text": "neu", "box": [0, 0, 1, .1]}], "flag": None})
    monkeypatch.setattr(ollama, "chat_json", lambda *x, **kw: {})  # no misreadings found afterwards
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    monkeypatch.setattr(pipeline.Runner, "read_model", lambda self, keep=True: "fake")
    api = Api()
    # the job runs at once, as the queue would run it
    monkeypatch.setattr(api._runner, "submit", lambda kind, label, fn, *args, **kw: fn(lambda **k: None, *args) or "job")
    return api, a["id"], ids


def _texts(api, aid, ids):
    subs = api.get_assignment(aid)["submissions"]
    return [subs[i]["transcript"] for i in ids]


def test_the_class_is_read_again_and_what_the_teacher_checked_stays(klasse):
    api, aid, ids = klasse
    assert api.get_assignment(aid)["reread"] == {"open": 1, "checked": 2}  # what the question says beforehand
    assert api.reread_all(aid) == {"ok": True, "n": 1}
    assert _texts(api, aid, ids) == ["neu", "alt", "alt", "von Hand", "alt"]


def test_checked_texts_are_read_again_when_the_teacher_wants_it_and_need_a_new_check(klasse):
    api, aid, ids = klasse
    assert api.reread_all(aid, True) == {"ok": True, "n": 3}
    assert _texts(api, aid, ids) == ["neu", "neu", "neu", "von Hand", "alt"]
    a = api.get_assignment(aid)
    assert a["submissions"][ids[CHECKED]]["transcript_status"] == "auto"
    assert a["text_changed"] == [ids[CONFIRMED]]  # its assessment is shown as made for the older text


def test_the_texts_as_they_were_can_be_brought_back(klasse):
    api, aid, ids = klasse
    before = len(library.snapshots())
    api.reread_all(aid)
    assert len(library.snapshots()) == before + 1


def test_nothing_to_read_again_starts_nothing(klasse):
    api, aid, ids = klasse
    with library.editing(aid) as a:
        a["submissions"][ids[OPEN]]["transcript_status"] = "checked"
    before = len(library.snapshots())
    assert api.reread_all(aid) == {"ok": False, "n": 0}
    assert len(library.snapshots()) == before


# ---------------------------------------------------------------- found in the review (#214)

def _reads(monkeypatch, text, then=lambda: None):
    """The AI reads this text; `then` happens while it reads."""
    from penpal import transcribe

    def read(*x, **kw):
        then()
        return {"text": text, "lines": [{"text": text, "box": [0, 0, 1, .1]}], "flag": None}
    monkeypatch.setattr(transcribe, "read_page_lines", read)


def _change(aid, sid, **sub):
    with library.editing(aid) as a:
        a["submissions"][sid].update(sub)


@pytest.mark.parametrize("read", ["kein Name", "Ben Kurz\nneu"])
def test_a_page_stays_with_its_pupil_whatever_name_is_read_now(klasse, monkeypatch, read):
    api, aid, ids = klasse
    with library.editing(aid) as a:
        a["pages"][OPEN]["sorted_by"] = "name"
        a["submissions"][ids[OPEN]]["assessment"] = {"parts": {}, "text_hash": library.text_hash("alt")}
    _reads(monkeypatch, read)
    api.reread_all(aid)
    api._runner.sort(lambda **k: None, aid)  # also when more pages come later
    a = api.get_assignment(aid)
    assert a["pages"][OPEN]["student_id"] == ids[OPEN] and a["submissions"][ids[OPEN]]["assessment"]
    assert a["submissions"][ids[CHECKED]]["transcript"] == "alt" and a["submissions"][ids[CHECKED]]["transcript_status"] == "checked"


@pytest.mark.parametrize("meanwhile", ["checked", "confirmed", "corrected"])
def test_what_the_teacher_does_while_it_reads_is_not_overwritten(klasse, monkeypatch, meanwhile):
    api, aid, ids = klasse

    def teacher():
        if meanwhile == "corrected":
            page = library.get_assignment(aid)["pages"][OPEN]
            api.save_lines(aid, page["id"], [{"text": "von mir", "box": [0, 0, 1, .1]}])
        else:
            _change(aid, ids[OPEN], **({"transcript_status": "checked"} if meanwhile == "checked" else {"confirmed": True}))
    _reads(monkeypatch, "neu", teacher)
    api.reread_all(aid)
    a = library.get_assignment(aid)
    assert a["submissions"][ids[OPEN]]["transcript"] == ("von mir" if meanwhile == "corrected" else "alt")
    assert [(x["key"], x["p"]["n"]) for x in a["ai_log"] if x["key"] == "act_reread_kept"] == [("act_reread_kept", 1)]  # and is told


def test_a_page_the_ai_cannot_read_now_keeps_its_text(klasse, monkeypatch):
    api, aid, ids = klasse
    _reads(monkeypatch, "")
    api.reread_all(aid)
    assert _texts(api, aid, ids)[OPEN] == "alt"


def test_an_assessment_from_before_texts_were_compared_is_marked_too(klasse):
    api, aid, ids = klasse
    _change(aid, ids[OPEN], assessment={"parts": {}})
    api.reread_all(aid)
    assert api.get_assignment(aid)["text_changed"] == [ids[OPEN]]


def test_when_the_engine_fails_midway_the_pages_read_so_far_are_the_text(klasse, monkeypatch):
    from penpal import ollama
    api, aid, ids = klasse
    n = []

    def fail():
        n.append(1)
        if len(n) == 2:
            raise ollama.OllamaError("err_ollama", "gone")
    _reads(monkeypatch, "neu", fail)
    with pytest.raises(ollama.OllamaError):
        api.reread_all(aid, True)
    assert _texts(api, aid, ids)[:2] == ["neu", "alt"]


# ---------------------------------------------------------------- a much shorter reading (#226)

LONG = " ".join(f"Wort{i}" for i in range(40))


def _long_text(aid, k):
    with library.editing(aid) as a:
        page = a["pages"][k]
        page.update(text=LONG, lines=[{"text": LONG, "box": [0, 0, 1, .1]}])
        a["submissions"][page["student_id"]]["transcript"] = LONG


def test_a_much_shorter_reading_keeps_the_text_and_the_teacher_is_told(klasse, monkeypatch):
    api, aid, ids = klasse
    _long_text(aid, OPEN)
    _reads(monkeypatch, " ".join(LONG.split()[:20]))  # half of the words – seen with the real AI on a full page
    api.reread_all(aid)
    a = api.get_assignment(aid)
    assert a["submissions"][ids[OPEN]]["transcript"] == LONG
    assert [(x["key"], x["p"]["n"]) for x in a["ai_log"] if x["key"] == "act_reread_shorter"] == [("act_reread_shorter", 1)]


def test_a_reading_about_as_long_replaces_the_text(klasse, monkeypatch):
    api, aid, ids = klasse
    _long_text(aid, OPEN)
    _reads(monkeypatch, " ".join(LONG.split()[:36]))  # a few words fewer: a normal new reading
    api.reread_all(aid)
    assert len(api.get_assignment(aid)["submissions"][ids[OPEN]]["transcript"].split()) == 36


def test_one_page_read_again_on_purpose_takes_the_new_reading_even_when_shorter(klasse, monkeypatch):
    api, aid, ids = klasse
    _long_text(aid, OPEN)
    _reads(monkeypatch, " ".join(LONG.split()[:20]))
    api.reread_page(aid, api.get_assignment(aid)["pages"][OPEN]["id"])
    assert len(api.get_assignment(aid)["submissions"][ids[OPEN]]["transcript"].split()) == 20
