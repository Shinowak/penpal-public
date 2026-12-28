"""The chat assistant proposes, the teacher applies (#53): nothing changes before the click, nothing is overwritten
unseen, every outcome is said, and the right pupil is meant."""
import pytest

from penpal import chat, library


@pytest.fixture
def w(sandbox, tmp_path):
    from PIL import Image
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", ["Johanna Klein", "Anna Berg", "Anna Weiß"])
    ids = [s["id"] for s in c["students"]]
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"},
                       "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10, "expectations": ""}]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    img = tmp_path / "p.jpg"
    Image.new("RGB", (100, 100), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    page.update(student_id=ids[0], text="Text", status="read")
    sub = library.submission(a, ids[0])
    sub.update(pages=[page["id"]], transcript="Text", assessment={"parts": {"A1": {"points": 6, "ai_points": 6, "comment": "alt"}}})
    library.save_assignment(a)
    api = Api()
    api._session.until = 1e12  # names visible
    return {"api": api, "aid": a["id"], "cls": library.get_class(c["id"]), "ids": ids}


def propose(w, **c):
    with library.editing(w["aid"]) as a:
        a.setdefault("chat", []).append({"role": "assistant", "content": "", "changes": [
            {"id": "c1", "sid": w["ids"][0], "status": "open", "reason": "r", "confirmed": False} | c]})


def part(w):
    return library.get_assignment(w["aid"])["submissions"][w["ids"][0]]["assessment"]["parts"]["A1"]


@pytest.mark.parametrize("asked, found", [("Johanna", "Johanna Klein"), ("johanna klein", "Johanna Klein"),
                                          ("Anna Berg", "Anna Berg"), ("Berg", "Anna Berg")])
def test_a_pupil_is_found_by_whole_words(w, asked, found):
    assert chat.find_pupil({"pupil": asked}, w["cls"], True)[1] == found


def test_anna_never_means_johanna_and_two_annas_are_asked_back(w):
    r = chat.find_pupil({"pupil": "Anna"}, w["cls"], True)
    assert isinstance(r, str) and "Several pupils" in r          # Anna Berg, Anna Weiß – not Johanna
    assert "Johanna" not in r
    assert chat.find_pupil({"pupil": "Hanna"}, w["cls"], True).startswith("No pupil")


def test_nothing_changes_before_the_click_then_apply_and_undo(w):
    propose(w, kind="points", task="A1", before=6, after=8)
    assert part(w)["points"] == 6
    r = w["api"].chat_apply(w["aid"], "c1")
    assert r["ok"] and part(w)["points"] == 8
    r = w["api"].chat_undo(w["aid"], "c1")
    assert r["ok"] and part(w)["points"] == 6
    assert not w["api"].chat_undo(w["aid"], "c1")["ok"]          # undone already – said, not repeated


def test_a_value_changed_meanwhile_is_not_overwritten(w):
    propose(w, kind="points", task="A1", before=6, after=8)
    w["api"].update_assessment(w["aid"], w["ids"][0], {"parts": {"A1": {"points": 7}}})   # the teacher by hand
    r = w["api"].chat_apply(w["aid"], "c1")
    assert (r["ok"], r["key"], part(w)["points"]) == (False, "ch_stale", 7)


def test_undo_does_not_overwrite_a_later_edit(w):
    propose(w, kind="comment", task="A1", before="alt", after="neu")
    w["api"].chat_apply(w["aid"], "c1")
    w["api"].update_assessment(w["aid"], w["ids"][0], {"parts": {"A1": {"comment": "eigener Text"}}})
    r = w["api"].chat_undo(w["aid"], "c1")
    assert (r["ok"], r["key"], part(w)["comment"]) == (False, "ch_stale_undo", "eigener Text")


def test_a_confirmed_work_becomes_a_proposal_and_undo_confirms_it_again(w):
    w["api"].update_assessment(w["aid"], w["ids"][0], {"confirmed": True})
    propose(w, kind="points", task="A1", before=6, after=4, confirmed=True)
    w["api"].chat_apply(w["aid"], "c1")
    sub = library.get_assignment(w["aid"])["submissions"][w["ids"][0]]
    assert sub["assessment"]["parts"]["A1"]["points"] == 4 and not sub["confirmed"]
    w["api"].chat_undo(w["aid"], "c1")
    assert library.get_assignment(w["aid"])["submissions"][w["ids"][0]]["confirmed"] is True


def test_discard_changes_nothing(w):
    propose(w, kind="points", task="A1", before=6, after=9)
    w["api"].chat_discard(w["aid"], "c1")
    assert part(w)["points"] == 6
    assert not w["api"].chat_apply(w["aid"], "c1")["ok"]


def test_assess_again_keeps_the_teachers_edits(w, monkeypatch):  # the undo: test_changes_stay.py
    w["api"].update_assessment(w["aid"], w["ids"][0], {"parts": {"A1": {"comment": "von Hand"}}})
    sent = []
    monkeypatch.setattr(w["api"]._runner, "submit", lambda *a, **k: sent.append(a) or "job")
    monkeypatch.setattr(library, "snapshot", lambda reason="": None)
    propose(w, kind="assess", tasks=[])
    assert w["api"].chat_apply(w["aid"], "c1")["ok"]
    assert sent[0][5] is None and sent[0][6] is True  # the whole work, the teacher's changes stay


SPELLINGS = {"id": "c9", "students": [{"id": "m", "name": "Anna Müller"}, {"id": "w", "name": "Weber, Tom"},
                                      {"id": "s", "name": "Lena Weiß"}]}


@pytest.mark.parametrize("asked, sid", [("Mueller", "m"), ("Muller", "m"), ("Müller", "m"), ("anna mueller", "m"),
                                        ("Tom Weber", "w"), ("Weber", "w"), ("Tom", "w"), ("Weber, Tom", "w"),
                                        ("Lena Weiss", "s")])
def test_every_spelling_of_a_name_finds_the_pupil(asked, sid):
    """The search uses the one name recogniser (#58, #68): Mueller = Müller, 'Weber, Tom' = Tom Weber."""
    assert chat.find_pupil({"pupil": asked}, SPELLINGS, True)[0] == sid


FORMS = {"id": "c8", "students": [{"id": "al", "name": "Anna-Lena Schmidt"}, {"id": "ab", "name": "Anna Bauer"},
                                  {"id": "lw", "name": "Lena Weiß"}, {"id": "jo", "name": "Johanna Klein"}]}


@pytest.mark.parametrize("asked, sid", [("Lena Weiß", "lw"), ("Weiß'", "lw"), ("Bauers", "ab"), ("Bauer's", "ab"),
                                        ("Schmidt", "al"), ("Anna-Lena", "al"), ("Johanna", "jo")])
def test_genitive_and_double_names_find_the_pupil(asked, sid):
    """The name recogniser's forms count too (#68): 'Bauers' is Anna Bauer, 'Anna-Lena' a whole first name."""
    assert chat.find_pupil({"pupil": asked}, FORMS, True)[0] == sid


def test_half_of_a_double_name_fits_both_and_is_asked_back():
    """'Lena' fits Anna-Lena Schmidt and Lena Weiß, 'Anna' fits Anna-Lena and Anna Bauer – never Johanna."""
    for asked in ("Lena", "Anna"):
        r = chat.find_pupil({"pupil": asked}, FORMS, True)
        assert isinstance(r, str) and r.startswith("Several pupils"), asked


@pytest.mark.parametrize("asked", [",", " ; ", "''"])
def test_nothing_but_punctuation_names_no_pupil(asked):
    assert chat.find_pupil({"pupil": asked}, FORMS, True) == "No pupil given."


@pytest.mark.parametrize("change", [{"kind": "points", "before": 6, "after": 8}, {"kind": "comment", "before": "alt", "after": "neu"}],
                         ids=["points", "comment"])
def test_nothing_is_applied_or_undone_while_the_work_is_being_assessed(w, monkeypatch, change):
    """ADR 0010: otherwise the running assessment would throw its result away (#197)."""
    propose(w, task="A1", **change)
    busy = {"now": True}
    monkeypatch.setattr(w["api"], "busy_assessing", lambda aid, sid: busy["now"])
    before = part(w)
    r = w["api"].chat_apply(w["aid"], "c1")
    assert (r["ok"], r["key"], part(w)) == (False, "ch_busy", before)
    busy["now"] = False
    assert w["api"].chat_apply(w["aid"], "c1")["ok"]            # still open: one click later it works
    applied = part(w)
    busy["now"] = True
    r = w["api"].chat_undo(w["aid"], "c1")
    assert (r["ok"], r["key"], part(w)) == (False, "ch_busy", applied)


def test_a_confirmation_made_after_the_card_is_never_taken_back_unsaid(w):
    """#243: the card was shown before the teacher confirmed – the click is refused until the card says it."""
    propose(w, kind="points", task="A1", before=6, after=4)
    w["api"].update_assessment(w["aid"], w["ids"][0], {"confirmed": True})
    r = w["api"].chat_apply(w["aid"], "c1", {"confirmed": False, "edits": []})
    assert (r["ok"], r["key"], part(w)["points"]) == (False, "ch_card_old", 6)
    assert w["api"].chat_apply(w["aid"], "c1")["key"] == "ch_card_old"          # nothing said about the card: as it was made
    assert library.get_assignment(w["aid"])["submissions"][w["ids"][0]]["confirmed"]
    assert w["api"].chat_apply(w["aid"], "c1", {"confirmed": True, "edits": []})["ok"] and part(w)["points"] == 4


def test_an_edit_made_after_the_card_is_never_replaced_unsaid(w, monkeypatch):
    monkeypatch.setattr(w["api"]._runner, "submit", lambda *a, **k: "job")
    propose(w, kind="assess", tasks=["A1"])
    w["api"].update_assessment(w["aid"], w["ids"][0], {"parts": {"A1": {"points": 9}}})
    assert w["api"].chat_apply(w["aid"], "c1", {"confirmed": False, "edits": []})["key"] == "ch_card_old"
    assert w["api"].chat_apply(w["aid"], "c1", {"confirmed": False, "edits": ["A1"]})["ok"]
