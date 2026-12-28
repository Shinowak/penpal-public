"""Text the teacher typed or corrected is never overwritten or lost without being told (#234). Tested through the window's
functions; the AI's answers are given, invented data only."""
import copy

import pytest
from PIL import Image

from penpal import assess, library, ollama, photos, transcribe
from penpal.pipeline import Runner

SILENT = lambda **kw: None  # noqa: E731


def _reads(monkeypatch, text, then=lambda: None):
    """The AI reads this text on every page; `then` happens while it reads."""
    def read(*x, **kw):
        then()
        return {"text": text, "lines": [{"text": text, "box": [0, 0, 1, .1]}], "flag": None}
    monkeypatch.setattr(transcribe, "read_page_lines", read)


@pytest.fixture
def api(sandbox, monkeypatch):
    from penpal.app import Api
    _reads(monkeypatch, "gelesen")
    monkeypatch.setattr(ollama, "chat_json", lambda *x, **kw: {})  # nothing is found afterwards
    monkeypatch.setattr(Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(Runner, "model", lambda self: "fake")
    monkeypatch.setattr(Runner, "read_model", lambda self, keep=True: "fake")
    api = Api()
    monkeypatch.setattr(api._runner, "submit", lambda kind, label, fn, *args, **kw: fn(SILENT, *args) or "job")
    return api


@pytest.fixture
def work(api):
    """(assignment id, pupil id) of a class with one pupil."""
    c = library.create_class("7a", "history", "7", "de-1-6", ["Anna Berg"])
    return library.create_assignment(c["id"], "KA", "", {"blocks": []})["id"], c["students"][0]["id"]


def _photo(path, size=(300, 400)):
    Image.new("RGB", size, "white").save(path)
    return str(path)


def _pages(aid, tmp_path, n, **fields):
    out = []
    with library.editing(aid) as a:
        for i in range(n):
            f = tmp_path / f"add{i}.jpg"
            _photo(f)
            p = library.add_page(a, f, f.read_bytes())
            p.update(fields)
            out.append(p["id"])
    return out


def _page(aid, pid):
    return next(p for p in library.get_assignment(aid)["pages"] if p["id"] == pid)


def _said(aid, key):
    return [x["p"]["n"] for x in library.get_assignment(aid).get("ai_log", []) if x["key"] == key]


# ---------------------------------------------------------------- typed into a page

def test_text_typed_into_an_unread_page_is_the_pupils_text_and_not_read_over(api, work, tmp_path):
    aid, sid = work
    pid, = _pages(aid, tmp_path, 1, student_id=sid, sorted_by="teacher")
    api.doc_save({"kind": "page", "aid": aid, "pid": pid}, {"text": "von Hand getippt"})
    assert library.get_assignment(aid)["submissions"][sid]["transcript"] == "von Hand getippt"
    api._runner.transcribe_pages(SILENT, aid)  # the next upload reads what is still unread
    assert _page(aid, pid)["text"] == "von Hand getippt"


def test_a_page_whose_typed_text_was_emptied_is_still_unread(api, work, tmp_path):
    aid, sid = work
    pid, = _pages(aid, tmp_path, 1, student_id=sid, sorted_by="teacher")
    ref = {"kind": "page", "aid": aid, "pid": pid}
    api.doc_save(ref, {"text": "vertippt"})
    api.doc_save(ref, {"text": ""})
    api._runner.transcribe_pages(SILENT, aid)
    assert _page(aid, pid)["text"] == "gelesen"


@pytest.mark.parametrize("reader", ["ai", "turbo"])
def test_text_typed_while_the_page_is_being_read_stays_and_the_teacher_is_told(api, work, tmp_path, monkeypatch, reader):
    from penpal import readers
    aid, sid = work
    pid, = _pages(aid, tmp_path, 1, student_id=sid, sorted_by="teacher")

    def typing(*x):
        api.doc_save({"kind": "page", "aid": aid, "pid": pid}, {"text": "von Hand getippt"})
        return {"text": "gelesen", "lines": [], "conf": 1}
    _reads(monkeypatch, "gelesen", typing)
    monkeypatch.setattr(Runner, "fast_reader", staticmethod(lambda: "turbo" if reader == "turbo" else None))
    monkeypatch.setattr(readers, "turbo_read", typing)
    api._runner.transcribe_pages(SILENT, aid)
    assert _page(aid, pid)["text"] == "von Hand getippt"
    assert _said(aid, "act_reread_kept") == [1]


@pytest.mark.parametrize("corrected", [True, False])
def test_a_page_the_other_lane_read_first_keeps_that_text_and_only_a_correction_is_told(api, work, tmp_path, monkeypatch, corrected):
    from penpal import readers
    aid, sid = work
    pid, = _pages(aid, tmp_path, 1, student_id=sid, sorted_by="teacher")

    def turbo(*x):
        with library.editing(aid) as a:  # the other lane is faster …
            a["pages"][0].update(text="falsch", status="read", read_by="turbo", readings={"turbo": "falsch"}, lines=[{"text": "falsch", "box": [0, 0, 1, .1]}])
        if corrected:  # … and the teacher has already corrected it
            api.save_lines(aid, pid, [{"text": "von mir", "box": [0, 0, 1, .1]}])
        return {"text": "turbo", "lines": [], "conf": 1}
    monkeypatch.setattr(Runner, "fast_reader", staticmethod(lambda: "turbo"))
    monkeypatch.setattr(readers, "turbo_read", turbo)
    monkeypatch.setattr(api._runner, "submit", lambda *a, **kw: None)  # not yet: the AI's own reading afterwards (#301)
    api._runner.transcribe_pages(SILENT, aid)
    assert _page(aid, pid)["text"] == ("von mir" if corrected else "falsch")
    assert _said(aid, "act_reread_kept") == ([1] if corrected else [])


@pytest.fixture
def queue(api, monkeypatch):
    """Jobs wait until they are taken from the list: queue.pop(0)()."""
    waiting = []
    r = api._runner

    def submit(kind, label, fn, *args, **kw):
        task = r._task("t", kind, label, fn, args)  # with the time of the click

        def run():
            r.current = task
            try:
                fn(SILENT, *args)
            finally:
                r.current = None
        waiting.append(run)
        return "job"
    monkeypatch.setattr(r, "submit", submit)
    return waiting


@pytest.mark.parametrize("typed", [True, False])
def test_text_typed_while_the_reading_waits_after_an_import_stays_and_the_teacher_is_told(api, work, tmp_path, monkeypatch, queue, typed):
    from penpal import readers
    aid, sid = work
    # the fast reader cannot read the page: the AI is to read it later
    monkeypatch.setattr(Runner, "fast_reader", staticmethod(lambda: "turbo"))

    def broken(*x):
        raise RuntimeError("no text")
    monkeypatch.setattr(readers, "turbo_read", broken)
    api._runner.import_fast(SILENT, aid, [_photo(tmp_path / "neu.jpg")], sid)
    pid = library.get_assignment(aid)["pages"][0]["id"]
    if typed:
        api.doc_save({"kind": "page", "aid": aid, "pid": pid}, {"text": "von Hand getippt"})
    while queue:
        queue.pop(0)()
    assert _page(aid, pid)["text"] == ("von Hand getippt" if typed else "gelesen")
    assert _said(aid, "act_reread_kept") == ([1] if typed else [])


@pytest.mark.parametrize("later", ["nothing", "corrected", "checked"])
def test_one_page_read_again_keeps_only_what_the_teacher_did_after_the_click(api, work, tmp_path, queue, later):
    aid, sid = work
    pid, = _pages(aid, tmp_path, 1, student_id=sid, sorted_by="teacher")
    ref = {"kind": "page", "aid": aid, "pid": pid}
    api.doc_save(ref, {"text": "getippt"})
    api.reread_page(aid, pid)
    if later == "corrected":
        api.doc_save(ref, {"text": "korrigiert"})
    elif later == "checked":
        api.set_checked(aid, sid, True)
    queue.pop(0)()
    assert _page(aid, pid)["text"] == {"nothing": "gelesen", "corrected": "korrigiert", "checked": "getippt"}[later]
    assert _said(aid, "act_reread_kept") == ([] if later == "nothing" else [1])


def test_the_whole_class_read_again_leaves_a_typed_page_alone_and_the_teacher_is_told(api, work, tmp_path):
    aid, sid = work
    typed, read = _pages(aid, tmp_path, 2, student_id=sid, sorted_by="teacher")
    api.doc_save({"kind": "page", "aid": aid, "pid": typed}, {"text": "von Hand getippt"})
    api._runner.transcribe_pages(SILENT, aid)
    assert _page(aid, read)["text"] == "gelesen" and api.get_assignment(aid)["reread"] == {"open": 1, "checked": 0}
    assert api.reread_all(aid, True) == {"ok": True, "n": 1}
    assert _page(aid, typed)["text"] == "von Hand getippt" and _said(aid, "act_reread_kept") == [1]


def test_the_context_check_only_suggests_changes_to_a_typed_page(api, work, tmp_path, monkeypatch):
    aid, sid = work
    pid, = _pages(aid, tmp_path, 1, student_id=sid, sorted_by="teacher")
    api.doc_save({"kind": "page", "aid": aid, "pid": pid}, {"text": "Die Olive wächst dort"})
    monkeypatch.setattr(assess, "context_fixes", lambda *a, **k: [{"wrong": "Olive", "right": "Oliven", "why": ""}])
    api._runner.fix_from_context(SILENT, aid)
    p = _page(aid, pid)
    assert p["text"] == "Die Olive wächst dort" and [f["applied"] for f in p["context_fixes"]] == [False]


# ---------------------------------------------------------------- tasks and expectations (#244)

@pytest.fixture
def tasks(api, work):
    """An assignment with two tasks; tasks.type(A1={...}) is what the teacher types into them, tasks() what they say."""
    aid, _ = work
    with library.editing(aid) as a:
        a["template"] = {"teacher_focus": "x", "blocks": [{"id": "b", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"}, "parts": [
            {"id": i, "title": "", "max": 6, "task": "Nenne …", "expectations": "• alt"} for i in ("A1", "A2")]}]}

    def type_in(**fields):
        base = library.get_assignment(aid)["template"]
        new = copy.deepcopy(base)
        for p in library.parts(new):
            p.update(fields.get(p["id"], {}))
        api.update_assignment(aid, {"template_base": base, "template": new})
    says = lambda k="expectations": [p.get(k) for p in library.parts(library.get_assignment(aid)["template"])]  # noqa: E731
    return aid, type_in, says


