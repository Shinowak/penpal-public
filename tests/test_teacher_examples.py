"""The teacher's confirmed judgements are the AI's standard for the rest of the class (#166).
A probe AI records every request of the background work; the class is test data."""
import pytest

from penpal import library

EXP = "- Kondome verhindern eine Schwangerschaft\n- Kondome schützen vor HIV"


def _check(exp, status, quote):
    return {"expectation": exp, "status": status, "ai_status": "missing", "quote": quote, "note": ""}


@pytest.fixture
def klasse(sandbox, monkeypatch):
    from penpal import ollama, pipeline
    c = library.create_class("7b Bio", "biology", "2026", "de-1-6", ["Anna Berg", "Ben Kurz", "Cem Ulu", "Dora Lind"])
    ids = [s["id"] for s in c["students"]]
    tpl = {"criteria": [], "language": {"mark_errors": False},
           "blocks": [{"id": "b1", "kind": "parts", "weight": 100, "name": {"de": "Inhalt"},
                       "parts": [{"id": "A7", "title": "Aufgabe 7", "max": 2, "task": "Warum schützen Kondome doppelt?",
                                  "expectations": EXP}]}]}
    a = library.create_assignment(c["id"], "Klassenarbeit", "", tpl)
    e1, e2 = "Kondome verhindern eine Schwangerschaft", "Kondome schützen vor HIV"
    teacher = {ids[0]: [_check(e1, "full", "kein Baby, sagt Anna"), _check(e2, "partial", "keine Krankheiten")],
               ids[1]: [_check(e1, "missing", "man wird stark"), _check(e2, "full", "kein Aids")]}
    for sid in ids:
        library.submission(a, sid).update(transcript=f"Antwort von Schüler {sid[:4]}")
    sent = []

    def confirm(*which):
        for sid in which:
            library.submission(a, sid).update(confirmed=True, assessment={"parts": {"A7": {"points": 1.5, "checks": teacher[sid]}}})
        library.save_assignment(a)

    def probe(model, messages, schema=None, **kw):
        sent.append("\n".join(m.get("content", "") for m in messages))
        return {"items": [{"n": 1, "status": "full", "quote": "", "note": ""}], "overall": "", "comment": ""}
    monkeypatch.setattr(ollama, "chat_json", probe)
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    runner = pipeline.Runner(lambda e: None)
    return {"a": a, "ids": ids, "sent": sent, "confirm": confirm,
            "assess": lambda sid: runner.assess_students(lambda **kw: None, a["id"], [sid])}


def test_after_two_confirmed_submissions_the_next_pupil_is_assessed_by_the_teachers_standard(klasse):
    klasse["confirm"](*klasse["ids"][:2])
    klasse["assess"](klasse["ids"][2])
    p = klasse["sent"][0]
    for quote in ("kein Aids", "man wird stark", "keine Krankheiten"):
        assert quote in p
    assert "Anna" not in p  # a name in a pupil's words is masked, as everywhere the AI reads


def test_one_confirmed_submission_is_not_yet_a_standard(klasse):
    klasse["confirm"](klasse["ids"][0])
    klasse["assess"](klasse["ids"][2])
    assert "TEACHER'S OWN JUDGEMENTS" not in klasse["sent"][0]


def test_proposals_the_teacher_has_not_confirmed_are_never_the_standard(klasse):
    a, ids = klasse["a"], klasse["ids"]
    klasse["confirm"](ids[0], ids[1])
    library.submission(a, ids[3]).update(assessment={"parts": {"A7": {"checks": [
        _check("Kondome schützen vor HIV", "full", "unbestätigt erfunden")]}}})
    library.save_assignment(a)
    klasse["assess"](ids[2])
    assert "unbestätigt erfunden" not in klasse["sent"][0]


def test_at_most_six_examples_of_the_same_task_with_every_status_first():
    from penpal import assess
    many = [_check("E", st, f"{st}{i}") for i in range(5) for st in ("full", "full", "missing")]
    a = {"submissions": {"s1": {"confirmed": True, "assessment": {"parts": {"A7": {"checks": many},
                                                                            "A8": {"checks": [_check("X", "partial", "andere Aufgabe")]}}}},
                         "s2": {"confirmed": True, "assessment": {"parts": {"A7": {"checks": [_check("E", "partial", "teils")]}}}}}}
    got = assess.teacher_examples(a, "A7", "s3", [])
    assert len(got) == 6
    assert [g["status"] for g in got[:3]] == ["full", "partial", "missing"]
    assert all(g["quote"] != "andere Aufgabe" for g in got)


