"""A text corrected after it was assessed is noticed – and the teacher can keep the assessment or assess again.
A differing word that occurs several times is changed where the readers differ."""
from penpal import library, readers


def _assessed(text="Der Sommer ist heiss"):
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", ["Lena"])
    a = library.create_assignment(c["id"], "KA", "", {"blocks": []})
    sid = c["students"][0]["id"]
    page = library.add_page(a, library.Path("s1.jpg"), b"jpeg")   # work without pages would be emptied on opening
    page.update(student_id=sid, text=text, status="read")
    sub = library.submission(a, sid)
    sub.update(pages=[page["id"]], transcript=text, transcript_status="checked", assessment={"parts": {}, "text_hash": library.text_hash(text)})
    library.save_assignment(a)
    return Api(), a["id"], sid


def test_a_text_corrected_after_assessing_is_noticed_and_can_be_kept(sandbox):
    api, aid, sid = _assessed()
    got = api.get_assignment(aid)
    assert got["text_changed"] == [] and got["submissions"][sid]["assessment"]
    a = library.get_assignment(aid)
    a["submissions"][sid]["transcript"] = "Der Sommer ist heiß und trocken"
    library.save_assignment(a)
    assert api.get_assignment(aid)["text_changed"] == [sid]
    assert api.keep_assessment(aid, [sid])["text_changed"] == []            # looked at: stays as it is


def test_spacing_alone_is_not_a_change(sandbox):
    api, aid, sid = _assessed("Der Sommer\nist heiss")
    a = library.get_assignment(aid)
    a["submissions"][sid]["transcript"] = "Der Sommer ist heiss "
    library.save_assignment(a)
    assert api.get_assignment(aid)["text_changed"] == []


def test_a_word_that_comes_twice_is_changed_where_the_readers_differ():
    from penpal.pipeline import _swap
    text = "Das Klima ist warm. Im Winter ist das Klina mild."
    (f,) = readers.recheck_fixes(text, "Das Klima ist warm. Im Winter ist das Klima mild.", True)
    assert f["wrong"] == "Klina" and text[f["at"]:f["at"] + 5] == "Klina"
    text2 = "Die Stadt Rom liegt am Tiber. Die Stadt Ron ist alt."
    (g,) = readers.recheck_fixes(text2, "Die Stadt Rom liegt am Tiber. Die Stadt Rom ist alt.", True)
    page = {"text": "Ron sagt: Die Stadt Rom liegt am Tiber. Die Stadt Ron ist alt.", "lines": []}
    near = page["text"].find(text2) + g["at"]
    _swap(page, g["wrong"], g["right"], near)
    assert page["text"] == "Ron sagt: Die Stadt Rom liegt am Tiber. Die Stadt Rom ist alt."   # the first 'Ron' stays


def test_waiting_work_that_cannot_be_continued_is_told(sandbox):
    from penpal.pipeline import Runner
    events = []
    r = Runner(events.append)
    r.q.queue.append(r._task("t1", "export", "export", lambda report: None, ()))            # not a job PenPal can resume
    r.q.queue.append(r._task("t2", "assess", "assess", r.assess_students, ("a1", ["s1"])))
    assert r.pause()
    assert [j["fn"] for j in r.paused] == ["assess_students"]
    lost = [e for e in events if e.get("type") == "lost"]
    assert len(lost) == 1 and lost[0]["jobs"][0]["kind"] == "export"
    # closing: noted for the next start, read once
    r2 = Runner(lambda e: None)
    r2.current = r2._task("t3", "places", "places", r2.apply_places, ({},))                   # must not be halted halfway
    assert r2.keep_on_exit(wait=0) == 0
    r3 = Runner(lambda e: None)
    assert [j["kind"] for j in r3.lost_at_exit()] == ["places"] and r3.lost_at_exit() == []


def test_the_whole_class_is_assessed_again_without_changing_anything_first(sandbox, monkeypatch):
    api, aid, sid = _assessed()
    a = library.get_assignment(aid)
    a["template"]["guidance"] = {"text": "Achte auf Fachbegriffe."}
    sub = a["submissions"][sid]
    sub["assessment"]["parts"] = {"A1": {"points": 3, "ai_points": 5, "comment": "x", "ai_comment": "x"},
                                  "A2": {"points": 2, "ai_points": 2, "comment": "", "ai_comment": ""}}
    sub["confirmed"] = True
    library.save_assignment(a)
    jobs = []
    monkeypatch.setattr(api, "has_guidance", lambda a: True)
    monkeypatch.setattr(api._runner, "submit", lambda kind, label, fn, *args, **kw: jobs.append((fn.__name__, args)) or "job")
    assert api.reassess_all(aid, include_confirmed=False) == {"ok": False, "n": 0}          # only a confirmed one: left alone
    r = api.reassess_all(aid, include_confirmed=True, keep_edits=True)
    assert r == {"ok": True, "n": 1}
    assert jobs == [("assess_students", (aid, [sid], None, True))]                    # the teacher's own part stays