def _tasks_kept(aid):
    return [x["p"]["tasks"] for x in library.get_assignment(aid).get("ai_log", []) if x["key"] == "act_tasks_typed"]


@pytest.mark.parametrize("overwrite", [True, False])
@pytest.mark.parametrize("when", ["while the job waits", "while the draft is written"])
def test_expectations_typed_after_asking_for_a_draft_stay_and_the_teacher_is_told(api, tasks, monkeypatch, queue, when, overwrite):
    aid, type_in, says = tasks
    if not overwrite:
        type_in(A1={"expectations": ""}, A2={"expectations": ""})
    typing = lambda: type_in(A1={"expectations": "• von mir"})  # noqa: E731

    def draft(*a, **kw):
        if when == "while the draft is written":
            typing()
        return [{"id": i, "max": 6, "expectations": "• KI", "criteria": []} for i in ("A1", "A2")]
    monkeypatch.setattr(assess, "draft_scheme", draft)
    api.draft_scheme(aid, overwrite)
    if when == "while the job waits":
        typing()
    queue.pop(0)()
    assert says() == ["• von mir", "• KI"] and _tasks_kept(aid) == ["A1"]


def test_a_task_that_only_got_another_label_does_not_count_as_typed(api, tasks, monkeypatch, queue):
    aid, type_in, says = tasks
    monkeypatch.setattr(assess, "draft_scheme", lambda *a, **kw: [{"id": i, "max": 6, "expectations": "• KI", "criteria": []} for i in ("1a", "A2")])
    api.draft_scheme(aid, True)
    type_in(A1={"id": "1a"})
    queue.pop(0)()
    assert says("id") == ["1a", "A2"] and says() == ["• KI", "• KI"] and _tasks_kept(aid) == []


