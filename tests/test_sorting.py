"""Sorting pages to pupils: names first, then the upload order (one block per pupil, name on the first page),
handwriting as a check – never a guess."""
from penpal import handwriting

HW = {k: (0.5 if k in ("hue", "sat") else 1.0) for k in handwriting.FEATURES}  # the same handwriting everywhere: only the order can decide
STUDENTS = [{"id": "a", "name": "Anna Berg"}, {"id": "b", "name": "Ben Kurz"}]


def _pages(texts):
    return [{"id": f"p{i}", "order": i, "text": t, "hw": dict(HW), "student_id": None, "sorted_by": None}
            for i, t in enumerate(texts)]


def test_an_unnamed_page_belongs_to_the_block_before_it():
    pages = _pages(["Name: Anna Berg\nAufgabe 1", "weiter …", "Name: Ben Kurz\nAufgabe 1", "noch mehr …"])
    handwriting.assign(pages, STUDENTS, lambda p: None)
    assert [p["student_id"] for p in pages] == ["a", "a", "b", "b"]
    assert pages[1]["sorted_by"] == "handwriting"


def test_order_does_not_override_clearly_different_handwriting():
    pages = _pages(["Name: Anna Berg", "weiter …", "Name: Ben Kurz", "…", "Name: Anna Berg", "…"])
    pages[1]["hw"] = {k: (v if k in ("hue", "sat") else 3.0) for k, v in HW.items()}  # nothing like Anna's writing
    handwriting.assign(pages, STUDENTS, lambda p: None)
    assert pages[1]["student_id"] is None                                 # stays open for the teacher
    assert pages[3]["student_id"] == "b"


def test_order_bonus():
    assert handwriting.order_bonus("a", "a", "a") > handwriting.order_bonus("a", "a", "b") > 0
    assert handwriting.order_bonus("b", "a", "b") == 0                    # the next block's pupil gets nothing


# ---------------------------------------------------------------- reading order of one pupil's pages
from penpal import pageorder  # noqa: E402


def _pupil(texts, sid="a"):
    return [{"id": f"q{i}", "order": 10 + i, "text": t, "student_id": sid} for i, t in enumerate(texts)]


def test_page_numbers_on_the_sheet_decide():
    pages = _pupil(["Text …\nSeite 3", "Name: Anna\nSeite 1", "… weiter\nSeite 2/3"])
    out, how = pageorder.order(pages)
    assert [p["id"] for p in out] == ["q1", "q2", "q0"] and how == "page_no"


def test_task_numbers_and_continuation_pages():
    pages = _pupil(["Aufgabe 3\n…", "… und deshalb", "Name: Anna Berg\nAufgabe 1\n…", "Aufgabe 2 …"])
    out, how = pageorder.order(pages)
    # task 1, task 2, task 3 with the page that continued it right behind
    assert [p["id"] for p in out] == ["q2", "q3", "q0", "q1"] and how == "tasks"


def test_order_is_stored_so_every_pupils_block_stays_in_place():
    pages = _pupil(["Aufgabe 2", "Aufgabe 1"]) + [{"id": "b0", "order": 12, "text": "x", "student_id": "b"}]
    assert pageorder.apply(pages) == 1                                  # only pupil a's order changed
    assert [p["id"] for p in sorted(pages, key=pageorder.key)] == ["q1", "q0", "b0"]
    pages[0]["pos_by"] = "teacher"                                      # the teacher's order is never changed
    assert pageorder.apply(pages) == 0


def test_without_hints_the_ai_decides(monkeypatch):
    from penpal import ollama
    pages = _pupil(["Die Wüste ist trocken", "und deshalb gibt es wenig Pflanzen."])
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **kw: {"order": [1, 2]})
    monkeypatch.setattr(pageorder, "AI_ORDER", True)  # switched off in the program (measured), the mechanism stays tested
    assert pageorder.order(pages)[1] == "open"
    pageorder.apply(pages, model="m")
    assert all(p["pos_by"] == "ai" for p in pages)


