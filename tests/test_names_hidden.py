"""Names hidden (PIN set, window locked): no real pupil name leaves the Python side – not in any answer to the
window, not in an error message, not in what the AI gets. Every method of the window's Api is called; a new method
must be added to ARGS or SKIP, so nobody can forget to think about it (#24, #34)."""
import inspect
import json

import pytest
from PIL import Image

from penpal import library

FIRST, LAST, OTHER = "Zyxa", "Quorbel", "Brimo Talvek"     # invented, so they cannot occur by chance
NAME = f"{FIRST} {LAST}"
PARTS = (FIRST, LAST, *OTHER.split())


def _leaks(x) -> list[str]:
    s = json.dumps(x, ensure_ascii=False, default=str).lower()
    return [p for p in PARTS if p.lower() in s]


@pytest.fixture
def world(sandbox, tmp_path):
    """A class with two pupils whose names sit everywhere a name can sit."""
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", [NAME, OTHER])
    sid = c["students"][0]["id"]
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "weight": 1,
                       "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10, "expectations": []}]}]}
    a = library.create_assignment(c["id"], f"Nachschrift {NAME}", "", tpl)
    img = tmp_path / f"{FIRST}_{LAST}.jpg"
    Image.new("RGB", (300, 400), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    text = f"Name: {NAME}\nDer Sommer ist heiß. {FIRST} schreibt weiter."
    page.update(student_id=sid, text=text, status="read", original=img.name, note=f"Mit {FIRST} sprechen",
                lines=[{"text": f"Name: {NAME}", "box": [0, 0, 1, .1]}, {"text": "Der Sommer ist heiß.", "box": [0, .1, 1, .2]}])
    sub = library.submission(a, sid)
    sub.update(pages=[page["id"]], transcript=text, transcript_status="checked",
               assessment={"parts": {"A1": {"points": 7, "reason": f"{FIRST} nennt zwei Gründe"}},
                           "feedback": {"overall": f"{FIRST}, gut gemacht"}, "text_hash": library.text_hash(text)})
    c = library.get_class(c["id"])
    c["curricula"] = [{"id": "cur1", "file": "cur1", "title": "Lehrplan Geschichte",
                       "items": [{"title": "Quellen auswerten", "quote": "Quellen auswerten", "page": 1, "year": "7"}]}]
    library.save_class(c)
    (library.class_dir(c["id"]) / "curriculum").mkdir(exist_ok=True)
    (library.class_dir(c["id"]) / "curriculum" / "cur1.pages.json").write_text('[{"page": 1, "text": "Jahrgang 7: Quellen auswerten"}]')
    for kind, key in (("material", "materials"), ("content", "content_docs")):
        (library.assignment_dir(a["id"]) / kind).mkdir(exist_ok=True)
        (library.assignment_dir(a["id"]) / kind / "d1.txt").write_text("Text der Lehrkraft")
        a[key] = [{"file": "d1", "title": "Dokument"}]
    other = c["students"][1]["id"]   # a flagged pair: the same answer judged differently
    a["consistency"] = {"flags": [{"part": "A1", "a": {"sid": sid, "status": "full"}, "b": {"sid": other, "status": "missing"}}]}
    a["chat"] = [{"role": "user", "content": f"Wie steht {NAME}?"},
                 {"role": "assistant", "content": "…", "tools": [{"name": "pupil_work", "args": {"pupil": NAME}}],
                  "changes": [{"key": "x", "before": f"{FIRST}, gut gemacht", "after": "gut gemacht"}]}]
    library.save_assignment(a)
    api = Api()
    api.save_history(a["id"], {"undo": [{"page": page["id"], "lines": [{"text": f"Name: {NAME}"}]}], "redo": []})
    inbox = tmp_path / f"{OTHER.replace(' ', '_')}.jpg"
    Image.new("RGB", (300, 400), "white").save(inbox)
    api.quick_add([str(inbox)])
    api.doc_save({"kind": "inbox", "id": api.inbox_list()[0]["id"]}, {"note": f"Gehört {OTHER}"})
    api.add_comment(f"{FIRST}, bitte Quellen angeben.")
    api.save_rule({"text": f"Bei {FIRST} kurze Sätze schreiben.", "area": "feedback"})
    r = api._runner   # one assessment waiting in the queue: the queue shows whose work it is
    r.q.queue.append(r._task("t1", "assess", "assess", r.assess_students, (a["id"], [sid])))
    assert api.set_pin("4711")["ok"]
    api.lock()
    return {"api": api, "cid": c["id"], "aid": a["id"], "sid": sid, "pid": page["id"], "cur": None}


# arguments by parameter name – the ids come from the world above
def _args(w, name, method=""):
    if method == "tf_add" and name == "note":
        return {"text": "Knopf reagiert nicht", "kind": "operation"}
    return {"assignment_id": w["aid"], "class_id": w["cid"], "student_id": w["sid"], "page_id": w["pid"],
            "student_ids": [w["sid"]], "ids": [], "index": 0, "fields": {"color": "#123456"}, "patch": {},
            "ref": {"kind": "page", "aid": w["aid"], "pid": w["pid"]}, "refs": [], "on": False, "text": "x",
            "checked": True, "state": {}, "a": {}, "parts": ["A1"], "delta": 0, "lines": [], "strokes": [],
            "hist": {"undo": [], "redo": []}, "items": [], "deg": 90, "size": 64, "width": 200, "page": 0,
            "apply": False, "mode": "auto", "grade": None, "note": "", "what": [], "fmt": "docx", "tab": "",
            "cur_id": "cur1", "keep": [], "quote": "x", "students_text": "", "kind": "library", "path": "/nonexistent",
            "paths": [], "need_gb": 0.0, "overrides": {}, "rule_id": "none", "rule": {"text": "Kurze Sätze loben", "area": "assess"}, "cid": "none",
            "job_id": "none", "to": 0, "entry_id": "none", "name": "none", "subject": "", "way": "keep",
            "include_confirmed": False, "keep_edits": True, "note_id": "none", "key": "lock_minutes", "value": 15,
            "module": "none", "force": False, "guidance": "", "title": "x", "date": "", "year": "7",
            "scale_id": "de-1-6", "target_class_id": w["cid"], "places": {}, "move": False, "remember": False,
            "straighten": False, "crop": False, "layers": "both", "need_models_gb": 0.0, "overwrite": False,
            "typed_work": False, "jobs": [], "want": None, "model_key": None, "role": "assess", "read_key": None,
            "assess": "none", "read": None, "read_fix": None, "pin": "0000", "new": "1234", "old": "0000",
            "password": "", "change_id": "none", "folder": "/nonexistent", "url": "about:blank",
            "part_id": "A1", "status": "full", "full": False, "texts": {}}[name]


# called, but allowed to fail with these arguments (the call still runs through the name checks up to the error)
FAILS: set[str] = {"set_check_status"}  # the task of this world has no checklist (tested in test_checklist_in_core)

# not called here, with the reason – everything else is
SKIP = {
    "has_guidance": "helper, not called by the window",
    # opens a dialog, a window, a browser or the file manager
    **dict.fromkeys(["pick_any", "pick_backup", "pick_class_lists", "pick_dir", "pick_documents", "pick_files",
                     "pick_folder", "tf_pick_image", "open_library", "open_path", "open_url", "toggle_fullscreen",
                     "import_key", "export_key"], "dialog"),
    # internet, installs, the engine itself
    **dict.fromkeys(["internet_check", "ollama_update", "ollama_update_check", "fetch_curriculum", "start_setup",
                     "start_setup_jobs", "setup_models", "set_models", "turbo_install", "module_set", "ai_load",
                     "keep_ai_warm", "use_model", "use_plan", "detect_hardware", "system_load"], "engine / internet"),
    # background work for the AI: its prompts are checked in test_the_ai_never_gets_a_real_name
    **dict.fromkeys(["assess", "reassess_all", "reassess_parts", "chat_send", "prepare_ai", "prepare_assignment",
                     "draft_scheme", "suggest_refs", "check_consistency", "second_opinion", "explain_deviation", "second_read",
                     "reread_line", "reread_material", "reread_page", "read_inbox", "learn_now", "party_learn_now",
                     "turbo_train_now", "write_feedback_blocks", "organise_curriculum", "reindex_curriculum",
                     "quickcheck", "export", "export_sheet", "print_photos", "doc_word", "tf_report",
                     "backup_class", "daily_snapshot"], "background job"),
    # changes the world for the methods after it, or the lock itself
    **dict.fromkeys(["delete_class", "delete_assignment", "delete_photos", "restore_class", "restore_snapshot",
                     "set_places", "set_encryption", "set_pin", "remove_pin", "unlock", "lock", "set_setting",
                     "cancel_setup", "cancel_task", "pause_task", "resume_tasks", "discard_paused", "quick_add",
                     "add_photos", "attach_photos", "delete_inbox", "save_history", "chat_clear"], "changes the world"),
}


def _methods():
    from penpal.app import Api
    return sorted(n for n, _ in inspect.getmembers(Api, inspect.isfunction) if not n.startswith("_") and n not in SKIP)


@pytest.mark.parametrize("method", _methods())
def test_no_api_method_returns_a_real_name(world, method):
    """Each method on a fresh world – one method's change (a deleted page) cannot hide another's leak."""
    from penpal.app import Api, Locked
    sig = inspect.signature(getattr(Api, method))
    try:
        kw = {p: _args(world, p, method) for p, v in list(sig.parameters.items())[1:] if v.default is inspect.Parameter.empty}
    except KeyError as e:
        pytest.fail(f"add the parameter {e} to _args, or {method} to SKIP")
    try:
        out = getattr(world["api"], method)(**kw)
    except Locked:
        return  # asks for the PIN: fine
    except Exception as e:  # an error message is an answer, too – and a method that only fails tests nothing
        assert not _leaks(str(e)), f"{method}: name in the error message"
        assert method in FAILS, f"{method} did not answer ({type(e).__name__}: {e}) – give it working arguments"
        return
    assert not _leaks(out), f"{method} returns real names while hidden: {_leaks(out)}"


@pytest.mark.parametrize("key", ["library", "output_dir", "turbo_dir", "party_dir", "models_dir", "ollama_dir"])
def test_places_on_disk_need_the_pin(world, key):
    """A locked window cannot point PenPal at another library or at a program to start (set_places asks, too)."""
    from penpal.app import Locked
    with pytest.raises(Locked):
        world["api"].set_setting(key, "/tmp/elsewhere")


def test_the_page_photo_has_the_name_line_covered(world):
    """The photo itself, not only the window's blur: the name line is grey before it leaves Python."""
    import base64
    import io
    world["api"]._session.lock()
    url = world["api"].page_image(world["aid"], world["pid"], 400)
    img = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).convert("RGB")
    x, y = img.width // 2, int(img.height * .05)          # middle of the name line (box 0 … 0.1)
    assert img.getpixel((x, y))[0] < 230                  # grey bar, not the white page
    assert img.getpixel((x, int(img.height * .5)))[0] > 240   # the rest stays as it is