@pytest.mark.parametrize("when", ["while the job waits", "while the file is read"])
def test_what_is_typed_into_a_task_after_uploading_the_file_stays_and_the_teacher_is_told(api, tasks, tmp_path, monkeypatch, queue, when):
    aid, type_in, says = tasks
    typing = lambda: type_in(A1={"expectations": "• von mir"})  # noqa: E731
    f = tmp_path / "eh.txt"
    f.write_text("Erwartungshorizont", encoding="utf-8")

    def scheme(*a, **kw):
        if when == "while the file is read":
            typing()
        return {"parts": [{"id": i, "title": "", "max": 8, "task": "", "expectations": "• Datei"} for i in ("A1", "A2")]}
    monkeypatch.setattr(assess, "read_marking_scheme", scheme)
    api.add_material(aid, str(f))
    if when == "while the job waits":
        typing()
    queue.pop(0)()
    assert says() == ["• von mir", "• Datei"] and says("max") == [8, 8] and _tasks_kept(aid) == ["A1"]


def test_two_files_one_after_the_other_both_count(api, tasks, tmp_path, monkeypatch, queue):
    aid, _, says = tasks
    for n, points in (("a", 8), ("b", 9)):
        f = tmp_path / f"{n}.txt"
        f.write_text(str(points), encoding="utf-8")
        api.add_material(aid, str(f))
    monkeypatch.setattr(assess, "read_marking_scheme", lambda m, text, *a, **kw: {
        "parts": [{"id": i, "title": "", "max": int(text), "task": "", "expectations": "• " + text} for i in ("A1", "A2")]})
    while queue:
        queue.pop(0)()
    assert says("max") == [9, 9] and _tasks_kept(aid) == []  # the first file's values are not the teacher's typing