def test_where_the_teacher_found_nothing_that_is_an_example_too():
    """The AI leaves the quote empty for 'missing' – the teacher's 'missing' still shows where the line is drawn."""
    from penpal import assess
    a = {"submissions": {s: {"confirmed": True, "assessment": {"parts": {"A7": {"checks": [
        _check("Kondome schützen vor HIV", "missing", ""), _check("Kondome verhindern eine Schwangerschaft", "full", "kein Baby")]}}}}
        for s in ("s1", "s2")}}
    got = assess.teacher_examples(a, "A7", "s3", [])
    assert {g["status"] for g in got} == {"full", "missing"}


def test_long_answers_are_shortened_so_the_examples_stay_small():
    from penpal import assess
    a = {"submissions": {s: {"confirmed": True, "assessment": {"parts": {"A7": {"checks": [
        _check("E", "full", "lang " * 200)]}}}} for s in ("s1", "s2")}}
    assert all(len(g["quote"]) <= 200 for g in assess.teacher_examples(a, "A7", "s3", []))


# ------------------------------------------------------------------ open questions and official grids (#200)

@pytest.fixture
def offen(klasse):
    """The same class with an open question and a criterion of an official grid."""
    a, ids = klasse["a"], klasse["ids"]
    a["template"]["blocks"] = [
        {"id": "b1", "kind": "parts", "weight": 50, "name": {"de": "Inhalt"}, "parts": [
            {"id": "A7", "title": "Aufgabe 7", "max": 10, "task": "Erkläre frei.", "expectations": ""}]},
        {"id": "g", "kind": "parts", "grid": True, "task": "Schreibe", "weight": 50, "name": {"de": "Raster"}, "parts": [
            {"id": "content", "title": "Content", "max": 10, "expectations": "", "levels": [[10, "gut"], [0, "nichts"]]}]}]

    library.save_assignment(a)

    def judged(sid, points, good="", bad="", confirmed=True):
        r = {"points": points, "ai_points": points, "positives": [good] if good else [], "negatives": [bad] if bad else []}
        library.submission(a, sid).update(confirmed=confirmed, assessment={"parts": {"A7": dict(r), "content": dict(r)}})
        library.save_assignment(a)
    return klasse | {"judged": judged, "ids": ids}


def _asked(k, pupil):
    k["sent"].clear()
    k["assess"](k["ids"][pupil])
    return next(p for p in k["sent"] if "Erkläre frei" in p), next(p for p in k["sent"] if "OFFICIAL ASSESSMENT GRID" in p)


def test_open_questions_and_grids_follow_the_teachers_confirmed_judgements_too(offen):
    offen["judged"](offen["ids"][0], 9, good="Anna erklärt die Ursache", bad="")
    offen["judged"](offen["ids"][1], 2.5, good="", bad="kein Beispiel genannt")
    for p in _asked(offen, 2):
        assert "TEACHER'S OWN JUDGEMENTS" in p
        assert "9 of 10 points" in p and "2.5 of 10 points" in p
        assert "erklärt die Ursache" in p and "kein Beispiel genannt" in p and "Anna" not in p


def test_open_judgements_need_two_confirmed_works_and_never_use_the_pupils_own(offen):
    offen["judged"](offen["ids"][0], 9, good="erste")
    offen["judged"](offen["ids"][3], 1, good="nicht bestätigt", confirmed=False)
    assert all("TEACHER'S OWN JUDGEMENTS" not in p for p in _asked(offen, 2))
    offen["judged"](offen["ids"][1], 5, good="zweite")
    offen["judged"](offen["ids"][2], 7, good="die eigene")
    for p in _asked(offen, 2):
        assert "erste" in p and "zweite" in p and "die eigene" not in p and "nicht bestätigt" not in p


