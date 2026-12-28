"""Fast reader first (Apple on a Mac), the AI model checks afterwards – tested with a stand-in reader, so it also
runs on Linux and Windows. The real Apple recognition is tested on macOS only (printed test text, no pupil data)."""
import io
import sys

import pytest
from PIL import Image, ImageDraw

from penpal import config, library, readers


def test_the_ai_check_offers_only_words_it_reads_differently():
    fixes = readers.recheck_fixes("Der Somer ist heis und trocken.", "Der Sommer ist heiß und trocken", keep=True)
    assert [(f["wrong"], f["right"]) for f in fixes] == [("Somer", "Sommer"), ("heis", "heiß")]
    assert not any(f["applied"] for f in fixes)                                   # suggestions only
    assert readers.recheck_fixes("trocken.", "Trocken", keep=True) == []          # punctuation/capitals: not offered
    assert readers.recheck_fixes("a b", "a b ganz neue lange Zeile die fehlte", keep=True) == []  # no added lines


def _page(tmp_text="x"):
    img = Image.new("RGB", (400, 200), "white")
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture()
def fake_apple(monkeypatch):
    calls = []

    def read(jpeg, lang="de", keep=True):
        calls.append(lang)
        return readers.finish([{"text": "Name: Jonas Weber", "box": [0.1, 0.05, 0.6, 0.1], "conf": 0.9},
                               {"text": "Der Somer ist heis", "box": [0.1, 0.2, 0.8, 0.25], "conf": 0.6}])
    monkeypatch.setattr(readers, "apple_available", lambda: True)
    monkeypatch.setattr(readers, "apple_read", read)
    return calls


def _assignment(language_assessed=True):
    c = library.create_class("S3", "human_sciences", "S3", "es-s1-3", ["Jonas Weber"])
    a = library.create_assignment(c["id"], "KA", "", {"language": {"mark_errors": language_assessed}})
    library.add_page(a, library.Path("seite1.jpg"), _page())
    library.save_assignment(a)
    return a["id"]


def _runner():
    from penpal.pipeline import Runner
    return Runner(lambda e: None)


def test_apple_reads_first_and_the_ai_check_is_queued_as_its_own_job(sandbox, fake_apple, monkeypatch):
    aid = _assignment()
    r = _runner()
    queued = []
    monkeypatch.setattr(r, "submit", lambda kind, label, fn, *args, **kw: queued.append((fn.__name__, args)))
    monkeypatch.setattr(r, "_wake", lambda *a: None)
    monkeypatch.setattr(r, "sort", lambda *a: None)
    r.transcribe_pages(lambda **kw: None, aid)
    page = library.get_assignment(aid)["pages"][0]
    assert page["read_by"] == "apple" and "Somer" in page["text"] and page["status"] == "read"
    assert queued == [("recheck_pages", (aid, [page["id"]]))]
    config.update(ai_recheck=False)                                               # check switched off
    queued.clear()
    a = library.get_assignment(aid)
    a["pages"][0]["status"] = "new"
    library.save_assignment(a)
    r2 = _runner()
    monkeypatch.setattr(r2, "submit", lambda kind, label, fn, *args, **kw: queued.append(fn.__name__))
    monkeypatch.setattr(r2, "sort", lambda *a: None)
    r2.transcribe_pages(lambda **kw: None, aid)
    assert queued == []


@pytest.mark.parametrize("assessed", [True, False])
def test_the_ai_check_suggests_or_applies(sandbox, fake_apple, monkeypatch, assessed):
    config.update(model="m", recheck_scope="all")   # the AI reads every page completely
    aid = _assignment(language_assessed=assessed)
    r = _runner()
    monkeypatch.setattr(r, "submit", lambda *a, **kw: None)
    monkeypatch.setattr(r, "sort", lambda *a: None)
    monkeypatch.setattr(r, "_wake", lambda *a: None)
    monkeypatch.setattr(r, "fix_from_context", lambda *a: None)
    r.transcribe_pages(lambda **kw: None, aid)
    pid = library.get_assignment(aid)["pages"][0]["id"]
    monkeypatch.setattr(r, "_ai_read", lambda *a: {"text": "Name: Jonas Weber\nDer Sommer ist heiß", "lines": None})
    r.recheck_pages(lambda **kw: None, aid, [pid])
    page = library.get_assignment(aid)["pages"][0]
    assert page["read_by"] == "apple+ai" and len(page["context_fixes"]) == 2
    if assessed:   # spelling counts: Apple's wording stays, the AI's reading is offered
        assert "Somer" in page["text"] and not any(f["applied"] for f in page["context_fixes"])
    else:          # only content counts: the AI's reading is taken over
        assert "Sommer ist heiß" in page["text"] and all(f["applied"] for f in page["context_fixes"])