@pytest.mark.parametrize("typed, task, points, told", [
    ({"task": "Meine Aufgabe"}, "Meine Aufgabe", 6, ["A1"]),  # the teacher's tasks: none are added or changed
    ({"max": 4}, "KI", 4, [])])  # only points: the tasks found are taken, the points stay
def test_tasks_typed_while_quick_marking_works_them_out_stay_and_the_teacher_is_told(api, tasks, tmp_path, monkeypatch, typed, task, points, told):
    aid, type_in, says = tasks
    with library.editing(aid) as a:
        a["title_auto"] = True
    type_in(A1={"task": "", "expectations": ""}, A2={"task": "", "expectations": ""})
    _pages(aid, tmp_path, 1, student_id=library.get_class(library.get_assignment(aid)["class_id"])["students"][0]["id"],
           sorted_by="teacher", text="eins", status="read", context_checked=True)
    api._runner.sort(SILENT, aid)
    monkeypatch.setattr(photos, "for_ai", lambda *a, **kw: "x")

    def infer(*a, **kw):
        type_in(A1=typed)
        api.update_assignment(aid, {"title": "Mein Titel"})
        return {"title": "KI-Titel", "parts": [{"id": "A1", "title": "KI", "max": 10, "task": "KI", "expectations": ""}]}
    monkeypatch.setattr(assess, "infer_tasks", infer)
    monkeypatch.setattr(Runner, "draft_scheme", lambda *a, **kw: None)
    monkeypatch.setattr(Runner, "assess_students", lambda *a, **kw: None)
    api._runner.quickcheck(SILENT, aid, [])
    assert (says("task")[0], says("max")[0]) == (task, points) and _tasks_kept(aid) == told
    assert library.get_assignment(aid)["title"] == "Mein Titel"


def test_a_curriculum_reference_taken_away_while_references_are_looked_for_does_not_come_back(api, work, curriculum, monkeypatch):
    aid, _ = work
    cid = library.get_assignment(aid)["class_id"]
    _plan(cid, "Rom", "Athen")
    ref = lambda t, n: {"title": t, "code": "", "quote": t, "page": n, "doc": "L", "source": "ai"}  # noqa: E731

    def refs(*a, **kw):
        api.update_assignment(aid, {"curriculum_refs": [], "refs_dismissed": ["L|1|Rom"]})
        return [ref("Rom", 1), ref("Athen", 2)]
    monkeypatch.setattr(assess, "suggest_references", refs)
    api._runner.suggest_refs(SILENT, aid)
    assert [r["title"] for r in library.get_assignment(aid)["curriculum_refs"]] == ["Athen"]


# ---------------------------------------------------------------- one line read again (#244)

@pytest.mark.parametrize("when", ["while the job waits", "while the line is read"])
@pytest.mark.parametrize("change, lines, told", [
    (lambda ls: ls[1:], ["ZWEI", "drei"], []),  # another line deleted
    (lambda ls: [ls[0], ls[2]], ["eins", "drei"], [2]),  # this line deleted
    (lambda ls: [ls[0], dict(ls[1], text="von mir"), ls[2]], ["eins", "von mir", "drei"], [2])])
def test_a_line_read_again_goes_only_into_that_line_as_it_was(api, work, tmp_path, monkeypatch, queue, when, change, lines, told):
    aid, sid = work
    pid, = _pages(aid, tmp_path, 1, student_id=sid, sorted_by="teacher", status="read", text="eins\nzwei\ndrei",
                  lines=[{"text": t, "box": [0, i / 10, 1, (i + 1) / 10]} for i, t in enumerate(("eins", "zwei", "drei"))])
    edit = lambda: api.save_lines(aid, pid, change(_page(aid, pid)["lines"]))  # noqa: E731

    def read(*a, **kw):
        if when == "while the line is read":
            edit()
        return {"text": "ZWEI"}
    monkeypatch.setattr(transcribe, "read_page", read)
    api.reread_line(aid, pid, 1)
    if when == "while the job waits":
        edit()
    queue.pop(0)()
    assert [x["text"] for x in _page(aid, pid)["lines"]] == lines and _said(aid, "act_line_kept") == told


# ---------------------------------------------------------------- a text already checked

@pytest.fixture
def checked_page(api, work, tmp_path, monkeypatch):
    """One page read by the Handschrift-Turbo, only the content counts: the AI's words are put in by themselves – unless
    the text is the teacher's. The AI reads 'Oliven' where the page has 'Olive'."""
    aid, sid = work
    pid, = _pages(aid, tmp_path, 1, student_id=sid, sorted_by="teacher", status="read", read_by="turbo",
                  readings={"turbo": "Die Olive wächst dort"}, text="Die Olive wächst dort", lines=[{"text": "Die Olive wächst dort", "box": [0, 0, 1, .1], "conf": .5}])
    api._runner.sort(SILENT, aid)
    monkeypatch.setattr(Runner, "_keep", staticmethod(lambda a: False))
    monkeypatch.setattr(assess, "context_fixes", lambda *a, **k: [])
    _reads(monkeypatch, "Die Oliven wächst dort")
    return aid, sid, pid