def test_open_judgements_show_the_whole_range_and_stay_small():
    from penpal import assess
    part = {"id": "A7", "max": 10, "expectations": ""}
    a = {"submissions": {f"s{i}": {"confirmed": True, "assessment": {"parts": {"A7": {
        "points": i, "positives": ["lang " * 200], "negatives": ["auch " * 200]}}}} for i in range(11)}}
    text = assess.teacher_standard(a, part, "open", "s5", [])
    shown = [line for line in text.splitlines() if line.startswith("- ")]
    assert 2 <= len(shown) <= 4 and shown[0].startswith("- 0 of 10") and shown[-1].startswith("- 10 of 10")
    assert len(text) < 2500


def test_a_grid_does_not_get_the_descriptors_of_the_syllabus(offen, monkeypatch):
    from penpal import subjects
    monkeypatch.setattr(subjects, "descriptors_text", lambda *a: "STUFENTEXT DES LEHRPLANS")
    open_question, grid = _asked(offen, 2)
    assert "STUFENTEXT DES LEHRPLANS" in open_question and "STUFENTEXT DES LEHRPLANS" not in grid


def _work(points, good="", bad="", **assessment):
    return {"confirmed": True, "assessment": {"parts": {"A7": {"points": points, "positives": [good] if good else [],
                                                               "negatives": [bad] if bad else []}}, **assessment}}


def test_a_name_at_the_place_where_the_text_is_cut_never_reaches_the_ai_in_part():
    from penpal import assess
    part, long = {"id": "A7", "max": 10, "expectations": ""}, "x" * 194 + " Schönberger sagt"
    a = {"submissions": {"s1": _work(3, long), "s2": _work(5, "ok")}}
    assert "Schön" not in assess.teacher_standard(a, part, "open", "s3", ["Schönberger"])
    a = {"submissions": {s: {"confirmed": True, "assessment": {"parts": {"A7": {"checks": [_check("E", "full", long)]}}}} for s in ("s1", "s2")}}
    assert "Schön" not in assess.teacher_standard(a, part, "checklist", "s3", ["Schönberger"])


def test_judgements_made_for_another_maximum_or_task_are_no_standard():
    from penpal import assess
    part = {"id": "A7", "title": "", "max": 10, "task": "Erkläre.", "expectations": ""}
    now = {"blocks": [{"kind": "parts", "parts": [part]}]}
    before = {"blocks": [{"kind": "parts", "parts": [dict(part, max=5)]}]}
    other = {"blocks": [{"kind": "parts", "parts": [dict(part, task="Vergleiche.")]}]}
    works = {"s1": _work(5, "alles", basis=assess.basis(before)), "s2": _work(4, "fast alles", basis=assess.basis(before)),
             "s3": _work(6, "andere Frage", basis=assess.basis(other)), "s4": _work(9, "passt", basis=assess.basis(now))}
    assert assess.teacher_standard({"template": now, "submissions": works}, part, "open", "x", []) == ""
    works["s5"] = _work(2, "wenig", basis=assess.basis(now))
    text = assess.teacher_standard({"template": now, "submissions": works}, part, "open", "x", [])
    assert "2 of 10" in text and "9 of 10" in text and "alles" not in text and "andere Frage" not in text


def test_points_without_a_word_of_the_teachers_text_are_no_standard():
    from penpal import assess
    part = {"id": "A7", "max": 10, "expectations": ""}
    a = {"submissions": {"s1": _work(3), "s2": _work(5, "ok")}}
    assert assess.teacher_standard(a, part, "open", "s3", []) == ""


def test_when_the_curriculum_steps_in_the_judgements_of_the_other_variant_are_left_out(klasse, monkeypatch):
    from penpal import ollama
    sent = []

    def na(model, messages, schema=None, **kw):
        sent.append(messages[-1]["content"])
        return {"items": [{"n": n, "status": "na", "quote": "", "note": ""} for n in (1, 2)], "points": 1, "overall": "", "comment": ""}
    monkeypatch.setattr(ollama, "chat_json", na)
    klasse["a"]["curriculum_refs"] = [{"code": "1", "title": "Verhütung", "doc": "LP", "page": 1}]
    klasse["confirm"](*klasse["ids"][:2])
    klasse["assess"](klasse["ids"][2])
    assert "TEACHER'S OWN JUDGEMENTS" in sent[0] and "does NOT fit" in sent[1] and "TEACHER'S OWN JUDGEMENTS" not in sent[1]
