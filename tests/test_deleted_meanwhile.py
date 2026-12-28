"""A page or an inbox photo the teacher deletes (or moves) while it waits in a job is skipped: the job goes on with the rest
(#235). The AI's answers are given; invented data only."""
import pytest
from PIL import Image

from penpal import assess, feedback_blocks, handwriting, library, ollama, photos, pipeline, readers, transcribe
from penpal.pipeline import Runner

SILENT = lambda **kw: None  # noqa: E731


@pytest.fixture
def meanwhile(monkeypatch):
    """The AI is a stand-in. What a test puts in here happens once, during the first request of the job."""
    todo = []

    def gives(answer):
        def ask(*x, **kw):
            while todo:
                todo.pop()()
            return answer()
        return ask
    read = lambda: {"text": "gelesen", "lines": [{"text": "gelesen", "box": [0, 0, 1, .1]}], "flag": None, "conf": .5}  # noqa: E731
    for where, name, answer in ((transcribe, "read_page", read), (transcribe, "read_page_lines", read), (readers, "turbo_read", read),
                                (Runner, "_turbo_ask", lambda: {"ok": True, "lines": []}), (assess, "context_fixes", list),
                                (feedback_blocks, "write", lambda: {"x": "Text"}), (handwriting, "features", lambda: None)):
        monkeypatch.setattr(where, name, gives(answer))
    monkeypatch.setattr(readers, "second_reader", lambda *a, **k: "party")
    monkeypatch.setattr(readers, "finish", lambda lines: {"text": "gelesen"})
    monkeypatch.setattr(readers, "reading_model", lambda: None)
    monkeypatch.setattr(feedback_blocks, "ai_blocks", lambda *a: ["x"])
    monkeypatch.setattr(ollama, "chat_json", lambda *x, **kw: {})
    monkeypatch.setattr(ollama, "unload_used", lambda *x, **kw: None)
    monkeypatch.setattr(Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(Runner, "model", lambda self: "fake")
    monkeypatch.setattr(Runner, "read_model", lambda self, keep=True: "fake")
    return todo


@pytest.fixture
def api(sandbox, meanwhile, monkeypatch):
    from penpal.app import Api
    api = Api()
    monkeypatch.setattr(api._runner, "submit", lambda *a, **kw: "job")  # what a job queues after itself does not run here
    return api


@pytest.fixture
def work(api, tmp_path):
    """(assignment, pupils, pages): two pages of Anna, one of Ben."""
    c = library.create_class("7a", "history", "7", "de-1-6", ["Anna Berg", "Ben Kurz"])
    a = library.create_assignment(c["id"], "KA", "", {"blocks": []})
    anna, ben = (s["id"] for s in c["students"])
    f = tmp_path / "p.jpg"
    Image.new("RGB", (300, 400), "white").save(f)
    for sid in (anna, anna, ben):
        library.add_page(a, f, f.read_bytes()).update(student_id=sid, sorted_by="teacher")
    library.save_assignment(a)
    return a["id"], (anna, ben), [p["id"] for p in a["pages"]]


def _pages(aid, **fields):
    with library.editing(aid) as a:
        for p in a["pages"]:
            p.update(fields)
        Runner._rebuild_transcripts(a)


READ = {"text": "alt", "status": "read", "read_by": "turbo", "lines": [{"text": "alt", "box": [0, 0, 1, .1], "conf": .1}],
        "context_checked": False}


@pytest.mark.parametrize("job, pages, done", [
    ("transcribe_pages", {}, "text"), ("transcribe_pages: names first", {}, "text"), ("transcribe_pages: fast reader", {}, "text"),
    ("recheck_pages", READ, "text"), ("fix_from_context", READ, "context_checked"), ("second_read", READ, "second_read"),
    ("sort", READ, "text")])
def test_a_page_deleted_while_it_waits_is_skipped(api, work, meanwhile, monkeypatch, job, pages, done):
    aid, (anna, ben), pids = work
    job, _, how = job.partition(": ")
    monkeypatch.setattr(pipeline, "NAMES_FIRST_FROM", 0 if how == "names first" else 9)
    monkeypatch.setattr(Runner, "fast_reader", staticmethod(lambda: "turbo" if how == "fast reader" else None))
    _pages(aid, **pages, **({"student_id": anna} if job == "second_read" else {}))
    meanwhile.append(lambda: api.delete_page(aid, pids[1]))
    log = {"recheck_pages": "act_recheck_taken", "second_read": "act_second_done"}.get(job)
    more = {"recheck_pages": [pids], "second_read": [anna]}.get(job, [])
    getattr(api._runner, job)(SILENT, aid, *more)
    a = library.get_assignment(aid)
    left = a["pages"]
    assert not log or [x["p"]["n"] for x in a["ai_log"] if x["key"] == log] == [2]  # the pages really looked at
    assert not meanwhile and [p["id"] for p in left] == [pids[0], pids[2]] and all(p.get(done) for p in left)


def test_a_page_deleted_between_two_of_its_unsure_lines_does_not_end_the_check(api, work, meanwhile):
    aid, _, pids = work
    box = lambda i: [0, i / 10, 1, (i + 1) / 10]  # noqa: E731
    lines = [{"text": "alt", "box": box(i), "conf": .1 if i < 2 else 1} for i in range(9)]
    _pages(aid, **READ | {"lines": lines, "read_by": "apple"})  # only the unsure lines are read again
    meanwhile.append(lambda: api.delete_page(aid, pids[0]))
    api._runner.recheck_pages(SILENT, aid, pids)
    a = library.get_assignment(aid)
    assert [p["rechecked"] for p in a["pages"]] == [{"lines": 2, "of": 9}] * 2
    assert [x["p"]["n"] for x in a["ai_log"] if x["key"] == "act_recheck_done"] == [2]


def test_a_pupil_whose_pages_were_deleted_is_skipped_when_more_feedback_is_written(api, work, meanwhile):
    aid, (anna, ben), pids = work
    _pages(aid, **READ)
    with library.editing(aid) as a:
        for s in a["submissions"].values():
            s["assessment"] = {"parts": {}, "feedback": {}}
    meanwhile.append(lambda: [api.delete_page(aid, p) for p in pids[2:]])
    said = []
    api._runner.write_feedback_blocks(lambda **kw: said.append(kw), aid)
    assert said[-1]["step"] == "blocks_done" and said[-1]["n"] == 1
    subs = library.get_assignment(aid)["submissions"]
    assert subs[anna]["assessment"]["feedback"] == {"x": "Text"} and not subs[ben].get("assessment")


@pytest.mark.parametrize("gone", ["deleted", "attached"])
def test_an_inbox_photo_that_is_gone_is_skipped(api, work, meanwhile, tmp_path, gone):
    files = [tmp_path / f"{i}.jpg" for i in range(3)]
    for i, f in enumerate(files):
        Image.new("RGB", (300 + i, 400), "white").save(f)
    api.quick_add([str(f) for f in files])
    ids = [i["id"] for i in photos.inbox()]
    meanwhile.append(lambda: api.delete_inbox([ids[1]]) if gone == "deleted" else api.attach_photos([ids[1]], work[0]))
    api._runner.read_inbox(SILENT, ids)
    assert [(i["id"], i["text"]) for i in photos.inbox()] == [(ids[0], "gelesen"), (ids[2], "gelesen")]