@pytest.mark.skipif(sys.platform != "darwin" or not readers.apple_available(), reason="Apple Vision only on macOS")
def test_real_apple_recognition_reads_printed_text():
    img = Image.new("RGB", (1200, 300), "white")
    ImageDraw.Draw(img).text((40, 100), "Der Mittelmeerraum hat heisse Sommer", fill="black", font_size=48)
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    res = readers.apple_read(buf.getvalue(), "de", keep=True)
    assert "Mittelmeerraum" in res["text"] and "heisse" in res["text"]   # no 'correction' to 'heiße'
    assert res["lines"] and all(0 <= v <= 1 for v in res["lines"][0]["box"])


def test_photos_are_read_by_apple_next_to_a_long_ai_job(sandbox, fake_apple, monkeypatch, tmp_path):
    """The fast lane does not wait for the AI: while a long AI job runs, new photos are stored, read by Apple and
    sorted by name; the AI's check is queued behind."""
    import threading
    import time
    from penpal import pipeline
    gate = threading.Event()

    def organise_curriculum(self, report, x):
        gate.wait(10)
    monkeypatch.setattr(pipeline.Runner, "organise_curriculum", organise_curriculum)
    aid = _assignment()
    photo = tmp_path / "IMG_1.jpg"
    photo.write_bytes(_page())
    r = _runner()
    try:
        r.submit("curr", "curr", r.organise_curriculum, "c1")                    # the AI is busy for long
        r.submit("photos", "photos", r.import_fast, aid, [str(photo)], lane="fast")
        end = time.time() + 5
        time.sleep(0.1)
        while time.time() < end and (r.fast_current or not r.fast_q.empty()):    # the fast job has finished
            time.sleep(0.05)
        a = library.get_assignment(aid)
        new = [p for p in a["pages"] if p["original"] == "IMG_1.jpg"][0]
        assert new["read_by"] == "apple" and new["student_id"]                    # read and sorted by the name on it
        assert r.current and r.current["name"] == "organise_curriculum"           # … while the AI job still runs
        assert any(j["fn"] == "recheck_pages" and j["state"] == "waiting" for j in r.queue_info())
    finally:
        gate.set()


def test_the_ai_reads_only_the_lines_apple_was_unsure_about(sandbox, fake_apple, monkeypatch):
    from penpal import transcribe
    config.update(model="m")                                  # default: only uncertain lines
    aid = _assignment(language_assessed=True)
    r = _runner()
    for name in ("submit", "sort", "_wake", "fix_from_context"):
        monkeypatch.setattr(r, name, lambda *a, **kw: None)
    r.transcribe_pages(lambda **kw: None, aid)
    pid = library.get_assignment(aid)["pages"][0]["id"]
    read = []
    monkeypatch.setattr(transcribe, "read_page", lambda model, img, keep, **kw: read.append(img) or {"text": "Der Sommer ist heiß"})
    monkeypatch.setattr(r, "_ai_read", lambda *a: pytest.fail("no whole-page reading when only some lines are unsure"))
    r.recheck_pages(lambda **kw: None, aid, [pid])
    page = library.get_assignment(aid)["pages"][0]
    assert len(read) == 1                                     # only the line with certainty 0.6, not the name line (0.9)
    assert [(f["wrong"], f["right"]) for f in page["context_fixes"]] == [("Somer", "Sommer"), ("heis", "heiß")]
    assert page["rechecked"] == {"lines": 1, "of": 2}
    assert all(f["at"] is not None and page["text"][f["at"]:].startswith(f["wrong"]) for f in page["context_fixes"])


