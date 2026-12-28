"""Notices can be looked up (#191): what the teacher must know is kept for the present session and the two before, and the
complete log can be saved as a file – with short labels instead of names."""
import time

import pytest

from penpal import jobs, library, notices, privacy


@pytest.fixture
def w(sandbox, monkeypatch):
    from penpal.app import Api
    for name, v in (("START", time.time()), ("_buffer", []), ("_waiting", []), ("_who", {}), ("_jobs", {}), ("_seen", 0.0),
                    ("_hold", False), ("_classes", (None, []))):
        monkeypatch.setattr(notices, name, v)
    api = Api()
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Lena Schmidt", "Tom Weber"])
    a = library.create_assignment(c["id"], "Zellen", "", {"blocks": []})
    monkeypatch.setattr(api, "open_path", lambda p: None)
    monkeypatch.setattr(api._emit, "q", type("Q", (), {"put": lambda self, ev: None})())
    return type("W", (), {"api": api, "aid": a["id"], "cls": library.get_class(c["id"])})()


def keys(w, i=0):
    return [n["key"] for n in w.api.notices()["sessions"][i]["items"]]


def _job(w, fn, *args):
    """The job as the queue runs it, up to its end."""
    r = w.api._runner
    r.submit("assess", "assess", jobs.about(assignment="aid")(fn), *args)
    end = time.time() + 5
    while (r.busy() or not r.q.empty() or not w.api.notices()["sessions"]) and time.time() < end:
        time.sleep(0.02)


def test_what_a_job_finished_is_a_notice_that_leads_to_its_assignment(w):
    _job(w, lambda report, aid: w.api._runner._log(aid, "act_tasks_kept", "setup", tasks="A2"), w.aid)
    s = w.api.notices()["sessions"][0]
    n = s["items"][0]
    assert s["current"] and (n["key"], n["p"], n["aid"], n["tab"]) == ("act_tasks_kept", {"tasks": "A2"}, w.aid, "setup")
    assert (n["title"], n["class"]) == ("Zellen", "7a") and n["at"] >= notices.START


def test_a_failed_job_and_what_the_ai_noticed_are_notices_small_steps_are_not(w):
    from penpal import ollama

    def job(report, aid):
        report(step="assess", name="Lena Schmidt", i=0, n=1)
        report(step="assess_tokens", tokens=5)
        ollama.notice("nt_all_na", part="A1")
        ollama.notice("nt_loop")  # solved by PenPal itself: only in the log
        raise ollama.OllamaError("err_ollama", "boom")
    _job(w, job, w.aid)
    items = w.api.notices()["sessions"][0]["items"]
    assert [n["key"] for n in items] == ["err_ollama", "nt_all_na"] and items[1]["who"] == "Lena Schmidt"
    assert items[0]["warn"] and (items[0]["job"], items[0]["aid"]) == ("job", w.aid)


def test_unread_until_looked_at(w):
    w.api.add_notice("err_file_busy")
    assert w.api.notices()["unread"] == 1
    w.api.notices_seen()
    assert w.api.notices()["unread"] == 0 and keys(w) == ["err_file_busy"]


def test_the_present_session_and_the_two_before_are_kept(w, monkeypatch):
    for i in range(4):
        monkeypatch.setattr(notices, "START", 1000.0 + i)
        w.api.add_notice(f"err_{i}")
    s = w.api.notices()["sessions"]
    assert [x["items"][0]["key"] for x in s] == ["err_3", "err_2", "err_1"] and [x["current"] for x in s] == [True, False, False]
    assert len(list((library.root() / "hinweise").glob("protokoll-*"))) <= 3


def test_names_are_hidden_in_public_mode(w):
    w.api.add_notice("act_import_fail", {"name": "Lena_Schmidt.jpg"})
    assert w.api.set_pin("4711")["ok"]
    w.api._session.lock()
    assert "Schmidt" not in str(w.api.notices())


