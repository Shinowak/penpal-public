"""A grade typed by the teacher in the assessment window lands on the steps of the class's scale (#30):
7,3 on the half-mark scale S4–S6 becomes 7.0 (rounded down, as the official tables), 7 on 0–15 NP becomes 07."""
from penpal import library


def _api_with(sandbox, scale_id, year):
    from penpal.app import Api
    c = library.create_class("5a", "history", year, scale_id, ["Test Eins"])
    a = library.create_assignment(c["id"], "KA", "", {"blocks": []})
    library.submission(a, c["students"][0]["id"]).update(free_text=True, assessment={"parts": {}})  # a typed text
    library.save_assignment(a)
    api = Api()
    api._session.until = 1e12  # names visible, as in the window
    return api, a["id"], c["students"][0]["id"]


def _own(aid, sid):
    return library.get_assignment(aid)["submissions"][sid].get("final_override")


def test_a_typed_grade_lands_on_half_marks(sandbox):
    api, aid, sid = _api_with(sandbox, "es-s4-6", "S5")
    api.update_assessment(aid, sid, {"final_override": "7.3"})
    assert _own(aid, sid) == "7.0"


def test_a_typed_np_grade_gets_the_scale_spelling_and_clearing_still_works(sandbox):
    api, aid, sid = _api_with(sandbox, "de-np15-he", "11")
    api.update_assessment(aid, sid, {"final_override": "7"})
    assert _own(aid, sid) == "07"
    api.update_assessment(aid, sid, {"final_override": None})
    assert _own(aid, sid) is None


def test_a_typed_grade_follows_the_rounding_the_class_chose(sandbox):
    api, aid, sid = _api_with(sandbox, "es-s4-6", "S5")
    c = library.get_class(library.get_assignment(aid)["class_id"])
    library.save_class(dict(c, rounding="half"))  # 'up' to the nearest half mark
    api.update_assessment(aid, sid, {"final_override": "7.3"})
    assert _own(aid, sid) == "7.5"
