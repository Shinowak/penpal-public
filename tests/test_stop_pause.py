"""Stop and pause: the AI must stop at once – also while the engine has not answered yet (model loading, a photo
being read) – and a paused job must be taken up again where it was, also after a restart."""
import http.server
import json
import threading
import time

import pytest

from penpal import assess, ollama


class _Slow(http.server.BaseHTTPRequestHandler):
    """An engine that takes its time before the first word (like a model that is still loading)."""
    delay = 30

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        end = time.time() + self.delay
        while time.time() < end and not getattr(self.server, "closing", False):
            time.sleep(0.05)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write(json.dumps({"message": {"content": "{}"}, "done": True}).encode() + b"\n")
        except OSError:
            pass

    def log_message(self, *a):
        pass


@pytest.fixture()
def slow_engine(monkeypatch):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    monkeypatch.setattr(ollama, "OLLAMA_URL", f"http://127.0.0.1:{srv.server_address[1]}")
    yield srv
    srv.closing = True
    srv.shutdown()


def _in_thread(fn):
    out = {}

    def run():
        out["ident"] = threading.get_ident()
        t0 = time.time()
        try:
            fn()
            out["result"] = "finished"
        except ollama.Cancelled:
            out["result"] = "cancelled"
        except Exception as e:  # noqa: BLE001
            out["result"] = repr(e)
        out["secs"] = time.time() - t0
    th = threading.Thread(target=run, daemon=True)
    th.start()
    while "ident" not in out:
        time.sleep(0.01)
    return th, out


def test_stop_while_the_engine_is_silent(slow_engine):
    th, out = _in_thread(lambda: ollama.chat("m", [{"role": "user", "content": "x"}]))
    time.sleep(0.5)  # the request is out, no answer yet
    ollama.abort(out["ident"])
    th.join(3)
    assert out.get("result") == "cancelled" and out["secs"] < 3
    ollama.clear_abort(out["ident"])


def test_stop_while_a_model_loads(slow_engine):
    th, out = _in_thread(lambda: ollama.warm_up("m"))
    time.sleep(0.5)
    ollama.abort(out["ident"])
    th.join(3)
    assert out.get("result") == "cancelled" and out["secs"] < 3
    ollama.clear_abort(out["ident"])


def test_after_a_stop_no_further_call_starts(slow_engine):
    def two_calls():
        try:
            ollama.chat("m", [{"role": "user", "content": "x"}])
        except ollama.OllamaError:  # code that swallows the error must not run into the next call
            pass
        ollama.chat("m", [{"role": "user", "content": "y"}])
    th, out = _in_thread(two_calls)
    time.sleep(0.5)
    ollama.abort(out["ident"])
    th.join(3)
    assert out.get("result") == "cancelled" and out["secs"] < 3
    ollama.clear_abort(out["ident"])


def test_engine_offline_still_reports_an_error():
    with pytest.raises(Exception) as e:
        ollama.chat("m", [{"role": "user", "content": "x"}])
    assert not isinstance(e.value, ollama.Cancelled)


# ---------------------------------------------------------------- pause and resume in the job queue

def _runner():
    from penpal.pipeline import Runner
    events = []
    r = Runner(events.append)
    return r, events


def _wait(cond, secs=5):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_pause_keeps_progress_and_resume_goes_on(sandbox):
    from penpal import pipeline
    r, events = _runner()
    seen = []

    def count(self, report, n):
        for i in range(n):
            if self.done_before(f"step:{i}"):
                continue
            if self.cancelled():
                return
            seen.append(i)
            self.mark_done(f"step:{i}")
            time.sleep(0.05)
    pipeline.Runner.count = count  # a job like the real ones: steps, each saved when finished
    try:
        r.submit("read", "read", r.count, 40)
        assert _wait(lambda: len(seen) >= 3)
        assert r.pause()
        assert _wait(lambda: r.paused and r.current is None)
        stopped_at = len(seen)
        assert stopped_at < 40
        assert _wait(lambda: any(e.get("state") == "paused" for e in events if e.get("type") == "task"))
        rec = json.loads((sandbox["library"] / "paused.json").read_text())  # survives a restart
        assert rec[0]["fn"] == "count" and len(rec[0]["done"]) == stopped_at

        r2, _ = _runner()  # PenPal started again
        assert r2.paused_info()[0]["kind"] == "read"
        assert r2.resume()
        assert _wait(lambda: len(seen) == 40 and r2.current is None)
        assert sorted(seen) == list(range(40))  # nothing done twice, nothing left out
        assert not (sandbox["library"] / "paused.json").exists()
    finally:
        del pipeline.Runner.count