def test_the_teacher_moves_a_page_and_penpal_keeps_that_order():
    pages = _pupil(["Aufgabe 1", "Aufgabe 2", "Aufgabe 3"])
    pageorder.apply(pages)
    assert pageorder.move(pages, "q2", -1)                              # 'Aufgabe 3' one place earlier
    assert [p["id"] for p in sorted(pages, key=pageorder.key)] == ["q0", "q2", "q1"]
    assert pageorder.apply(pages) == 0                                  # automatic ordering leaves it alone
    assert not pageorder.move(pages, "q0", -1)                          # first page cannot move further up


def test_move_page_puts_the_text_together_in_the_new_order(sandbox, monkeypatch):
    from penpal import library
    from penpal.app import Api
    api = Api()
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Anna"])
    a = library.create_assignment(c["id"], "KA", "", {})
    sid = c["students"][0]["id"]
    a["pages"] = [{"id": f"p{i}", "order": i, "text": t, "student_id": sid} for i, t in enumerate(["zwei", "eins"])]
    library.save_assignment(a)
    a = api.move_page(a["id"], "p1", -1)
    assert a["submissions"][sid]["transcript"] == "eins\n\nzwei"


# ---------------------------------------------------------------- whose name is it? (#233)
import pytest  # noqa: E402

from penpal.assess import match_student  # noqa: E402

ANNAS = [{"id": "berg", "name": "Anna Berg"}, {"id": "klein", "name": "Anna Klein"}, {"id": "ben", "name": "Ben Kurz"}]
CHRIS = [{"id": "li", "name": "Christopher Li"}, {"id": "krause", "name": "Christopher Krause"}]


@pytest.mark.parametrize("head, who", [
    ("Name: Anna Klein", "klein"), ("Name: Anna Klien", "klein"), ("Anna K.", "klein"), ("Anna Kl.", "klein"),
    ("Klein, Anna", "klein"), ("AnnaKlein", "klein"),                     # as in class lists and file names
    ("Anna B", "berg"), ("Ben", "ben"),
    ("Anna", None), ("Anna L.", None),                                    # which Anna? The teacher decides
])
def test_with_the_same_first_name_the_surname_or_its_initial_decides(head, who):
    assert match_student(head + "\nAufgabe 1", ANNAS)[0] == who
    assert match_student(head + "\nAufgabe 1", ANNAS[::-1])[0] == who     # whatever the order of the list


@pytest.mark.parametrize("head, who", [("Christopher", None), ("Christopher\nim Wald", None),
                                       ("Christopher Li", "li"), ("Christopher Krauze", "krause")])
def test_a_long_first_name_does_not_stand_in_for_a_short_surname(head, who):
    assert match_student(head, CHRIS)[0] == who


def test_double_names_are_told_apart():
    pupils = [{"id": "b", "name": "Anna Berg"}, {"id": "m", "name": "Anna-Lena Müller"}, {"id": "w", "name": "Ida Marie Wolf"}]
    assert match_student("Anna Lena Müller", pupils)[0] == "m"
    assert match_student("Anna-Lena", pupils)[0] == "m"
    assert match_student("Anna", pupils)[0] == "b"
    assert match_student("Ida Wolf", pupils + [{"id": "i", "name": "Ida Kurz"}])[0] == "w"


def test_a_class_list_with_initials_only():
    pupils = [{"id": "b", "name": "Anna B."}, {"id": "k", "name": "Anna K."}]
    assert match_student("Anna Klein", pupils)[0] == "k"
    assert match_student("Anna B.", pupils)[0] == "b"


@pytest.mark.parametrize("page", ["Anna\na) Der Wald", "Name: Anna\nA 1", "Anna a) Der Wald", "Anna A 1",
                                  "Anna\nBeschreibe den Wald", "Name: Anna Klasse 7a", "Anna Klasse: S3"])
def test_a_task_mark_or_the_next_line_is_no_initial(page):
    for names in (("Anna Adler", "Anna Berg"), ("Anna B.", "Anna K.")):
        pupils = [{"id": n, "name": n} for n in names]
        assert match_student(page, pupils)[0] is None


@pytest.mark.parametrize("page, names", [("Name: Anna\nDie Fischer leben am See", ("Anna Berg", "Tim Fischer")),
                                         ("Anna Schulze", ("Anna Berg", "Ben Schulze"))])
def test_a_surname_alone_does_not_beat_the_first_name(page, names):
    assert match_student(page, [{"id": n, "name": n} for n in names])[0] == "Anna Berg"