def test_events_to_the_window_carry_no_names(world):
    """Progress, queue and live view leave Python through one place – names are hidden there."""
    import time
    sent = []
    world["api"]._emit.window = type("W", (), {"evaluate_js": lambda self, js: sent.append(js)})()
    world["api"]._emit({"type": "progress", "step": "read", "name": f"{FIRST}_{LAST}.jpg", "pseudo": "S-01"})
    world["api"]._emit({"type": "trace", "ev": "prompt", "text": f"Name: {NAME}"})
    for _ in range(50):
        if sent:
            break
        time.sleep(.05)
    assert sent and not _leaks(sent) and "S-01" in sent[0]


def test_the_ai_never_gets_a_real_name(world, monkeypatch):
    """Assessing (parts, language, overall feedback): the text the AI reads says ▇▇▇ where the name was, and the
    photo has the name line covered – also with names visible in the window (#34, the teacher's decision)."""
    import base64
    import io
    from penpal import ollama, pipeline
    sent = []

    def fake(model, messages, schema=None, **kw):
        sent.append(messages)
        return {}
    monkeypatch.setattr(ollama, "chat_json", fake)
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    a = library.get_assignment(world["aid"])
    a["pages"][0]["typed"] = True               # language is assessed too, with the page's picture (#296)
    library.save_assignment(a)
    world["api"]._session.until = 1e12          # names visible in the window: the AI still gets none
    r = pipeline.Runner(lambda e: None)
    r.assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    assert sent, "the assessment asked the AI nothing"
    texts = [m.get("content", "") for msgs in sent for m in msgs]
    assert not _leaks(texts)
    photos_sent = [i for msgs in sent for m in msgs for i in m.get("images") or []]
    assert photos_sent
    img = Image.open(io.BytesIO(base64.b64decode(photos_sent[0]))).convert("RGB")
    assert img.getpixel((img.width // 2, int(img.height * .05)))[0] < 230   # name line covered
    a = library.get_assignment(world["aid"])
    assert a["submissions"][world["sid"]]["assessment"]["text_hash"] == library.text_hash(a["submissions"][world["sid"]]["transcript"])


def test_the_chat_ai_knows_pupils_by_pseudonym_only(world, monkeypatch):
    """Names visible: the teacher asks about 'Zyxa Quorbel', the AI only ever reads S-0x – in the question, the
    pupil list, the history and the looked-up work – and the teacher reads the answer with the name again (#34)."""
    from penpal import chat, ollama, privacy
    cls = library.get_class(world["cid"])
    me = privacy.label(privacy.pseudonyms(cls)[world["sid"]])
    sent = []

    def fake(model, messages, tools=None, cancel=None):
        sent.append([dict(m) for m in messages])
        if len(sent) == 1:   # first round: look the pupil up by pseudonym
            yield "calls", [{"function": {"name": "pupil_work", "arguments": {"pupil": me}}}]
        else:
            yield "text", f"{me} hat zwei Gründe genannt."
    monkeypatch.setattr(ollama, "stream_chat", fake)
    a = library.get_assignment(world["aid"])
    shown = privacy.PseudoStream(cls)
    pieces = []
    reply = chat.answer("fake", a, cls, f"Wie steht {NAME}?", "de", True,
                        on_delta=lambda d: pieces.append(shown.feed(d)))
    pieces.append(shown.flush())
    assert not _leaks(sent), "a name reached the chat model"
    assert any("status" in m.get("content", "") for m in sent[1] if m["role"] == "tool"), "the pupil was not found"
    assert reply["content"] == f"{me} hat zwei Gründe genannt."     # stored as the model wrote it
    assert "".join(pieces).startswith(NAME)                         # read by the teacher with the name
    world["api"]._session.until = 1e12
    with library.editing(world["aid"]) as a2:
        a2["chat"].append(reply)
    assert world["api"].chat_history(world["aid"])[-1]["content"].startswith(NAME)


def test_a_chat_question_with_the_genitive_reaches_the_ai_without_the_name(world, monkeypatch):
    """'Wie steht Zyxas Text?' – the genitive without apostrophe is a name too (#58, ADR 0014)."""
    from penpal import chat, ollama
    sent = []

    def fake(model, messages, tools=None, cancel=None):
        sent.append([dict(m) for m in messages])
        yield "text", "Gut."
    monkeypatch.setattr(ollama, "stream_chat", fake)
    cls = library.get_class(world["cid"])
    chat.answer("fake", library.get_assignment(world["aid"]), cls, f"Wie steht {FIRST}s Text? Und {LAST}s?", "de", True)
    assert sent and not _leaks(sent), "a name reached the chat model"


@pytest.mark.parametrize("said", [f"Wie steht {FIRST}s Text?", f"Wie steht {FIRST}'s Text?", f"{LAST.upper()} fehlt",
                                  f"{FIRST.lower()} {LAST.lower()} hat gut begonnen", f"{FIRST}-{LAST}"])
def test_the_saved_chat_and_the_line_steps_show_no_name_once_hidden(world, said):
    """Asked with names visible, then switched to private: the stored conversation and the undo steps of the
    text check carry every spelling of the name – the window gets none of them (#60)."""
    api = world["api"]
    api._session.until = 1e12                       # names visible: the teacher asks
    with library.editing(world["aid"]) as a:
        a["chat"] += [{"role": "user", "content": said}, {"role": "assistant", "content": f"Zu: {said}"}]
    api.save_history(world["aid"], {"undo": [{"page": world["pid"], "lines": [{"text": said}]}], "redo": []})
    api._session.lock()                             # private: names hidden
    assert _leaks(api.chat_history(world["aid"])) == []
    assert _leaks(api.get_history(world["aid"])) == []


def test_steps_saved_back_while_names_are_hidden_keep_the_names(world):
    """The window holds the undo steps masked while names are hidden and saves them back (every edit, every switch):
    history.json keeps the real names, so an undo with names visible restores them, never '▇▇▇' (#60)."""
    api = world["api"]
    api._session.until = 1e12                       # names visible: a step with the name
    step = {"page": world["pid"], "lines": [{"text": f"Name: {NAME}"}]}
    api.save_history(world["aid"], {"undo": [step], "redo": []})
    api._session.lock()                             # names hidden: the window gets it masked …
    shown = api.get_history(world["aid"])
    assert _leaks(shown) == []
    new = {"page": world["pid"], "lines": [{"text": "Der Sommer ist heiß."}]}
    api.save_history(world["aid"], {"undo": shown["undo"] + [new], "redo": []})   # … and saves it back with a new one
    api._session.until = 1e12                       # names visible again
    assert api.get_history(world["aid"])["undo"] == [step, new]


@pytest.mark.parametrize("name, ev", [
    ("Don Quorbel", {"type": "task", "kind": "assess", "id": "1", "state": "done", "summary": [{"key": "act_done", "p": {}}]}),
    ("Don Quorbel", {"type": "chat", "aid": "1", "state": "done", "changes": []}),
    ("Ning Quorbel", {"type": "task", "kind": "assess", "id": "1", "state": "running"}),
    ("Lea Quorbel", {"type": "task", "kind": "learn", "id": "1", "state": "running", "step": "learned", "added": 1}),
    ("Ada Quorbel", {"type": "queue", "jobs": [{"id": "4adab1c0", "kind": "read", "fn": "read_inbox", "state": "waiting"}]}),
    ("Pia Lang", {"type": "task", "kind": "assess", "id": "1", "state": "running", "step": "assess", "what": "language"}),
    ("Gemma Quorbel", {"type": "ai_model", "name": "Gemma 4 12B", "role": "assess", "state": "ready"}),
    ("Pia Work", {"type": "chat", "aid": "1", "state": "tool", "name": "pupil_work", "args": {}})])
def test_a_pupils_name_does_not_break_the_messages_to_the_window(world, name, ev):
    """'Don' is in 'done': what the window acts on stays, only texts are masked (#242)."""
    library.create_class("7b", "history", "7", "de-1-6", [name])
    assert world["api"]._scrub_events([dict(ev)]) == [ev]


def test_a_pupils_name_does_not_break_the_shown_assignment(world):
    """A pupil called 'Read': the state of a page stays, the name in its text is hidden."""
    from penpal import privacy
    cls = {"id": "c", "students": [{"id": "s", "name": "Read Points"}]}
    a = {"pages": [{"id": "p", "status": "read", "text": "Read fehlt"}], "chat": []}
    shown = privacy.public_assignment(a, cls)["pages"][0]
    assert (shown["status"], shown["text"]) == ("read", f"{privacy.MASK} fehlt")
    card = {"kind": "points", "reason": "Read Points nennt mehr"}
    assert privacy.mask_all(card, privacy._name_parts(cls)) == {"kind": "points", "reason": f"{privacy.MASK} {privacy.MASK} nennt mehr"}


def test_the_log_keeps_its_entries_when_a_pupils_name_is_in_them(world, tmp_path):
    from penpal import notices
    library.create_class("7b", "history", "7", "de-1-6", ["Don Quorbel"])
    notices.add("act_done", {"name": "Don Quorbel"})
    text = notices.export(tmp_path, {"act_done": "Fertig: {name}"}, False, "PenPal").read_text(encoding="utf-8")
    assert "Fertig: " in text and not _leaks(text) and "Don" not in text


def _grey_head(url) -> bool:
    import base64
    import io
    img = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).convert("RGB")
    return img.getpixel((img.width // 2, int(img.height * .05)))[0] < 230


@pytest.mark.parametrize("state", [
    {"text": "", "lines": None, "status": "new", "student_id": None},                       # not read yet
    {"text": "Name: Zyva\nDer Sommer ist heiß.", "lines": None},                            # read without positions, the name misread
    {"text": "Der Sommer ist heiß.", "lines": [{"text": "Der Sommer ist heiß."}]}])
def test_a_photo_without_line_positions_has_its_head_covered(world, state):
    """Whether a name stands there is not known: covered in the list, the preview and the document view (ADR 0014, #242)."""
    api, ref = world["api"], {"kind": "page", "aid": world["aid"], "pid": world["pid"]}
    with library.editing(world["aid"]) as a:
        a["pages"][0].update(state)
    assert _grey_head(api.page_image(world["aid"], world["pid"], 400))
    assert _grey_head(api.photo_thumb(ref, 400)) and _grey_head(api.doc_get(ref)["image"])
    api._session.until = 1e12
    assert not _grey_head(api.page_image(world["aid"], world["pid"], 400))


def test_a_photo_in_the_inbox_that_is_not_read_yet_has_its_head_covered(world):
    ref = {"kind": "inbox", "id": world["api"].inbox_list()[0]["id"]}
    assert _grey_head(world["api"].photo_thumb(ref, 400)) and _grey_head(world["api"].doc_get(ref)["image"])


def test_a_typed_page_without_a_name_is_not_covered(world):
    """A Word file's text is known letter by letter."""
    with library.editing(world["aid"]) as a:
        a["pages"][0].update(typed=True, text="Der Sommer ist heiß.", lines=None)
    assert not _grey_head(world["api"].page_image(world["aid"], world["pid"], 400))


def test_only_the_teachers_input_keeps_the_names_visible(world):
    """While the AI works through a class the window fetches the assignment after every work – nobody may be there (#242)."""
    import time
    api = world["api"]
    assert api.unlock("4711")["ok"]
    api._session.until = soon = time.time() + 60
    api.get_assignment(world["aid"])
    assert api._session.until == soon
    api.teacher_active()                       # a key, a click, the wheel
    assert api.privacy_state()["seconds_left"] > 600
    api.lock()
    api.teacher_active()
    assert not api.privacy_state()["private"]  # never unlocks


def test_running_text_loses_whole_names_only_and_file_names_every_name(world):
    from penpal import privacy
    parts = ["Erk", "Tim", "Lena"]
    say = lambda s: privacy.mask_shown(s, parts)  # noqa: E731
    assert say("Der Verkehr stimmt, übereinstimmend. Tim und Lenas Text.") == "Der Verkehr stimmt, übereinstimmend. ▇▇▇ und ▇▇▇ Text."
    for f in ("LenaSchmidt.jpg", "Bio_Lena_7b", "SchmidtLena", "scans/lena2.png"):
        assert "lena" not in say(f"Gelesen: {f}").lower()


def test_a_title_naming_a_pupil_of_another_class_is_hidden(world):
    other = library.create_class("7c", "history", "7", "de-1-6", ["Vuxo Lerbin"])
    a = library.create_assignment(other["id"], f"Nachtest {FIRST}", "", {"blocks": []})
    world["api"]._session.lock()
    titles = [x["title"] for c in world["api"].list_classes() for x in c["assignments"]] + [world["api"].get_assignment(a["id"])["title"]]
    assert "Nachtest ▇▇▇" in titles and not _leaks(titles)


def test_the_cover_fits_the_picture_that_is_shown(world):
    """Lines read on the straightened picture say nothing about places on the original: there the head is covered."""
    from penpal import photos
    ref = {"kind": "page", "aid": world["aid"], "pid": world["pid"]}
    orig = photos.original_path(ref)
    Image.new("RGB", (200, 200), "white").save(orig.with_name("better.jpg"))
    with library.editing(world["aid"]) as a:
        page = next(p for p in a["pages"] if p["id"] == world["pid"])
        page.update(enhanced="better.jpg", use_enhanced=True, enhance_angle=2.0)
        page["lines"][0]["box"] = [0, .6, 1, .7]
    box = lambda: photos.resolve(ref)[0]["lines"][0]["box"]  # noqa: E731
    api = world["api"]
    api.doc_use_enhanced(ref, False)
    assert box() is None
    api._session.lock()
    assert _grey_head(api.page_image(world["aid"], world["pid"], 400))
    api.doc_use_enhanced(ref, True)
    assert box() == [0, .6, 1, .7]


def test_a_deleted_class_leaves_the_saved_states_too(world):
    import io
    import zipfile
    from penpal import vault
    other = library.create_class("7c", "history", "7", "de-1-6", ["Vuxo Lerbin"])
    library.snapshot("daily")
    world["api"]._session.until = 1e12
    cid = library.get_assignment(world["aid"])["class_id"]
    folder = library.class_dir(cid).name
    world["api"].delete_class(cid)
    [state] = library._snap_root().glob("*.zip")
    with zipfile.ZipFile(io.BytesIO(vault.read_bytes(state))) as z:
        assert z.testzip() is None and not [n for n in z.namelist() if n.startswith(folder)]
        assert any(n.startswith(library.class_dir(other["id"]).name) for n in z.namelist())
