from penpal import config, library, readers


def page(text, **readings):
    return {"text": text, "readings": readings}


def test_accuracy_ignores_spacing():
    assert readers.accuracy("Der  Hund\nbellt", "Der Hund bellt") == 1.0
    assert readers.accuracy("", "") == 1.0
    assert readers.accuracy("x", "") == 0.0
    assert 0 < readers.accuracy("Der Hunt bellt", "Der Hund bellt") < 1


def test_better_needs_enough_pages_and_a_real_gap():
    few = [page("Der Hund bellt", turbo="Der Hund bellt", ai="Der Hunt belt")] * (readers.MIN_PAGES - 1)
    assert readers.better(readers.scoreboard(few), "turbo", "ai") is None
    many = few + [few[0]]
    board = readers.scoreboard(many)
    assert board["turbo"]["pages"] == readers.MIN_PAGES
    assert readers.better(board, "turbo", "ai") == "turbo"
    level = [page("abc", turbo="abc", ai="abc")] * readers.MIN_PAGES
    assert readers.better(readers.scoreboard(level), "turbo", "ai") is None


def test_ai_better():
    pages = [page("Ein langer Satz", turbo="Ain lanqer Sats", ai="Ein langer Satz")] * readers.MIN_PAGES
    assert readers.better(readers.scoreboard(pages), "turbo", "ai") == "ai"


def test_only_the_latest_pages_count():
    # an older Turbo read badly, the trained one reads well: the old pages must not hold it back
    old = [{"text": "Der Hund bellt", "readings": {"turbo": "Dar Hnnd belt", "ai": "Der Hund bellt"},
            "read_at": {"turbo": i, "ai": i}} for i in range(30)]
    new = [{"text": "Der Hund bellt", "readings": {"turbo": "Der Hund bellt", "ai": "Der Hund belt"},
            "read_at": {"turbo": 100 + i, "ai": 100 + i}} for i in range(readers.WINDOW)]
    board = readers.scoreboard(old + new)
    assert board["turbo"]["pages"] == readers.WINDOW and board["turbo"]["accuracy"] == 1.0
    assert readers.better(board, "turbo", "ai") == "turbo"
    assert readers.better(readers.scoreboard(old + new, window=10_000), "turbo", "ai") == "ai"  # counting all: held back


# ------------------------------------------------------------------ the Turbo is not reliable yet: the AI's page counts

AI_PAGE = {"text": "Jonas Weber\nDie Zelle hat einen Kern", "flag": None,
           "lines": [{"text": "Jonas Weber", "box": [0.1, 0.05, 0.6, 0.1]}, {"text": "Die Zelle hat einen Kern", "box": [0.1, 0.2, 0.8, 0.25]}]}


def _turbo_then_ai(monkeypatch, ai=AI_PAGE, between=lambda aid: None, **settings):
    from penpal.pipeline import Runner
    config.update(model="m", **settings)
    monkeypatch.setattr(readers, "apple_available", lambda: False)
    monkeypatch.setattr(readers, "turbo_available", lambda: True)
    monkeypatch.setattr(readers, "turbo_read", lambda jpeg, model=None: readers.finish(
        [{"text": "Aufgabe 1 Beschreibe den Bau der Zelle", "box": [0.1, 0.02, 0.9, 0.04], "conf": 0.95},
         {"text": "Dle Zeile hot elnen Kem", "box": [0.1, 0.2, 0.8, 0.25], "conf": 0.5}]))
    c = library.create_class("S3", "human_sciences", "S3", "es-s1-3", ["Jonas Weber"])
    a = library.create_assignment(c["id"], "KA", "", {})
    buf = __import__("io").BytesIO()
    __import__("PIL.Image", fromlist=["Image"]).new("RGB", (400, 200), "white").save(buf, "JPEG")
    library.add_page(a, library.Path("seite1.jpg"), buf.getvalue())
    library.save_assignment(a)
    events = []
    r = Runner(events.append)
    for name in ("submit", "_wake", "fix_from_context", "sort", "_reading_first"):
        monkeypatch.setattr(r, name, lambda *a, **kw: None)
    logged = []
    monkeypatch.setattr(r, "_log", lambda aid, key, *a, **kw: logged.append((key, kw)))
    r.transcribe_pages(lambda **kw: None, a["id"])
    between(a["id"])
    monkeypatch.setattr(r, "_ai_read", lambda *a: ai and dict(ai))
    r.recheck_pages(lambda **kw: None, a["id"], [library.get_assignment(a["id"])["pages"][0]["id"]])
    return library.get_assignment(a["id"])["pages"][0], dict(logged)


def test_while_the_turbo_is_unreliable_the_pages_text_is_the_ais_reading(sandbox, monkeypatch):
    page, logged = _turbo_then_ai(monkeypatch)
    assert page["text"] == AI_PAGE["text"] and [l["text"] for l in page["lines"]] == AI_PAGE["text"].split("\n")
    assert page["read_by"] == "ai" and not page["context_fixes"]
    assert "Kem" in page["readings"]["turbo"] and page["readings"]["ai"] == AI_PAGE["text"]   # both are measured later
    assert logged["act_recheck_taken"] == {"n": 1}                                            # and the teacher is told


def test_a_reliable_turbo_keeps_its_text(sandbox, monkeypatch):
    page, logged = _turbo_then_ai(monkeypatch, turbo_accuracy=0.95, recheck_scope="all")
    assert "Aufgabe 1" in page["text"] and page["read_by"] == "turbo+ai" and "act_recheck_taken" not in logged


def test_what_the_teacher_typed_stays_and_an_empty_reading_replaces_nothing(sandbox, monkeypatch):
    def typed(aid):
        a = library.get_assignment(aid)
        a["pages"][0]["text"] = "Von mir getippt"
        library.save_assignment(a)
    assert _turbo_then_ai(monkeypatch, between=typed)[0]["text"] == "Von mir getippt"
    page, logged = _turbo_then_ai(monkeypatch, ai={"text": " ", "lines": None})
    assert "Kem" in page["text"] and "act_recheck_taken" not in logged