def test_a_text_only_assistant_hands_photo_questions_to_the_vision_model(sandbox, monkeypatch):
    from penpal import catalog, chat, ollama
    assert "gpt-oss-20b" not in [m["key"] for m in catalog.recommend({"vram_gb": 48, "ram_gb": 64, "disk_free_gb": 500}) if m.get("recommended")]
    c = library.create_class("S3", "human_sciences", "S3", "es-s1-3", ["Jonas Weber"])
    a = library.create_assignment(c["id"], "KA", "", {})
    library.add_page(a, library.Path("s1.jpg"), _page())
    a["pages"][0]["student_id"] = c["students"][0]["id"]
    library.save_assignment(a)
    seen = {}

    def fake_chat(model, messages, **kw):
        seen["model"], seen["images"] = model, len(messages[0]["images"])
        return "Die Achse ist mit °C beschriftet.", {}
    monkeypatch.setattr(ollama, "chat", fake_chat)
    out = chat._tool("look_at_photo", {"pupil": "Jonas", "question": "Achsen beschriftet?"}, library.get_assignment(a["id"]),
                     library.get_class(c["id"]), "de", True, vision="qwen-vision")
    assert seen == {"model": "qwen-vision", "images": 1} and "°C" in out


def test_without_apple_the_names_are_read_first_and_pages_sorted_at_once(sandbox, monkeypatch):
    from penpal import pipeline, transcribe
    monkeypatch.setattr(pipeline, "NAMES_FIRST_FROM", 1)   # (a real class set; a handful of pages skips the names)
    config.update(model="m", apple_reader=False)
    aid = _assignment()
    a = library.get_assignment(aid)
    library.add_page(a, library.Path("seite2.jpg"), _page())
    library.save_assignment(a)
    r = _runner()
    monkeypatch.setattr(r, "_wake", lambda *a: None)
    order = []
    monkeypatch.setattr(transcribe, "read_page", lambda *a, **kw: order.append("strip") or {"text": "Name: Jonas Weber"})

    def full(*args):
        order.append("page")
        assert any(p.get("student_id") for p in library.get_assignment(aid)["pages"])  # sorted BEFORE the long reading
        return None                                                                       # (stop after the first page)
    monkeypatch.setattr(r, "_ai_read", full)
    r.transcribe_pages(lambda **kw: None, aid)
    assert order[:3] == ["strip", "strip", "page"]


# ---------------------------------------------------------------- Handschrift-Turbo (optional add-on)

def test_turbo_is_the_fast_reader_when_installed_and_no_apple(sandbox, monkeypatch):
    from penpal.pipeline import Runner
    monkeypatch.setattr(readers, "apple_available", lambda: False)
    monkeypatch.setattr(readers, "turbo_available", lambda: False)
    assert Runner.fast_reader() is None
    monkeypatch.setattr(readers, "turbo_available", lambda: True)
    assert Runner.fast_reader() == "turbo"
    config.update(turbo_use=False)                                   # switched off by the teacher
    assert Runner.fast_reader() is None


def test_turbo_training_keeps_the_better_model_and_deletes_the_lines(sandbox, monkeypatch):
    aid = _assignment()
    a = library.get_assignment(aid)
    sid = library.get_class(a["class_id"])["students"][0]["id"]
    p = a["pages"][0]
    p.update(student_id=sid, lines=[{"text": f"Zeile {k}", "box": [0.1, 0.02 * k, 0.9, 0.02 * k + 0.015]} for k in range(1, 40)])
    library.submission(a, sid)["transcript_status"] = "checked"
    a["pages"].append(dict(p, id="p2"))
    library.save_assignment(a)
    seen = {}

    def ask(msg, on_progress=None):
        rows = (library.Path(msg["data"])).read_text(encoding="utf-8").splitlines()
        seen["rows"], seen["dir"] = len(rows), library.Path(msg["data"]).parent
        out = library.Path(msg["out"]); out.mkdir(parents=True)
        (out / "best_0.81.safetensors").write_bytes(b"x")
        return {"ok": True, "model": str(out / "best_0.81.safetensors"), "accuracy": 0.81}
    monkeypatch.setattr(readers.turbo, "ask", ask)
    monkeypatch.setattr(library, "Path", library.Path)
    r = _runner()
    import shutil
    monkeypatch.setattr(shutil, "copy2", lambda a, b: library.Path(b).write_bytes(b"x"))
    r.train_turbo(lambda **kw: None)
    s = config.load()
    assert seen["rows"] == 78 and s["turbo_accuracy"] == 0.81 and s["turbo_trained_lines"] == 78
    assert library.Path(s["turbo_model"]).is_file()
    assert not seen["dir"].exists()                                  # cut-out lines of pupils' work are gone