def test_a_misread_surname_between_two_similar_ones_stays_open():
    pupils = [{"id": n, "name": "Anna " + n} for n in ("Schmitt", "Schmid")]
    assert match_student("Anna Schmidt", pupils)[0] is None
    pupils.append({"id": "Schmidt", "name": "Anna Schmidt"})
    assert match_student("Anna Schmidt", pupils)[0] == "Schmidt"          # written exactly so


def _other(x):
    return {k: (v if k in ("hue", "sat") else x) for k, v in HW.items()}


def test_a_page_that_fits_two_pupils_never_goes_to_a_third():
    pages = _pages(["Name: Ben Kurz", "Anna\nText", "weiter"])           # everything in Ben's handwriting
    handwriting.assign(pages, ANNAS, lambda p: None)
    assert pages[1]["student_id"] is None
    assert not pages[1].get("group")                                      # and it follows no group to a third pupil


def test_handwriting_decides_between_the_two_pupils_a_name_fits():
    pages = _pages(["Anna Berg", "Anna Klein", "Ben Kurz", "Anna\nText"])
    for p, x in zip(pages, (1.0, 3.0, 1.0, 3.0)):
        p["hw"] = _other(x)
    handwriting.assign(pages, ANNAS, lambda p: None)
    assert pages[3]["student_id"] == "klein"
    pages[1]["hw"] = _other(1.0)                                          # both alike: no clear winner
    pages[3].update(student_id=None, sorted_by=None, hw=_other(1.0))
    handwriting.assign(pages, ANNAS, lambda p: None)
    assert pages[3]["student_id"] is None


def test_a_typed_file_that_fits_two_pupils_goes_by_its_file_name_only_to_one_of_them():
    def file(name):
        return [{"id": name, "order": 0, "typed": True, "doc": name, "text": "Anna\nText", "original": name, "student_id": None}]
    for name, who in (("Ben Kurz.docx", None), ("Anna Klein.docx", "klein")):
        pages = file(name)
        handwriting.assign(pages, ANNAS, lambda p: None)
        assert pages[0]["student_id"] == who


def test_the_same_name_twice_in_a_class_stays_open():
    assert match_student("Anna Berg", [{"id": "1", "name": "Anna Berg"}, {"id": "2", "name": "Anna Berg"}])[0] is None


def test_a_misread_name_that_fits_one_pupil_still_matches():
    pupils = [{"id": "j", "name": "Johanna Krause"}, {"id": "b", "name": "Ben Kurz"}]
    for head in ("Johana Krause", "Johanna Kr3vsz", "Johana", "Johanna K."):
        assert match_student(head, pupils)[0] == "j", head


