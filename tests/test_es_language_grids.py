"""Official grids for written production in Language 3 and Language 4 of the European Schools (#136, #18)."""
from penpal import subjects


def _grid(sid):
    tpl = subjects.SUBJECTS[sid]["template"]
    block = next(b for b in tpl["blocks"] if b.get("grid"))
    return {p["id"]: p for p in block["parts"]}


def test_language_4_uses_its_official_rubric_with_40_points():
    g = _grid("es_l4")
    assert {k: p["max"] for k, p in g.items()} == {"content": 12, "organisation": 12, "accuracy": 12, "expression": 4}
    assert g["content"]["levels"][0] == ["12-11", "Requirements of task excellently & fully met; excellent evidence of coherence/development of thoughts & ideas"]
    assert [lv[0] for lv in g["expression"]["levels"]] == ["4", "3", "2", "1", "0"]


def test_language_3_uses_its_criteria_and_points_with_the_official_wording():
    g = _grid("es_l3")
    assert {k: p["max"] for k, p in g.items()} == {"content": 9, "organisation": 9, "accuracy": 9, "expression": 3}
    assert [lv[0] for lv in g["content"]["levels"]] == ["9", "8", "7", "6", "5", "4-3", "2-0"]
    assert [lv[0] for lv in g["expression"]["levels"]] == ["3", "2", "1", "0"]
    # the wording of the L4 rubric, the same descriptor at the same rank
    assert g["accuracy"]["levels"][1][1] == _grid("es_l4")["accuracy"]["levels"][1][1]


def test_every_level_lies_within_the_criterion_and_starts_at_its_maximum():
    for sid in ("es_l3", "es_l4"):
        for p in _grid(sid).values():
            tops = [int(lv[0].split("-")[0]) for lv in p["levels"]]
            assert tops[0] == p["max"] and all(t <= p["max"] for t in tops), (sid, p["id"])
            assert p["levels"][-1][0].endswith("0"), (sid, p["id"])
