"""Closing PenPal while the AI works: the running job (with how far it got) and the waiting ones are kept like a
pause – at the next start they can be continued. Work ahead in the background is not kept."""
from penpal.pipeline import Runner


def test_closing_keeps_the_running_and_waiting_work_for_the_next_start(sandbox):
    r = Runner(lambda e: None)
    run = r._task("t1", "assess", "assess", r.assess_students, ("a1", ["s1", "s2", "s3"]), done=("s1",))
    r.current = run
    # straight into the waiting list (the worker is not woken – it would start them)
    r.q.queue.append(r._task("t2", "export", "export", r.export_all, ("a1", ["sheets"])))
    r.q.queue.append(r._task("t3", "prepare", "prepare", r.prepare_assignment, ("a1",), background=True))
    assert r.keep_on_exit(wait=0) == 2
    again = Runner(lambda e: None)   # the next start
    kept = again.paused
    assert [j["fn"] for j in kept] == ["assess_students", "export_all"]
    assert kept[0]["done"] == ["s1"] and kept[0]["on_exit"]
    assert again.paused_info()[0]["on_exit"]


def test_closing_with_nothing_running_keeps_nothing(sandbox):
    r = Runner(lambda e: None)
    assert r.keep_on_exit(wait=0) == 0 and not r.paused


def test_an_import_halted_halfway_goes_on_without_doubles_or_gaps(sandbox, tmp_path):
    from PIL import Image
    from penpal import library
    files = []
    for n in range(3):
        f = tmp_path / f"seite{n}.jpg"
        Image.new("RGB", (400, 600), "white").save(f)
        files.append(str(f))
    c = library.create_class("7a", "history", "7", "de-1-6", ["Lena"])
    aid = library.create_assignment(c["id"], "KA", "", {})["id"]
    r = Runner(lambda e: None)
    r.current = r._task("t1", "photos", "photos", r.import_photos, (aid, files))
    calls = {"n": 0}

    def stop_after_two():
        calls["n"] += 1
        return calls["n"] > 2          # the 3rd file: PenPal is being closed
    r.cancelled = stop_after_two
    r._import(lambda **kw: None, aid, files)
    assert len(library.get_assignment(aid)["pages"]) == 2
    assert r.keep_on_exit(wait=0) == 1
    again = Runner(lambda e: None)    # next start: continue with what was kept
    rec = again.paused[0]
    again.current = again._task("t2", rec["kind"], rec["label"], again.import_photos, tuple(rec["args"]), done=rec["done"])
    again._import(lambda **kw: None, aid, files)
    names = sorted(p["original"] for p in library.get_assignment(aid)["pages"])
    assert names == ["seite0.jpg", "seite1.jpg", "seite2.jpg"]   # each once – nothing missing, nothing twice


def test_a_job_halted_while_importing_is_not_taken_for_finished(sandbox, tmp_path):
    """import_photos: the import was cut → the job is continued as an import (the rest of the files), not as
    'read on' – and the same job is never kept twice."""
    from PIL import Image
    from penpal import library
    files = []
    for n in range(2):
        f = tmp_path / f"s{n}.jpg"
        Image.new("RGB", (300, 400), "white").save(f)
        files.append(str(f))
    c = library.create_class("7a", "history", "7", "de-1-6", ["Lena"])
    aid = library.create_assignment(c["id"], "KA", "", {})["id"]
    r = Runner(lambda e: None)
    task = r._task("t1", "photos", "photos", r.import_photos, (aid, files))
    r.current = task
    calls = {"n": 0}

    def stop_after_one():
        calls["n"] += 1
        return calls["n"] > 1
    r.cancelled = stop_after_one
    r.import_photos(lambda **kw: None, aid, files)
    assert task["resume"]["fn"] == "import_photos" and len(library.get_assignment(aid)["pages"]) == 1
    assert r._keep_record(r._record(task)) and not r._keep_record(r._record(task))   # kept once
    assert len(r.paused) == 1