@pytest.fixture
def api(monkeypatch):
    """The window's functions with a stand-in AI; every job runs at once."""
    from penpal import ollama
    from penpal.app import Api
    from penpal.pipeline import Runner
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **kw: {})
    monkeypatch.setattr(Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(Runner, "model", lambda self: "fake")
    monkeypatch.setattr(Runner, "read_model", lambda self, keep=True: "fake")
    api = Api()
    monkeypatch.setattr(api._runner, "submit", lambda kind, label, fn, *a, **kw: fn(SILENT, *a) or "job")
    return api


def SILENT(**kw):
    return None


def _photo(path, size=(300, 400)):
    from PIL import Image
    Image.new("RGB", size, "white").save(path)
    return str(path)


def test_the_photo_inbox_knows_a_pupil_who_is_in_two_classes(api, tmp_path, monkeypatch):
    from penpal import library, photos, transcribe
    one = library.create_class("7a", "history", "7", "de-1-6", ["Anna Berg", "Cem Kaya"])
    library.create_class("7a", "german", "7", "de-1-6", ["Anna Berg", "Cem Lind"])
    texts = iter(["Anna Berg", "Cem"])
    monkeypatch.setattr(transcribe, "read_page_lines", lambda *a, **kw: {"text": next(texts), "lines": None, "flag": None})
    api.quick_add([_photo(tmp_path / "a.jpg"), _photo(tmp_path / "b.jpg", (310, 400))])
    api.read_inbox([i["id"] for i in photos.inbox()])
    anna, cem = photos.inbox()
    assert anna["guess"]["student_id"] == one["students"][0]["id"]
    assert cem["guess"] is None                                           # one Cem in each class: open


# ---------------------------------------------------------------- what the teacher sorted stays (#233)

def _work():
    from penpal import library
    c = library.create_class("7a", "history", "7", "de-1-6", ["Anna Berg", "Ben Kurz"])
    return c["id"], library.create_assignment(c["id"], "KA", "", {"blocks": []})["id"], [s["id"] for s in c["students"]]


def _add(aid, tmp_path, texts, **fields):
    from penpal import library
    out = []
    with library.editing(aid) as a:
        for text in texts:
            f = tmp_path / "seite.jpg"
            _photo(f)
            p = library.add_page(a, f, f.read_bytes())
            p.update({"text": text, "status": "read", "hw": dict(HW)} | fields)
            out.append(p["id"])
    return out


def _page(aid, pid):
    from penpal import library
    return next(p for p in library.get_assignment(aid)["pages"] if p["id"] == pid)


def _order(aid):
    from penpal import library
    return [p["id"] for p in sorted(library.get_assignment(aid)["pages"], key=pageorder.key)]


def test_a_page_taken_off_a_pupil_stays_off_until_the_teacher_assigns_it(api, tmp_path):
    _, aid, (anna, ben) = _work()
    one, two = _add(aid, tmp_path, ["Anna Berg\nText", "weiter"])
    api._runner.sort(SILENT, aid)
    assert _page(aid, one)["student_id"] == _page(aid, two)["student_id"] == anna  # by name, by handwriting
    for pid in (one, two):
        api.assign_page(aid, pid, None)
    _add(aid, tmp_path, ["Anna Berg\nnoch eine Seite"])
    api._runner.sort(SILENT, aid)                                         # runs after every upload and reading
    assert _page(aid, one)["student_id"] is None and _page(aid, two)["student_id"] is None
    api.assign_page(aid, one, ben)
    api._runner.sort(SILENT, aid)
    assert _page(aid, one)["student_id"] == ben and _page(aid, two)["student_id"] is None


def test_a_page_taken_off_does_not_follow_a_handwriting_group(api, tmp_path):
    _, aid, (anna, ben) = _work()
    off, x, y = _add(aid, tmp_path, ["eins", "zwei", "drei"])             # one handwriting, no name
    api.assign_page(aid, off, anna)
    api.assign_page(aid, off, None)
    api._runner.sort(SILENT, aid)
    api.assign_page(aid, x, ben)
    assert _page(aid, y)["student_id"] == ben and _page(aid, off)["student_id"] is None


def test_a_typed_file_taken_off_a_pupil_stays_off_as_a_whole(api, tmp_path):
    _, aid, (anna, ben) = _work()
    one, two = _add(aid, tmp_path, ["Anna Berg\nText", "weiter"], typed=True, doc="D", hw=None)
    api._runner.sort(SILENT, aid)
    api.assign_page(aid, one, None)
    api._runner.sort(SILENT, aid)
    assert _page(aid, one)["student_id"] is None and _page(aid, two)["student_id"] is None
    api.assign_page(aid, two, ben)
    api._runner.sort(SILENT, aid)
    assert _page(aid, one)["student_id"] == _page(aid, two)["student_id"] == ben


def test_a_page_taken_off_goes_to_a_pupil_added_to_the_list_with_that_name(api, tmp_path):
    cid, aid, (anna, ben) = _work()
    pid, = _add(aid, tmp_path, ["Cem Kaya\nText"], student_id=anna, sorted_by="handwriting")
    api.assign_page(aid, pid, None)
    api.update_class(cid, {"students_text": "Anna Berg\nBen Kurz\nCem Kaya"})
    from penpal import library
    cem = library.get_class(cid)["students"][2]["id"]
    api._runner.sort(SILENT, aid)
    assert _page(aid, pid)["student_id"] == cem


def _while_sorting(monkeypatch, act):
    real = handwriting.assign

    def slow(*a, **kw):
        out = real(*a, **kw)
        act()
        return out
    monkeypatch.setattr(handwriting, "assign", slow)


def test_the_page_order_the_teacher_makes_during_sorting_stays(api, tmp_path, monkeypatch):
    _, aid, (anna, ben) = _work()
    one, two = _add(aid, tmp_path, ["Text", "Text"], student_id=anna, sorted_by="teacher")
    _while_sorting(monkeypatch, lambda: api.move_page(aid, two, -1))
    api._runner.sort(SILENT, aid)
    assert _order(aid) == [two, one]


def test_a_page_assigned_during_sorting_gets_its_place_by_page_number(api, tmp_path, monkeypatch):
    _, aid, (anna, ben) = _work()
    two, three, one = _add(aid, tmp_path, ["Seite 2", "Seite 3", "Seite 1"], student_id=anna, sorted_by="teacher")
    api.assign_page(aid, one, ben)
    _while_sorting(monkeypatch, lambda: api.assign_page(aid, one, anna))
    api._runner.sort(SILENT, aid)
    assert _order(aid) == [one, two, three]


def test_a_page_taken_off_during_sorting_stays_off(api, tmp_path, monkeypatch):
    _, aid, (anna, ben) = _work()
    pid, = _add(aid, tmp_path, ["Anna Berg"])
    _while_sorting(monkeypatch, lambda: (api.assign_page(aid, pid, anna), api.assign_page(aid, pid, None)))
    api._runner.sort(SILENT, aid)
    assert _page(aid, pid)["student_id"] is None


# ---------------------------------------------------------------- the order pages come in (#233)

def test_a_folder_of_numbered_files_comes_in_counting_order(tmp_path):
    from penpal import transcribe, typed
    (tmp_path / "t").mkdir()
    for i in range(1, 12):
        _photo(tmp_path / f"Scan {i}.jpg")
        (tmp_path / "t" / f"text{i}.txt").write_text("x", encoding="utf-8")
    _photo(tmp_path / "Scan.jpg")
    photos = ["Scan"] + [f"Scan {i}" for i in range(1, 12)]
    assert [f.stem for f in transcribe.find_scans([str(tmp_path)])] == photos
    assert [f.stem for f in transcribe.find_images([str(tmp_path)])] == photos
    assert [f.stem for f in typed.find([str(tmp_path / "t")])] == [f"text{i}" for i in range(1, 12)]


def test_a_page_added_after_deleting_others_comes_last(api, tmp_path):
    from penpal import library, photos
    _, aid, (anna, ben) = _work()
    gone = _add(aid, tmp_path, ["Bens Text"] * 3, student_id=ben, sorted_by="teacher")
    first, = _add(aid, tmp_path, ["erste Seite"], student_id=anna, sorted_by="teacher")
    last, = _add(aid, tmp_path, ["bleibt weg"], student_id=anna, sorted_by="teacher")
    for pid in [*gone, last]:
        api.delete_page(aid, pid)
    new, = _add(aid, tmp_path, ["zweite Seite"], student_id=anna, sorted_by="teacher")
    api.quick_add([_photo(tmp_path / "inbox.jpg")])
    photos.attach([photos.inbox()[0]["id"]], aid)
    api._runner.sort(SILENT, aid)
    a = library.get_assignment(aid)
    assert a["submissions"][anna]["transcript"] == "erste Seite\n\nzweite Seite"
    assert _order(aid)[:2] == [first, new] and _page(aid, _order(aid)[2])["original"] == "inbox.jpg"
    api.restore_trash(aid, next(e["id"] for e in a["trash"] if e["pages"][0]["id"] == last))
    assert _order(aid)[:3] == [first, last, new]                          # back in its old place


@pytest.mark.parametrize("texts, how", [
    (["Ich rechne\nund kürze\nErgebnis:\n= 3/4", "Ich kürze\nalso\n= 1/2"], "open"),   # fractions in a line
    (["Ich rechne\n3/4", "Ich kürze\n1/2"], "open"),                                   # alone, but not of the same total
    (["Ich rechne\n3/4", "Ich kürze\n2"], "open"),                                     # … only one page has a total
    (["Ich rechne\n2/4", "Ich kürze\n2/4"], "open"),
    (["Text\n2/2", "Text\n1/2"], "page_no"), (["Text\n- 2 von 2 -", "Text\n(1/2)"], "page_no"),
    (["Text\nSeite 2/3", "Text\nSeite 1/3"], "page_no"),
])
def test_fractions_are_no_page_numbers(texts, how):
    pages = _pupil(texts)
    out, by = pageorder.order(pages)
    assert by == how and [p["id"] for p in out] == (["q1", "q0"] if how == "page_no" else ["q0", "q1"])
