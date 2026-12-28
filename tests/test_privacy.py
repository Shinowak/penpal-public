"""Public mode: no pupil name may reach the screen – and editing there must never destroy a real name."""
from penpal import privacy

CLS = {"id": "c1", "students": [{"id": "s1", "name": "Li Özdemir"}, {"id": "s2", "name": "Anna Müller"}]}
PARTS = privacy._name_parts(CLS)


def test_short_and_non_ascii_names_are_masked():
    assert privacy.mask_text("Li schreibt über Özdemir.", PARTS) == "▇▇▇ schreibt über ▇▇▇."
    assert privacy.mask_text("Linie bleibt", PARTS) == "Linie bleibt"        # only whole words


def test_public_assignment_masks_every_text_but_keeps_the_teachers_settings():
    a = {"pages": [{"original": "Mueller.jpg", "text": "Anna", "lines": [{"text": "Name: Anna Müller", "box": [0, 0, 1, .1]}]}],
         "submissions": {"s2": {"teacher_first": {"note": "Anna gut"}, "assessment": {"deviation": {"points": ["Müller fehlt"]}}}},
         "chat": [{"content": "Anna"}], "template": {"teacher_focus": "Anna nicht schonen"}}
    p = privacy.public_assignment(a, CLS)
    assert "chat" not in p
    assert p["submissions"]["s2"]["teacher_first"]["note"] == "▇▇▇ gut"
    assert p["submissions"]["s2"]["assessment"]["deviation"]["points"] == ["▇▇▇ fehlt"]
    assert p["pages"][0]["lines"][0]["has_name"] is True
    assert p["template"]["teacher_focus"] == "Anna nicht schonen"   # sent back when edited – stays as it is


def test_saving_masked_lines_puts_the_names_back_and_keeps_the_edit():
    old = [{"text": "Name: Anna Müller hat", "box": [0, 0, 1, .1]}]
    new = [{"text": "Name: ▇▇▇ ▇▇▇ hatte", "box": [0, 0, 1, .1]}]
    assert privacy.unmask(new, [[(old, privacy.mask_all(old, PARTS))]], PARTS)[0]["text"] == "Name: Anna Müller hatte"


def test_unmask_works_through_a_whole_patch():
    patch = {"feedback": {"overall": "▇▇▇ hat gut gearbeitet"}, "errors": [{"quote": "▇▇▇ schreibt"}]}
    old = {"feedback": {"overall": "Anna hat gearbeitet"}, "errors": [{"quote": "Li schreibt"}]}
    out = privacy.unmask(patch, [[(old, privacy.mask_all(old, PARTS))]], PARTS)
    assert out["feedback"]["overall"] == "Anna hat gut gearbeitet"
    assert out["errors"][0]["quote"] == "Li schreibt"


def test_guessing_the_pin_is_slowed_down_also_when_changing_or_removing_it(sandbox):
    from penpal.app import Api
    api = Api()
    assert api.set_pin("4711")["ok"]
    for _ in range(5):
        assert not api.remove_pin("0000")["ok"]
    r = api.set_pin("1234", "4711")  # even the right PIN waits now
    assert not r["ok"] and r["wait"] > 0
    assert api.unlock("4711").get("wait")  # one shared count for every place that asks