def test_stop_drops_waiting_jobs_and_background_work(sandbox):
    from penpal import pipeline
    r, events = _runner()
    ran = []

    def job(self, report, name):
        ran.append(name)
        while not self.cancelled():
            time.sleep(0.02)
    pipeline.Runner.job = job
    try:
        r.submit("read", "read", r.job, "a")
        r.submit("assess", "assess", r.job, "b")
        assert _wait(lambda: ran == ["a"])
        r.cancel()
        assert _wait(lambda: r.current is None)
        time.sleep(0.2)
        assert ran == ["a"]  # the waiting job did not start after the stop
        assert r.submit("read", "read", r.job, "d")  # the teacher asks again → it runs (a stop does not lock anything)
        assert _wait(lambda: "d" in ran)
        r.cancel()
        assert _wait(lambda: r.current is None)
        assert r.submit("prepare", "prepare", r.job, "c", background=True)  # opening an assignment works ahead again
        assert _wait(lambda: "c" in ran)
        r.cancel()
    finally:
        del pipeline.Runner.job


def test_curriculum_reading_goes_on_after_a_pause(monkeypatch):
    pages = [{"page": i, "text": f"Seite {i} " + "Kompetenz " * 900} for i in range(1, 9)]
    calls = []

    def fake(model, ch, pages, cancel=None, depth=0, **kw):
        calls.append(ch["from"])
        return [{"code": "", "title": f"T{ch['from']}", "quote": f"Seite {ch['from']}", "page": ch["from"]}], True
    monkeypatch.setattr(assess, "_index_chunk", fake)
    saved = []
    stop = {"now": False}
    items, _ = assess.curriculum_index("m", pages, cancel=lambda: stop["now"],
                                       on_piece=lambda st: (saved.append(json.loads(json.dumps(st))), stop.update(now=len(saved) == 2)))
    n = saved[-1]["pieces"]
    assert n > 2 and len(items) == 2
    calls.clear()
    items, _ = assess.curriculum_index("m", pages, start=saved[-1])
    assert len(calls) == n - 2 and len(items) == n  # only the rest was read


def _like(fake, real):
    """A stand-in that is called like the real job and says the same about itself."""
    import inspect
    fake.__name__, fake.about, fake.__signature__ = real.__name__, real.about, inspect.signature(real)


def test_queue_is_visible_and_one_waiting_job_can_be_taken_out(sandbox):
    from penpal import library, pipeline
    r, events = _runner()
    c = library.create_class("S3 HW DE", "human_sciences", "S3", "es-s1-3", ["A"])
    a = library.create_assignment(c["id"], "Klimadiagramm", "2026-11-07", {"blocks": []})
    ran = []

    def job(self, report, *args):
        ran.append(args)
        while not self.cancelled():
            time.sleep(0.02)
    real = pipeline.Runner.assess_students
    _like(job, real)
    pipeline.Runner.assess_students = job
    try:
        r.submit("assess", "assess", r.assess_students, a["id"], ["x", "y", "z"])
        assert _wait(lambda: len(ran) == 1)  # running before the others come – a smaller job waiting beside it goes first
        b = r.submit("read", "read", r.assess_students, a["id"], ["q"])
        last = r.submit("curriculum", "curriculum", r.organise_curriculum, c["id"], "cu1")
        q = r.queue_info()
        assert [j["state"] for j in q] == ["running", "waiting", "waiting"]
        assert q[0]["context"] == "S3 HW DE · Klimadiagramm" and q[0]["count"] == 3
        assert q[2]["context"] == "S3 HW DE"
        assert r.remove(b) and len(r.queue_info()) == 2
        assert any(e.get("type") == "queue" for e in events)
        r.remove(last)
        r.cancel()
    finally:
        pipeline.Runner.assess_students = real