def _suggested(aid, sid, pid, text="Die Olive wächst dort"):
    """The text stays – page, lines and pupil's text alike – and the AI's word is shown as a suggestion not applied."""
    a, p = library.get_assignment(aid), _page(aid, pid)
    assert p["text"] == a["submissions"][sid]["transcript"] == text
    assert [(f["wrong"], f["right"], f["applied"]) for f in p["context_fixes"]] == [("Olive", "Oliven", False)]


def test_the_ai_check_puts_its_words_into_an_unchecked_text(api, checked_page):
    aid, sid, pid = checked_page
    api._runner.recheck_pages(SILENT, aid, [pid])
    assert _page(aid, pid)["text"] == "Die Oliven wächst dort"


@pytest.mark.parametrize("when", ["before", "while the AI reads"])
def test_the_ai_check_only_suggests_at_a_checked_text(api, checked_page, monkeypatch, when):
    aid, sid, pid = checked_page
    if when == "before":
        api.set_checked(aid, sid, True)
    else:
        _reads(monkeypatch, "Die Oliven wächst dort", lambda: api.set_checked(aid, sid, True))
    api._runner.recheck_pages(SILENT, aid, [pid])
    _suggested(aid, sid, pid)
    assert [line["text"] for _, _, line in Runner.turbo_lines()] == ["Die Olive wächst dort"]  # what the reader learns from
    api.context_fix(aid, pid, 0, True)  # the teacher takes the suggestion
    assert library.get_assignment(aid)["submissions"][sid]["transcript"] == "Die Oliven wächst dort"


def test_the_ai_check_does_not_take_back_the_teachers_correction(api, checked_page):
    aid, sid, pid = checked_page
    api.save_lines(aid, pid, [{"text": "Die Olive wächst hier", "box": [0, 0, 1, .1]}])  # corrected, not checked yet
    api._runner.recheck_pages(SILENT, aid, [pid])
    p = _page(aid, pid)
    assert p["text"] == "Die Olive wächst hier" and not any(f["applied"] for f in p["context_fixes"])


@pytest.mark.parametrize("corrected", [True, False])
@pytest.mark.parametrize("checked_by_ai", [True, False])
def test_the_context_check_puts_words_in_unless_the_teacher_corrected_the_page(api, checked_page, monkeypatch, corrected, checked_by_ai):
    aid, sid, pid = checked_page
    if checked_by_ai:
        api._runner.recheck_pages(SILENT, aid, [pid])  # PenPal's own fix (Oliven) is no correction by the teacher
        with library.editing(aid) as a:
            a["pages"][0]["context_checked"] = False
    if corrected:
        api.save_lines(aid, pid, [{"text": _page(aid, pid)["text"].replace("wächst", "waechst"), "box": [0, 0, 1, .1]}])
    monkeypatch.setattr(assess, "context_fixes", lambda *a, **k: [{"wrong": "dort", "right": "hier", "why": ""}])
    api._runner.fix_from_context(SILENT, aid)
    p = _page(aid, pid)
    assert p["context_fixes"][-1]["applied"] is not corrected and p["text"].endswith("dort" if corrected else "hier")


def test_the_context_check_only_suggests_when_the_text_was_checked_meanwhile(api, checked_page, monkeypatch):
    aid, sid, pid = checked_page

    def fixes(*a, **k):
        api.set_checked(aid, sid, True)
        return [{"wrong": "Olive", "right": "Oliven", "why": ""}]
    monkeypatch.setattr(assess, "context_fixes", fixes)
    api._runner.fix_from_context(SILENT, aid)
    _suggested(aid, sid, pid)


# ---------------------------------------------------------------- the whole text typed in

def test_the_whole_text_typed_in_stays_when_one_page_is_edited_and_the_teacher_is_told(api, work, tmp_path):
    aid, sid = work
    one, _ = _pages(aid, tmp_path, 2, student_id=sid, sorted_by="teacher", text="gelesen", status="read")
    api._runner.sort(SILENT, aid)
    ref = {"kind": "page", "aid": aid, "pid": one}
    assert api.doc_save(ref, {"text": "erste Seite"}) == {"ok": True, "whole_text_kept": False}
    assert library.get_assignment(aid)["submissions"][sid]["transcript"] == "erste Seite\n\ngelesen"
    api.save_transcript(aid, sid, "ganzer Text von Hand", True)
    assert api.doc_save(ref, {"text": "eine Seite"}) == {"ok": True, "whole_text_kept": True}  # the window says so
    assert library.get_assignment(aid)["submissions"][sid]["transcript"] == "ganzer Text von Hand"
    assert _page(aid, one)["text"] == "eine Seite"