def test_kraken_learns_party_lines_until_the_teacher_confirms_the_page(sandbox):
    """#147: lines party read on a page the teacher has not confirmed yet are learning material for Kraken; once the
    teacher confirms the page, only the teacher's version counts – never both."""
    from penpal.pipeline import Runner
    aid = _assignment()
    a = library.get_assignment(aid)
    sid = library.get_class(a["class_id"])["students"][0]["id"]
    p = a["pages"][0]
    p.update(student_id=sid, lines_by="party", lines=[{"text": "Mitoze ist", "box": [0.1, 0.1, 0.9, 0.12]}])
    a["pages"].append(dict(p, id="p2", lines_by=None, lines=[{"text": "Kraken las", "box": [0.1, 0.1, 0.9, 0.12]}]))
    library.save_assignment(a)
    assert [l["text"] for _, _, l in Runner.party_lines()] == ["Mitoze ist"]     # not Kraken's own reading
    assert Runner.turbo_lines() == []
    a = library.get_assignment(aid)
    a["pages"][0]["lines"] = [{"text": "Mitose ist", "box": [0.1, 0.1, 0.9, 0.12]}]  # the teacher corrects …
    library.submission(a, sid)["transcript_status"] = "checked"                      # … and confirms
    library.save_assignment(a)
    assert Runner.party_lines() == []
    assert [l["text"] for _, _, l in Runner.turbo_lines()] == ["Mitose ist", "Kraken las"]


def test_lines_the_ai_changed_are_no_longer_party_lines(sandbox):
    """ADR 0001: Kraken never learns the AI's text – an AI fix in party's lines takes the page out of party's lines."""
    from penpal import pipeline
    page = {"text": "Mitoze ist", "lines_by": "party", "lines": [{"text": "Mitoze ist", "box": [0, 0, 1, 1]}]}
    pipeline._swap(page, "Mitoze", "Mitose")
    assert page["lines"][0]["text"] == "Mitose ist" and page.get("lines_by") is None


def _training_library():
    """78 confirmed lines (two pages of one pupil) and 20 lines party read on a page not confirmed yet."""
    aid = _assignment()
    a = library.get_assignment(aid)
    cls = library.get_class(a["class_id"])
    sid = cls["students"][0]["id"]
    p = a["pages"][0]
    p.update(student_id=sid, lines=[{"text": f"Zeile {k}", "box": [0.1, 0.02 * k, 0.9, 0.02 * k + 0.015]} for k in range(1, 40)])
    library.submission(a, sid)["transcript_status"] = "checked"
    a["pages"].append(dict(p, id="p2", lines=[dict(l, text=l["text"] + " b") for l in p["lines"]]))
    a["pages"].append(dict(p, id="p3", student_id="other", lines_by="party",
                           lines=[{"text": f"party {k}", "box": [0.1, 0.02 * k, 0.9, 0.02 * k + 0.015]} for k in range(1, 21)]))
    library.save_assignment(a)


def _train(monkeypatch, version, accuracy=0.81, base_accuracy=None, start_accuracy=None):
    """Runs the Turbo training with a stand-in Turbo of this version; returns what it was given."""
    seen = {}

    def ask(msg, on_progress=None):
        seen["msg"] = msg
        read = lambda f: [library.json.loads(l)["text"] for l in library.Path(f).read_text(encoding="utf-8").splitlines()]
        seen["data"] = read(msg["data"])
        seen["eval"] = read(msg["eval"]) if msg.get("eval") else None
        out = library.Path(msg["out"]); out.mkdir(parents=True)
        (out / "best_0.81.safetensors").write_bytes(b"x")
        return {"ok": True, "model": str(out / "best_0.81.safetensors"), "accuracy": accuracy} | (
            {"base_accuracy": base_accuracy} if base_accuracy is not None else {}) | (
            {"start_accuracy": start_accuracy} if start_accuracy is not None else {})
    monkeypatch.setattr(readers.turbo, "ask", ask)
    monkeypatch.setattr(readers, "turbo_info", lambda wait=True: {"ok": True, "version": version})
    import shutil
    monkeypatch.setattr(shutil, "copy2", lambda a, b: library.Path(b).write_bytes(b"x"))
    _runner().train_turbo(lambda **kw: None)
    return seen