def test_a_notice_that_cannot_be_saved_never_stops_the_work(w, monkeypatch):
    monkeypatch.setattr(notices.vault, "write_text", lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    w.api.add_notice("err_file_busy")


def _call(w):
    for ev in ({"ev": "start", "id": "1", "model": "m", "prompt": "Text von Lena Schmidt", "system": "Regeln"},
               {"ev": "text", "id": "1", "text": "x", "think": ""},
               {"ev": "end", "id": "1", "done": True, "tokens": 12, "secs": 3.5, "out": "Antwort an Tom", "think": ""}):
        w.api._emit({"type": "trace", **ev})


def test_the_complete_log_is_saved_without_names(w):
    w.api.add_notice("act_import_fail", {"name": "Lena Schmidt.jpg"}, w.aid)
    _call(w)
    texts = {"act_import_fail": "Datei {name} nicht gelesen"}
    log = open(w.api.save_log(False, texts), encoding="utf-8").read()
    label = {s["name"]: f"S-{w.cls['pseudonyms'][s['id']]:02d}" for s in w.cls["students"]} if w.cls.get("pseudonyms") else {}
    assert "nicht gelesen" in log and "Schmidt" not in log and "S-" in log
    assert "m" in log and "3.5" in log and "Antwort" not in log and "Regeln" not in log  # no pupils' texts unless asked
    full = open(w.api.save_log(True, texts), encoding="utf-8").read()
    assert "Antwort an" in full and "Text von" in full and "Lena" not in full and "Tom" not in full
    assert not label or all(n not in full for n in label)


def test_the_log_with_pupils_texts_needs_private_mode(w):
    from penpal.app import Locked
    assert w.api.set_pin("4711")["ok"]
    w.api._session.lock()
    with pytest.raises(Locked):
        w.api.save_log(True, {})


def test_the_stored_log_is_encrypted_with_everything_else_and_stays_out_of_the_saved_states(w):
    import zipfile

    from penpal import vault
    vault.create_key()
    if not vault.enabled():
        from penpal import config
        config.update(encrypt=True)
    w.api.add_notice("err_file_busy")
    _call(w)
    files = [f for f in (library.root() / "hinweise").rglob("*") if f.is_file()]
    assert len(files) >= 2 and (not vault.enabled() or all(vault.is_encrypted(f) for f in files))
    library.snapshot("test")
    import io
    z = zipfile.ZipFile(io.BytesIO(vault.read_bytes(next(library._snap_root().glob("*.zip")))))
    assert not [n for n in z.namelist() if "protokoll" in n]


# ------------------------------------------------------------------ found in the review

def _stored():
    return "\n".join(notices.vault.read_text(f) for f in (library.root() / "hinweise").rglob("*") if f.is_file())


def _task(w, jid, fn, *args):
    return w.api._runner._task(jid, "x", "x", getattr(w.api._runner, fn), args)


def _events(w, *evs, aid=None):
    """Events as a job sends them to the window, on the thread the queue would use."""
    import threading
    w.api._runner._running[threading.get_ident()] = _task(w, "j1", "assess_students", aid or w.aid, [])
    try:
        for ev in evs:
            w.api._emit(ev)
    finally:
        w.api._runner._running.pop(threading.get_ident(), None)


def test_names_never_reach_the_stored_log_and_leave_the_notices_with_the_class(w):
    w.api._session.until = 1e12
    _events(w, {"type": "task", "id": "j1", "kind": "assess", "state": "running", "step": "assess", "name": "Lena Schmidt"},
            {"type": "trace", "ev": "note", "key": "nt_all_na", "p": {"part": "A1"}})
    w.api.add_notice("act_import_fail", {"name": "Tom_Weber.jpg"})
    _call(w)
    logs = "\n".join(notices.vault.read_text(f) for f in (library.root() / "hinweise").rglob("*.log"))
    assert logs and "Schmidt" not in logs and "Weber" not in logs
    assert w.api.notices()["sessions"][0]["items"][1]["who"] == "Lena Schmidt"
    w.api.delete_class(w.cls["id"])
    assert not any(n in _stored() + str(w.api.notices()) for n in ("Schmidt", "Lena", "Weber"))


def test_names_of_removed_pupils_leave_the_notices(w):
    w.api._session.until = 1e12
    w.api.add_notice("act_import_fail", {"name": "Tom Weber.jpg"}, w.aid)
    w.api.add_notice("act_import_fail", {"name": "Lena Schmidt.jpg"}, w.aid)
    w.api.update_class(w.cls["id"], {"students_text": "Lena Schmidt"})
    assert "Weber" not in _stored() and "Lena Schmidt" in _stored()


def test_the_same_first_name_in_two_classes_never_gets_the_other_pupils_pseudonym(w):
    c = library.create_class("8b", "biology", "8", "de-1-6", ["Lena Braun"])
    b = library.create_assignment(c["id"], "Optik", "", {"blocks": []})
    _events(w, {"type": "trace", "ev": "start", "id": "1", "model": "m", "prompt": "Text von Lena Braun"},
            {"type": "trace", "ev": "end", "id": "1", "done": True, "out": ""}, aid=b["id"])
    full = open(w.api.save_log(True, {}), encoding="utf-8").read()
    n = privacy.pseudonyms(library.get_class(c["id"]))[c["students"][0]["id"]]
    assert f"Text von S-{n:02d}\n" in full and "8b · Optik" in full


def test_the_log_without_the_tick_holds_no_words_of_a_pupil(w):
    _events(w, {"type": "trace", "ev": "note", "key": "nt_quote_dropped", "p": {"part": "A1", "q": "Meine Mutter ist krank"}},
            {"type": "task", "id": "j1", "kind": "assess", "state": "running", "step": "context_fix", "text": "geheimer Satz"},
            {"type": "task", "id": "j1", "kind": "assess", "state": "error", "key": "err_unexpected", "detail": "ValueError('Mein Vater')"})
    texts = {"nt_quote_dropped": "{part}: Zitat {q} verworfen"}
    short = open(w.api.save_log(False, texts), encoding="utf-8").read()
    assert "A1: Zitat … verworfen" in short and not any(x in short for x in ("Mutter", "geheimer", "Vater"))
    w.api._session.until = 1e12
    full = open(w.api.save_log(True, texts), encoding="utf-8").read()
    assert "Meine Mutter ist krank" in full and "Mein Vater" in full


def test_anonymous_marking_names_nobody(w):
    _events(w, {"type": "task", "id": "j1", "kind": "assess", "state": "running", "step": "assess", "name": "Lena Schmidt"},
            {"type": "trace", "ev": "note", "key": "nt_all_na", "p": {"part": "A1"}})
    with library.editing(w.aid) as a:
        a["anonymous"] = True
    assert "Schmidt" not in str(w.api.notices())


def test_notices_that_cannot_be_read_are_neither_overwritten_nor_hidden(w, monkeypatch):
    w.api.add_notice("err_old")
    real = notices.vault.read_text

    def wrong_key(path, *a, **k):
        if path.name == "hinweise.json":
            raise RuntimeError("wrong key")
        return real(path, *a, **k)
    monkeypatch.setattr(notices.vault, "read_text", wrong_key)
    w.api.add_notice("err_new")
    st = w.api.notices()
    assert st["unreadable"] and [n["key"] for n in st["sessions"][0]["items"]] == ["err_new"]
    monkeypatch.setattr(notices.vault, "read_text", real)
    w.api.add_notice("err_later")
    assert keys(w) == ["err_later", "err_new", "err_old"] and not w.api.notices()["unreadable"]


def test_a_damaged_file_is_set_aside_and_the_teacher_is_told(w):
    w.api.add_notice("err_old")
    f = library.root() / "hinweise" / "hinweise.json"
    f.write_text("{broken")
    w.api.add_notice("err_new")
    assert keys(w) == ["err_new", "bell_damaged"] and list(f.parent.glob("hinweise-defekt-*"))


def test_a_failure_outside_the_queue_is_not_blamed_on_the_running_job(w):
    import threading
    w.api._runner.current = _task(w, "j1", "assess_students", w.aid, [])
    try:
        threading.Thread(target=lambda: w.api._emit({"type": "task", "id": "t9", "kind": "turbo_train", "state": "error",
                                                     "key": "err_unexpected"})).start()
        end = time.time() + 2
        while not w.api.notices()["sessions"][0]["items"] and time.time() < end:
            time.sleep(0.01)
    finally:
        w.api._runner.current = None
    n = w.api.notices()["sessions"][0]["items"][0]
    assert (n["job"], n["aid"]) == ("turbo_train", None)


def test_the_present_session_is_shown_even_before_its_first_notice(w, monkeypatch):
    for i in range(3):
        monkeypatch.setattr(notices, "START", 1000.0 + i)
        w.api.add_notice(f"err_{i}")
    monkeypatch.setattr(notices, "START", 2000.0)
    s = w.api.notices()["sessions"]
    assert s[0]["current"] and not s[0]["items"] and [x["start"] for x in s] == [2000.0, 1002.0, 1001.0]


def test_nothing_is_written_while_the_library_moves(w):
    import shutil
    import threading
    me = threading.get_ident()
    w.api._runner._running[me] = _task(w, "j2", "apply_places", {})
    w.api._emit({"type": "task", "id": "j2", "kind": "places", "state": "running"})
    shutil.rmtree(library.root() / "hinweise", ignore_errors=True)
    w.api.add_notice("err_meanwhile")
    _call(w)
    assert not (library.root() / "hinweise").exists()
    w.api._runner._running.pop(me)
    w.api._emit({"type": "task", "id": "j2", "kind": "places", "state": "done"})
    assert "err_meanwhile" in keys(w) and "err_meanwhile" in _stored()


def test_the_log_does_not_grow_without_end_and_the_saved_file_stays_out_of_the_saved_states(w, monkeypatch):
    import io
    import zipfile
    monkeypatch.setattr(notices, "LOG_BYTES", 2000)
    for _ in range(30):
        _call(w)
    files = list((library.root() / "hinweise").rglob("*.log"))
    assert files and sum(f.stat().st_size for f in files) < 4000
    w.api.save_log(False, {})
    library.snapshot("test")
    z = zipfile.ZipFile(io.BytesIO(notices.vault.read_bytes(next(library._snap_root().glob("*.zip")))))
    assert z.namelist() and not [n for n in z.namelist() if "rotokoll" in n]


def test_the_bell_opens_after_an_assignment_was_deleted(w):
    w.api._session.until = 1e12
    _events(w, {"type": "task", "id": "j1", "kind": "assess", "state": "running", "step": "assess", "name": "Lena Schmidt"},
            {"type": "trace", "ev": "note", "key": "nt_all_na", "p": {"part": "A1"}})
    assert w.api.notices()["sessions"][0]["items"][0]["aid"] == w.aid
    w.api.delete_assignment(w.aid)
    n = w.api.notices()["sessions"][0]["items"][0]
    assert (n["aid"], n["title"]) == (None, "")