# ---------------------------------------------------------------- photo inbox

def _inbox(api, tmp_path, *names):
    for i, n in enumerate(names):
        api.quick_add([_photo(tmp_path / f"{n}.jpg", (300 + 10 * i, 400))])
    return {Image.open(photos.inbox_path(i)).size[0]: i["id"] for i in photos.inbox()}.values()


def test_reading_the_whole_inbox_leaves_corrected_and_typed_texts_alone(api, tmp_path, monkeypatch):
    corrected, typed, other = _inbox(api, tmp_path, "a", "b", "c")
    api.read_inbox([corrected])
    api.doc_save({"kind": "inbox", "id": corrected}, {"text": "korrigiert"})
    api.doc_save({"kind": "inbox", "id": typed}, {"text": "getippt"})
    said = []
    monkeypatch.setattr(api._runner, "_log", lambda aid, key, tab="", **p: said.append((key, p)))
    api.read_inbox()  # 'Read' with nothing selected
    assert [photos.inbox_item(i)["text"] for i in (corrected, typed, other)] == ["korrigiert", "getippt", "gelesen"]
    assert said == [("act_inbox_kept", {"n": 2})]


def test_a_corrected_photo_selected_on_purpose_is_read_again(api, tmp_path):
    iid, = _inbox(api, tmp_path, "a")
    api.doc_save({"kind": "inbox", "id": iid}, {"text": "korrigiert"})
    api.read_inbox([iid])
    assert photos.inbox_item(iid)["text"] == "gelesen"
    api.read_inbox()  # the new text is the AI's again
    assert photos.inbox_item(iid)["text"] == "gelesen"


def test_a_photo_corrected_while_it_is_read_keeps_the_correction(api, tmp_path, monkeypatch):
    iid, = _inbox(api, tmp_path, "a")
    said = []
    monkeypatch.setattr(api._runner, "_log", lambda aid, key, tab="", **p: said.append((key, p)))
    _reads(monkeypatch, "gelesen", lambda: api.doc_save({"kind": "inbox", "id": iid}, {"text": "korrigiert"}))
    api.read_inbox([iid])
    assert photos.inbox_item(iid)["text"] == "korrigiert" and said == [("act_inbox_kept", {"n": 1})]


def test_a_photo_corrected_while_the_reading_waits_keeps_the_correction(api, tmp_path, monkeypatch):
    iid, = _inbox(api, tmp_path, "a")
    waiting = []
    monkeypatch.setattr(api._runner, "submit", lambda kind, label, fn, *args, **kw: waiting.append((fn, args)) or "job")
    api.read_inbox([iid])
    api.doc_save({"kind": "inbox", "id": iid}, {"text": "korrigiert"})
    (fn, args), = waiting
    fn(SILENT, *args)
    assert photos.inbox_item(iid)["text"] == "korrigiert"


def test_a_text_corrected_in_the_inbox_is_only_given_suggestions_in_the_assignment(api, work, tmp_path, monkeypatch):
    aid, sid = work
    iid, = _inbox(api, tmp_path, "a")
    api.read_inbox([iid])
    api.doc_save({"kind": "inbox", "id": iid}, {"text": "Die Olive wächst dort"})
    api.attach_photos([iid], aid)
    monkeypatch.setattr(assess, "context_fixes", lambda *a, **k: [{"wrong": "Olive", "right": "Oliven", "why": ""}])
    api._runner.fix_from_context(SILENT, aid)
    assert library.get_assignment(aid)["pages"][0]["text"] == "Die Olive wächst dort"


# ---------------------------------------------------------------- an improved photo

@pytest.fixture
def improved(api, tmp_path):
    """A photo in the inbox, sheet on a dark table: improved (cut to the sheet), then read – the line frames fit the cut one."""
    img = Image.new("RGB", (1600, 1600), (40, 30, 20))
    img.paste((250, 250, 250), (500, 400, 1500, 1500))
    f = tmp_path / "tisch.jpg"
    img.save(f)
    api.quick_add([str(f)])
    ref = {"kind": "inbox", "id": photos.inbox()[0]["id"]}
    api.doc_enhance(ref)
    api.read_inbox([ref["id"]])
    return ref


def _size(ref):
    with Image.open(photos.resolve(ref)[1]) as im:
        return im.size