# ---------------------------------------------------------------- order of the queue: small first, teacher decides

def _busy_runner(monkeypatch):
    """A runner whose worker is busy, and jobs named like the real ones (the size comes from the name)."""
    from penpal import pipeline
    gate = threading.Event()

    def block(self, report):
        gate.wait(5)

    def organise_curriculum(self, report, x):
        pass

    def read_line(self, report, x):
        pass

    def assess_students(self, report, a, ids):
        pass
    for f in (block, organise_curriculum, read_line, assess_students):
        if f is not block:
            _like(f, getattr(pipeline.Runner, f.__name__))
        monkeypatch.setattr(pipeline.Runner, f.__name__, f, raising=False)
    r, _ = _runner()
    r.submit("x", "x", r.block)
    assert _wait(lambda: r.current is not None)
    return r, gate


def _waiting(r):
    return [j["id"] for j in r.queue_info() if j["state"] == "waiting"]


def test_small_jobs_go_first_but_a_moved_job_keeps_its_place(sandbox, monkeypatch):
    r, gate = _busy_runner(monkeypatch)
    try:
        big = r.submit("curr", "curr", r.organise_curriculum, "c1")
        mid = r.submit("assess", "assess", r.assess_students, "a1", ["s1", "s2", "s3"])
        small = r.submit("read", "read", r.read_line, "p1")
        assert _waiting(r) == [small, mid, big]                      # rule: small before large
        assert r.move(big, 0) and _waiting(r) == [big, small, mid]   # the teacher wants the curriculum first
        small2 = r.submit("read", "read", r.read_line, "p2")
        assert _waiting(r) == [big, small, small2, mid]              # new jobs never jump in front of it
    finally:
        gate.set()


def test_without_the_rule_jobs_wait_in_the_order_they_came(sandbox, monkeypatch):
    from penpal import config
    config.update(queue_small_first=False)
    r, gate = _busy_runner(monkeypatch)
    try:
        big = r.submit("curr", "curr", r.organise_curriculum, "c1")
        small = r.submit("read", "read", r.read_line, "p1")
        assert _waiting(r) == [big, small]
        config.update(queue_small_first=True)                        # switched on: lined up again
        r.resort()
        assert _waiting(r) == [small, big]
    finally:
        gate.set()


def test_the_same_job_twice_is_taken_once_with_a_note(sandbox, monkeypatch):
    r, gate = _busy_runner(monkeypatch)
    events = []
    r.emit = events.append
    try:
        first = r.submit("read", "read", r.read_line, "p1")
        again = r.submit("read", "read", r.read_line, "p1")          # pressed twice
        other = r.submit("read", "read", r.read_line, "p2")
        assert again == first and other != first
        assert _waiting(r) == [first, other]
        assert any(e.get("type") == "notice" and e["key"] == "jq_dup" and e["state"] == "waiting" for e in events)
    finally:
        gate.set()


def test_a_running_reading_is_asked_again_for_a_second_batch_but_a_double_click_stays_one_job():
    """transcribe_pages fixes its pages when it starts: photos attached while it runs need a second run.
    Other jobs asked again while they run stay one job (double click)."""
    from penpal.pipeline import Runner
    go = threading.Event()
    started = threading.Event()

    def transcribe_pages(report, aid):  # same name as the real job: that is what the queue compares
        started.set()
        go.wait(5)

    def draft_scheme(report, aid):
        started.set()
        go.wait(5)

    r = Runner(lambda e: None)
    try:
        first = r.submit("read", "read", transcribe_pages, "a1")
        assert started.wait(5)
        again = r.submit("read", "read", transcribe_pages, "a1")
        assert again and again != first  # runs once more afterwards for the new photos
        assert r.submit("read", "read", transcribe_pages, "a1") == again  # a third ask: the follow-up covers it
        go.set()
        time.sleep(0.3)
        go.clear(); started.clear()
        one = r.submit("scheme", "scheme", draft_scheme, "a1")
        assert started.wait(5)
        assert r.submit("scheme", "scheme", draft_scheme, "a1") == one
    finally:
        go.set()