def test_kraken_learns_from_party_but_is_measured_on_confirmed_lines_only(sandbox, monkeypatch):
    """#147: party's lines are only learnt from; whether the new model is kept is measured on lines the teacher
    confirmed, held out of the learning – never on party's lines ('reads like party' is not 'reads right')."""
    _training_library()
    seen = _train(monkeypatch, "4")
    assert seen["eval"] and all(x.startswith("Zeile") for x in seen["eval"])          # measured: confirmed only
    assert sum(x.startswith("party") for x in seen["data"]) == 20                        # learnt: party's lines too
    assert len(seen["eval"]) + sum(x.startswith("Zeile") for x in seen["data"]) == 78    # each confirmed line once
    s = config.load()
    assert s["turbo_trained_lines"] == 78 and s["turbo_history"][-1]["party_lines"] == 20
    from penpal import quality
    a = library.class_assignments(library.list_classes()[0]["id"])[0]
    assert quality.turbo(a)["party_lines"] == 20                                       # the class report says so


def test_the_new_model_is_kept_only_if_it_reads_the_held_lines_at_least_as_well_as_the_one_before(sandbox, monkeypatch):
    """#147: both models measured on the same confirmed lines – not against a figure measured another way before."""
    _training_library()
    config.update(turbo_accuracy=0.5, turbo_model=None)                 # measured the old way: not comparable
    _train(monkeypatch, "4", accuracy=0.80, base_accuracy=0.85)
    s = config.load()
    assert s["turbo_model"] is None and s["turbo_history"][-1]["kept"] is False
    _train(monkeypatch, "4", accuracy=0.86, base_accuracy=0.85)
    assert config.load()["turbo_accuracy"] == 0.86


def test_the_first_fair_measurement_forgives_the_old_model_having_learnt_the_held_lines(sandbox, monkeypatch):
    """#147: the model from before the change learnt the held lines itself, so it reads them too well. The first time,
    the new model may stay up to 3 points below it – if it reads clearly better than the base model (10 points); once
    one model is kept this way, the comparison is strict."""
    _training_library()
    config.update(turbo_accuracy=0.8, turbo_model=None)
    _train(monkeypatch, "4", accuracy=0.45, base_accuracy=0.80, start_accuracy=0.38)   # barely above the base model
    assert config.load()["turbo_history"][-1]["kept"] is False
    _train(monkeypatch, "4", accuracy=0.78, base_accuracy=0.80, start_accuracy=0.38)   # 2 points below: forgiven once
    assert config.load()["turbo_accuracy"] == 0.78
    _train(monkeypatch, "4", accuracy=0.76, base_accuracy=0.78, start_accuracy=0.38)   # from now on strict
    assert config.load()["turbo_history"][-1]["kept"] is False


def test_the_lines_to_measure_on_stay_the_same_when_pages_are_added(sandbox, monkeypatch):
    """#147: a line held out to measure on is never learnt in a later training because new pages came in."""
    _training_library()
    first = set(_train(monkeypatch, "4")["eval"])
    a = library.class_assignments(library.list_classes()[0]["id"])[0]
    a["pages"].insert(0, dict(a["pages"][0], id="p0", lines=[{"text": f"neu {k}", "box": [0.1, 0.02 * k, 0.9, 0.02 * k + 0.015]} for k in range(1, 9)]))
    library.save_assignment(a)
    second = _train(monkeypatch, "4")
    assert first <= set(second["eval"]) and not first & set(x for x in second["data"])


def test_an_older_turbo_learns_from_confirmed_lines_only(sandbox, monkeypatch):
    """A Turbo that cannot be given lines to measure on (before version 4) gets no party lines: as before #147."""
    _training_library()
    seen = _train(monkeypatch, "3")
    assert len(seen["data"]) == 78 and not any(x.startswith("party") for x in seen["data"]) and seen["eval"] is None


def test_the_assistant_changes_through_penpal_and_suggests_rules(sandbox):
    from penpal import chat, learning
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Anna Berg"])
    a = library.create_assignment(c["id"], "KA", "", {"blocks": []})
    calls = []
    act = lambda name, sid, args: calls.append((name, sid, args)) or "ok"
    cls = library.get_class(c["id"])
    out = chat._tool("change_points", {"pupil": "Anna", "task": "A3", "points": 6, "reason": "Begründung da"}, a, cls, "de", True, act=act)
    assert out == "ok" and calls[0][1] == cls["students"][0]["id"]
    assert "No pupil" in chat._tool("change_points", {"pupil": "Zoe", "task": "A3", "points": 1}, a, cls, "de", True, act=act)
    assert "not available" in chat._tool("assess_again", {"pupil": "Anna"}, a, cls, "de", True)          # read-only without act
    r = learning.suggest("Eine Definition ohne Beispiel ist nur teilweise richtig.", "marking", "biology")
    assert r["suggested"] and not r["active"] and learning.rules()[-1]["text"].startswith("Eine Definition")