@pytest.mark.parametrize("turned", [0, 90])
def test_an_improved_photo_is_attached_as_shown(api, work, improved, turned):
    aid, _ = work
    api.doc_rotate(improved, turned)
    shown = _size(improved)
    api.attach_photos([improved["id"]], aid)
    p = library.get_assignment(aid)["pages"][0]
    ref = {"kind": "page", "aid": aid, "pid": p["id"]}
    assert p["lines"] and _size(ref) == shown  # the frames – and the covering of a name – fit the photo
    api.doc_use_enhanced(ref, False)  # the original came along
    assert _size(ref) == (1600, 1600)


def test_the_original_chosen_in_the_inbox_stays_chosen(api, work, improved):
    aid, _ = work
    api.doc_use_enhanced(improved, False)
    api.attach_photos([improved["id"]], aid)
    assert _size({"kind": "page", "aid": aid, "pid": library.get_assignment(aid)["pages"][0]["id"]}) == (1600, 1600)


def test_no_copy_stays_behind_when_attaching_fails(api, work, improved, monkeypatch):
    aid, _ = work
    before = photos.inbox()

    def full(*a):
        raise OSError("disk full")
    monkeypatch.setattr(library, "save_assignment", full)
    with pytest.raises(OSError):
        photos.attach([improved["id"]], aid)
    assert photos.inbox() == before and not list((library.assignment_dir(aid) / "pages").glob("*.jpg"))


# ---------------------------------------------------------------- corrected curriculum entries

@pytest.fixture
def curriculum(api, tmp_path, monkeypatch):
    """(fetch, items, class id): fetch(text) gets the official curriculum with this text and returns the steps reported."""
    from penpal import syllabi
    c = library.create_class("7a", "history", "7", "de-1-6", ["Anna Berg"])
    f = tmp_path / "plan.txt"
    monkeypatch.setattr(syllabi, "find", lambda *a: {"index": "x", "title": "Plan"})
    monkeypatch.setattr(syllabi, "download", lambda *a, **k: {"path": str(f), "url": "u", "retrieved": "2026", "lang": "de"})
    monkeypatch.setattr(assess, "curriculum_index", lambda *a, **k: ([{"title": "Rom", "quote": "Rom", "page": 1, "code": ""}], []))

    def fetch(text):
        f.write_text(text, encoding="utf-8")
        said = []
        api._runner.fetch_curriculum(lambda **kw: said.append(kw), c["id"], "s", "l", "history")
        return [s["step"] for s in said]
    return fetch, lambda: [i["title"] for i in library.get_class(c["id"])["curricula"][0]["items"]], c["id"]


def _correct(api, cid):
    cur = library.get_class(cid)["curricula"][0]
    api.save_curriculum_items(cid, cur["id"], [dict(cur["items"][0], title="Römisches Reich")])
    return cur["id"]


def test_corrected_curriculum_entries_stay_when_the_same_document_is_fetched_again(api, curriculum):
    fetch, items, cid = curriculum
    fetch("Lehrplan")
    _correct(api, cid)
    for _ in range(2):  # … and the time after
        assert "curriculum_edits_kept" in fetch("Lehrplan")
        assert items() == ["Römisches Reich"] and len(library.get_class(cid)["curricula"]) == 1


def _plan(cid, *titles, **more):
    c = library.get_class(cid)
    c["curricula"] = [{"id": "cu", "title": "L", "file": "l.pdf", "hash": "h", "complete": True, **more,
                       "items": [{"title": t, "code": "", "quote": t, "page": n} for n, t in enumerate(titles, 1)]}]
    library.save_class(c)


def _corrects(api, cid):
    """The teacher corrects the 1st entry, deletes the 2nd and adds one."""
    items = api.curriculum_items(cid, "cu")
    api.save_curriculum_items(cid, "cu", [dict(items[0], title="Rom!"), *items[2:], {"title": "Neu", "code": "", "quote": "Neu", "page": 9}])


def _titles(api, cid):
    return [i["title"] for i in api.curriculum_items(cid, "cu")]


def test_curriculum_entries_corrected_while_the_list_is_put_in_order_stay_corrected(api, curriculum, monkeypatch):
    from penpal import curriculum as cur
    _, _, cid = curriculum
    _plan(cid, "Rom", "Athen", "Ägypten")

    def organise(model, items, *a, **kw):
        _corrects(api, cid)
        return [dict(i, kind="topic") if i["title"] != "Ägypten" else dict(i, kind="content", parent=items[1]["uid"]) for i in items[::-1]]
    monkeypatch.setattr(cur, "organise", organise)
    api._runner.organise_curriculum(SILENT, cid, "cu")
    got = api.curriculum_items(cid, "cu")
    assert [(i["title"], i.get("kind"), i.get("parent")) for i in got] == [
        ("Ägypten", "content", None), ("Rom!", "topic", None), ("Neu", None, None)]  # in order – with every correction


