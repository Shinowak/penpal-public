"""The pass mark of an assignment on the scales of the European Schools (#43)."""
import pytest

from penpal import grading, library, scales


def tpl(pass_at=None, **lang):
    blocks = [{"id": "c", "kind": "parts", "weight": 50 if lang else 100, "parts": [{"id": "A1", "max": 20}]}]
    if lang:
        blocks.append({"id": "l", "kind": "grades", "weight": 50, "parts": [{"id": "L1"}]})
    return {"blocks": blocks} | ({"pass_at": pass_at} if pass_at is not None else {})


def final(points, scale_id, pass_at=None, lang=None):
    t = tpl(pass_at, **({"l": 1} if lang else {}))
    scale = scales.for_class({"scale_id": scale_id}, None, {"template": t})
    ass = {"parts": {"A1": {"points": points}}} | ({"language_scores": {"L1": {"grade": lang}}} if lang else {})
    return grading.compute(t, ass, scale)["final"]


@pytest.mark.parametrize("points, at, want", [(8, None, "4.0"), (8, 40, "5.0"), (14, 40, "7.5"), (20, 40, "10.0"), (0, 40, "0.0"), (4, 40, "2.5"),
                                              (10, 60, "4.0"), (12, 60, "5.0"), (8, 50, "4.0")])
def test_the_pass_mark_gives_a_five_and_the_rest_is_spread_evenly(points, at, want):
    f = final(points, "es-s4-6", at)
    assert (f["label"], f["passed"], f["percent"]) == (want, float(want) >= 5, points * 5)     # the percent stays that of the points


def test_letters_follow_it_too():
    assert (final(8, "es-s1-3")["label"], final(8, "es-s1-3", 40)["label"]) == ("F", "E")


def test_german_scales_keep_their_key():
    assert final(8, "de-ihk100", 40) == final(8, "de-ihk100")


@pytest.mark.parametrize("nonsense", [0, 100, -3, "x", ""])
def test_a_pass_mark_that_means_nothing_is_the_usual_one(nonsense):
    assert final(8, "es-s4-6", nonsense)["label"] == "4.0"


def test_a_language_grade_is_not_moved_by_it():
    assert final(8, "es-s4-6", 40, lang=7.0)["label"] == "6.0"                              # (5.0 + 7.0) / 2
    assert final(8, "es-s1-3", 40, lang="C")["label"] == final(10, "es-s1-3", None, lang="C")["label"]


def test_window_overview_and_criteria_use_the_same_pass_mark(sandbox):
    from penpal.app import Api
    c = library.create_class("S5", "history", "S5", "es-s4-6", ["Zyxa Quorbel", "Brimo Talvek"])
    a = library.create_assignment(c["id"], "KA", "", tpl(40) | {"criteria": [{"id": "k", "code": {"en": "AO1"}, "name": {"en": "K"}, "covers": {"en": ""}}]})
    a["template"]["blocks"][0]["parts"][0]["criteria"] = ["k"]
    for s in c["students"]:
        library.submission(a, s["id"]).update(transcript="x", confirmed=True, assessment={"parts": {"A1": {"points": 8}}})
    library.save_assignment(a)
    api = Api()
    api._session.until = 1e12
    now, sid = api.get_assignment(a["id"]), c["students"][0]["id"]
    assert now["pass_mark"] and now["results"][sid]["final"]["label"] == "5.0" and now["results"][sid]["criteria"]["k"]["grade"]["label"] == "5.0"
    assert (api.overview(a["id"])["passed"], api.overview(a["id"])["below_pass"]) == (2, 0)