def test_a_malformed_tool_argument_goes_back_to_the_model_and_the_turn_goes_on(sandbox, monkeypatch):
    """The model sends points='half': the turn must not end with an error – the model is told and answers."""
    from penpal import chat, ollama
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Anna Berg"])
    a = library.create_assignment(c["id"], "KA", "", {"blocks": []})
    cls = library.get_class(c["id"])
    rounds = []

    def stream(model, messages, tools=None, cancel=None):
        rounds.append(messages[-1])
        if len(rounds) == 1:
            yield "tools", [{"function": {"name": "change_points", "arguments": {"pupil": "Anna", "task": "A1", "points": "half"}}}]
        else:
            yield "text", "Bitte eine Zahl angeben."

    def act(name, sid, args):
        return str(float(args["points"]))  # like the real one: raises on "half"

    monkeypatch.setattr(ollama, "stream_chat", stream)
    reply = chat.answer("m", a, cls, "Gib Anna die Hälfte", "de", True, act=act)
    assert reply["content"] == "Bitte eine Zahl angeben."
    assert rounds[1]["role"] == "tool" and "Invalid arguments" in rounds[1]["content"]


def test_the_second_reader_only_suggests_and_frees_the_graphics_card(sandbox, fake_apple, monkeypatch):
    """'Maybe overlooked?': party's different words become suggestions – never applied, never twice – and party
    leaves the graphics card afterwards."""
    from penpal import pipeline
    aid = _assignment()
    r = _runner()
    for name in ("submit", "sort", "_wake", "fix_from_context"):
        monkeypatch.setattr(r, name, lambda *a, **kw: None)
    r.transcribe_pages(lambda **kw: None, aid)
    a = library.get_assignment(aid)
    sid = a["class"]["students"][0]["id"] if "class" in a else library.get_class(a["class_id"])["students"][0]["id"]
    a["pages"][0]["student_id"] = sid
    library.save_assignment(a)
    freed, asked = [], []
    monkeypatch.setattr(readers, "second_reader", lambda wait=True: "party:/x/model.safetensors")
    monkeypatch.setattr(readers, "turbo_free", lambda: freed.append(1))
    monkeypatch.setattr(pipeline.ollama, "unload_used", lambda: [])
    monkeypatch.setattr(r, "_turbo_ask", lambda msg, on_progress=None: asked.append(msg["model"]) or {
        "ok": True, "lines": [{"text": "Name: Jonas Weber", "box": [0.1, 0.05, 0.6, 0.1]},
                              {"text": "Der Sommer ist heis", "box": [0.1, 0.2, 0.8, 0.25]}]})
    r.second_read(lambda **kw: None, aid, sid)
    r.second_read(lambda **kw: None, aid, sid)    # pressed again: the same suggestion is not added twice
    page = library.get_assignment(aid)["pages"][0]
    fx = [f for f in page["context_fixes"] if f["by"] == "party"]
    assert [(f["wrong"], f["right"], f["applied"]) for f in fx] == [("Somer", "Sommer", False)]
    assert "Somer" in page["text"] and page["second_read"]["n"] == 0 and asked == ["party:/x/model.safetensors"] * 2
    assert freed == [1, 1]


def test_on_the_mac_the_turbo_inside_the_app_is_found(sandbox, monkeypatch, tmp_path):
    """Contents/Resources: only there does the app's signature cover it (#311)."""
    contents = tmp_path / "PenPal.app" / "Contents"
    party = contents / "Resources" / "turbo" / "models" / "party"
    party.mkdir(parents=True)
    (contents / "Resources" / "turbo" / readers.TURBO_EXE).write_text("")
    (party / "model.safetensors").write_text("")
    monkeypatch.setattr(readers.sys, "executable", str(contents / "MacOS" / "PenPal"))
    monkeypatch.setattr(readers, "turbo_dir", readers.turbo_dir.real)
    assert readers.turbo_dir() == contents / "Resources" / "turbo"
    assert readers.party_model() == party / "model.safetensors"