@pytest.mark.parametrize("paused", [False, True])
@pytest.mark.parametrize("before", [(), ("Rom", "Athen", "Ägypten")])
def test_curriculum_entries_corrected_while_the_document_is_read_stay(api, curriculum, monkeypatch, before, paused):
    _, _, cid = curriculum
    _plan(cid, *before, complete=bool(before))
    (library.class_dir(cid) / "curriculum" / "l.pdf.pages.json").write_text("[]", encoding="utf-8")
    monkeypatch.setattr(Runner, "organise_curriculum", lambda *a: None)
    found = [{"title": t, "code": "", "quote": t, "page": n} for n, t in enumerate(("Rom", "Athen", "Ägypten"), 1)]

    def index(m, pages, on_piece=None, start=None, **kw):
        if start is None:
            on_piece({"piece": 1, "pieces": 2, "items": [], "skipped": []})
            if before:
                _corrects(api, cid)
            else:
                api.save_curriculum_items(cid, "cu", [{"title": "Neu", "code": "", "quote": "Neu", "page": 9}])
            if paused:
                api._runner.pause_flag.set()
                return [], []
        return [dict(i) for i in found], []
    monkeypatch.setattr(assess, "curriculum_index", index)
    said = []
    say = lambda **kw: said.append(kw["step"])  # noqa: E731
    api._runner.reindex_curriculum(say, cid, "cu")
    if paused:
        api._runner.pause_flag.clear()
        api._runner.reindex_curriculum(say, cid, "cu", True)
    assert _titles(api, cid) == (["Rom!", "Ägypten", "Neu"] if before else ["Rom", "Athen", "Ägypten", "Neu"])
    assert library.get_class(cid)["curricula"][0]["edited"] and "curriculum_edits_replaced" not in said


def test_a_new_curriculum_document_replaces_the_corrections_and_the_teacher_is_told(api, curriculum):
    fetch, items, cid = curriculum
    assert "curriculum_edits_replaced" not in fetch("Lehrplan")
    _correct(api, cid)
    assert "curriculum_edits_replaced" in fetch("Lehrplan, neue Ausgabe")
    assert items() == ["Rom"]


def test_reading_the_competences_again_says_that_the_corrections_were_replaced(api, curriculum):
    fetch, items, cid = curriculum
    fetch("Lehrplan")
    cur_id, said = _correct(api, cid), []
    api._runner.reindex_curriculum(lambda **kw: said.append(kw["step"]), cid, cur_id)
    assert items() == ["Rom"] and "curriculum_edits_replaced" in said


@pytest.mark.parametrize("how", ["fails", "is stopped"])
def test_the_corrected_list_stays_until_the_new_document_is_read(api, curriculum, monkeypatch, how):
    fetch, _, cid = curriculum
    fetch("Lehrplan")
    _correct(api, cid)
    works = assess.curriculum_index

    def broken(*a, **k):
        if how == "fails":
            raise ollama.OllamaError("err_ollama", "gone")
        api._runner.cancel_flag.set()
        return [], []
    monkeypatch.setattr(assess, "curriculum_index", broken)
    said = []
    try:
        said = fetch("Lehrplan, neue Ausgabe")
    except ollama.OllamaError:
        pass
    api._runner.cancel_flag.clear()
    curs = library.get_class(cid)["curricula"]
    assert [[i["title"] for i in c["items"]] for c in curs] == [["Römisches Reich"], []] and "curriculum_edits_replaced" not in said
    monkeypatch.setattr(assess, "curriculum_index", works)
    api._runner.reindex_curriculum(lambda **kw: said.append(kw["step"]), cid, curs[1]["id"])  # 'Read again'
    left = library.get_class(cid)["curricula"]
    assert [[i["title"] for i in c["items"]] for c in left] == [["Rom"]] and said.count("curriculum_edits_replaced") == 1
    assert len(list((library.class_dir(cid) / "curriculum").iterdir())) == 2  # the old document's files are gone too


@pytest.mark.filterwarnings("error::DeprecationWarning")
@pytest.mark.parametrize("tilt", [-4, 0, 2.5])
def test_a_tilted_sheet_is_straightened_by_its_writing_lines(tmp_path, tilt):
    img = Image.new("L", (1240, 1754), 235)
    for y in range(200, 1500, 50):
        for x in range(200, 1000, 90):
            img.paste(40, (x, y, x + 70, y + 14))
    f = tmp_path / "sheet.png"
    img.rotate(tilt, fillcolor=235).convert("RGB").save(f)
    assert photos.enhance(f, crop=False)[1] == -tilt
