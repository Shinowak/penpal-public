"""Storage: nothing the teacher did may get lost."""
from penpal import config, library


def test_merge3_keeps_the_teachers_edit_and_the_background_change():
    base = {"teacher_focus": "", "blocks": [{"kind": "parts", "parts": [{"id": "A1", "task": "t", "expectations": ""}]}]}
    mine = {"teacher_focus": "Werte zählen", "blocks": [{"kind": "parts", "parts": [{"id": "A1", "task": "t neu", "expectations": ""}]}]}
    theirs = {"teacher_focus": "", "blocks": [{"kind": "parts", "parts": [{"id": "A1", "task": "t", "expectations": "- KI"}]}]}
    out = library.merge3(base, mine, theirs)
    assert out["teacher_focus"] == "Werte zählen"
    assert out["blocks"][0]["parts"][0] == {"id": "A1", "task": "t neu", "expectations": "- KI"}


def test_merge3_teacher_wins_when_both_changed_the_same_thing():
    assert library.merge3({"x": 1}, {"x": 2}, {"x": 3}) == {"x": 2}


def test_unique_path_never_overwrites(tmp_path):
    f = tmp_path / "IMG_0001.docx"
    f.write_text("a")
    assert library.unique_path(f).name == "IMG_0001 (2).docx"


def test_class_list_keeps_pupils_apart_and_keeps_work_after_a_typo_fix():
    c = library.create_class("S3", "human_sciences", "S3", "es-s1-3", ["Lena Schmidt", "Lena Schmidt", "Ben Bauer"])
    ids = [s["id"] for s in c["students"]]
    assert len(set(ids)) == 3                                              # two Lenas stay two pupils
    c2 = library.set_students(c["id"], ["Lena Schmidt", "Lena Schmidt", "Ben Bauerr"])
    assert [s["id"] for s in c2["students"]] == ids                        # typo fixed → same pupil, same work


def test_removing_a_duplicate_keeps_the_entry_that_holds_the_work():
    old = [{"id": "a", "name": "Anna"}, {"id": "l1", "name": "Lena Schmidt"}, {"id": "l2", "name": "Lena Schmidt"}]
    work = {"l2": {"pages": 5, "assessed": 1, "assignments": ["KA"]}}
    new, removed, _ = library.match_students(old, ["Anna", "Lena Schmidt"], work)
    assert [s["id"] for s in new] == ["a", "l2"] and [s["id"] for s in removed] == ["l1"]


def test_deleting_a_line_does_not_hand_work_on_by_position():
    old = [{"id": "a", "name": "Anna"}, {"id": "b", "name": "Ben Bauer"}, {"id": "c", "name": "Cem Kaya"}]
    new, removed, renamed = library.match_students(old, ["Anna", "Cem Kaya", "Dora Lang"])
    assert [s["id"] for s in new][:2] == ["a", "c"] and new[2]["id"] not in ("a", "b", "c")  # Dora is new
    assert [s["id"] for s in removed] == ["b"] and renamed == []
    new, removed, renamed = library.match_students(old, ["Cem Kaya", "Anna", "Ben Bauerr"])   # typo fix, any place
    assert [s["id"] for s in new] == ["c", "a", "b"] and removed == [] and renamed[0]["to"] == "Ben Bauerr"


def test_work_of_a_removed_pupil_goes_to_the_chosen_name_or_back_to_not_assigned():
    a = {"pages": [{"id": "p1", "student_id": "x"}, {"id": "p2", "student_id": "y"}, {"id": "p3", "student_id": "k"}],
         "submissions": {"x": {"pages": ["p1"], "assessment": {"g": 1}}, "y": {"pages": ["p2"]}, "k": {"pages": ["p3"]}}}
    assert library.release_pupils(a, valid={"k", "t"}, gone={"x", "y"}, transfer={"x": "t"})
    owners = {p["id"]: p["student_id"] for p in a["pages"]}
    assert owners == {"p1": "t", "p2": None, "p3": "k"}                    # handed over · free again · untouched
    assert a["submissions"]["t"]["assessment"] == {"g": 1} and a["submissions"]["t"]["stale"]
    assert set(a["submissions"]) == {"t", "k"}


def test_settings_update_keeps_what_changed_on_disk_meanwhile():
    config.update(theme="dark")
    data = config.load()
    data["pin_hash"] = "x"
    config.save(data)                     # e.g. a PIN set elsewhere in the program
    config.update(theme="light")          # a later, unrelated change
    assert config.load()["pin_hash"] == "x"


def test_class_dialog_removing_a_duplicate_keeps_pages_and_offers_the_remaining_name(sandbox, monkeypatch):
    from penpal.app import Api
    api = Api()
    monkeypatch.setattr(api, "_need_private", lambda: None)
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Anna", "Lena Schmidt", "Lena Schmitt"])
    keep = c["students"][1]["id"]
    a = library.create_assignment(c["id"], "KA", "", {})
    a["pages"] = [{"id": f"p{i}", "student_id": keep, "order": i, "text": "t"} for i in range(3)]
    library.save_assignment(a)
    pv = api.students_preview(c["id"], "Anna\nLena Schmitt")          # the line with the work was deleted
    assert pv["removed"][0]["pages"] == 3 and pv["removed"][0]["suggest"] == "Lena Schmitt"
    api.update_class(c["id"], {"students_text": "Anna\nLena Schmitt", "transfer": {keep: "Lena Schmitt"}})
    stays = library.get_class(c["id"])["students"][1]["id"]
    assert {p["student_id"] for p in library.get_assignment(a["id"])["pages"]} == {stays}
    api.update_class(c["id"], {"students_text": "Anna"})                # no choice → pages back to 'not assigned'
    assert {p["student_id"] for p in library.get_assignment(a["id"])["pages"]} == {None}


def test_a_pupil_added_afterwards_gets_their_named_pages_at_once(sandbox, monkeypatch):
    from penpal.app import Api
    api = Api()
    monkeypatch.setattr(api, "_need_private", lambda: None)
    c = library.create_class("S3", "human_sciences", "S3", "es-s1-3", ["Anna Berg"])
    a = library.create_assignment(c["id"], "KA", "", {})
    a["pages"] = [{"id": "p1", "student_id": None, "order": 0, "text": "Name: Jonas Weber\nKlimadiagramm"},
                  {"id": "p2", "student_id": None, "order": 1, "text": "Name: Anna Berg\n…"}]
    library.save_assignment(a)
    api.update_class(c["id"], {"students_text": "Anna Berg\nJonas Weber"})
    jonas = library.get_class(c["id"])["students"][1]["id"]
    pages = {p["id"]: p["student_id"] for p in library.get_assignment(a["id"])["pages"]}
    assert pages["p1"] == jonas and pages["p2"] is None  # only the new pupil – the rest is left to sorting


def test_progress_counts_only_pupils_in_the_list(sandbox):
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Anna"])
    a = library.create_assignment(c["id"], "KA", "", {})
    anna = c["students"][0]["id"]
    a["submissions"] = {anna: {"pages": ["p"], "transcript_status": "checked", "assessment": {"x": 1}, "confirmed": True},
                        "gone": {"pages": [], "transcript_status": "checked", "assessment": {"x": 1}, "confirmed": False}}
    library.save_assignment(a)
    p = library.progress(library.get_assignment(a["id"]))
    assert p["assessed"] == 1 and p["confirmed"] == 1      # the removed pupil's old work asks for nothing


def test_a_refined_rule_stays_marked_until_the_teacher_looked(sandbox):
    from penpal import learning
    learning._save("regeln.json", [{"id": "r1", "text": "neu", "area": "assess", "by": "PenPal", "active": True}])
    learning._log("refined", {"id": "r1", "text": "neu"}, "PenPal", "alt")        # refined before the mark existed
    r = learning.marked_refined(learning.rules())[0]
    assert r["refined"] and r["before"] == "alt"
    learning.save_rule({"id": "r1", "ack_refined": True})                          # "Fine as it is"
    assert not learning.marked_refined(learning.rules())[0]["refined"]


def test_changed_pages_after_assessing_ask_for_a_new_assessment(sandbox):
    from penpal.pipeline import Runner
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Anna"])
    sid = c["students"][0]["id"]
    a = library.create_assignment(c["id"], "KA", "", {})
    a["pages"] = [{"id": "p1", "order": 0, "text": "eins", "student_id": sid}, {"id": "p2", "order": 1, "text": "zwei", "student_id": None}]
    Runner._rebuild_transcripts(a)
    library.submission(a, sid)["assessment"] = {"parts": {}}
    a["pages"][1]["student_id"] = sid                                  # a page added after assessing
    Runner._rebuild_transcripts(a)
    assert a["submissions"][sid]["pages_changed"]
    a2 = {"pages": [dict(p) for p in a["pages"]], "submissions": {sid: dict(a["submissions"][sid], pages_changed=False, pages=["p2", "p1"])}}
    Runner._rebuild_transcripts(a2)                                    # only the order changed: nothing to redo
    assert not a2["submissions"][sid]["pages_changed"]


def test_feedback_sheet_tone_follows_the_class_colour():
    from penpal import export
    export._set_tone("#2F6BFF")
    assert export._tone["fill"] != export.GREY and str(export._tone["head"]) != str(export.DARK)
    export._set_tone(None)                                             # no class colour: black and grey
    assert export._tone["fill"] == export.GREY


def test_queue_names_the_pupil_a_job_is_about(sandbox):
    from penpal import jobs, pipeline
    c = library.create_class("7a", "biology", "7", "de-1-6", ["Anna", "Ben"])
    anna = c["students"][0]["id"]
    a = library.create_assignment(c["id"], "KA", "", {})
    a["pages"] = [{"id": "p1", "order": 0, "student_id": anna}]
    library.save_assignment(a)
    who = lambda fn, *args: jobs.describe(getattr(pipeline.Runner(lambda e: None), fn), args)["who"]  # noqa: E731
    assert who("assess_students", a["id"], [anna])["name"] == "Anna"
    assert who("read_line", a["id"], "p1", 3)["name"] == "Anna"          # one line of Anna's page
    assert who("assess_students", a["id"], [anna, c["students"][1]["id"]]) is None  # several pupils: no single name
    assert who("assess_students", a["id"], [anna])["pseudonym"].startswith("S-")


def test_new_sheets_start_with_the_original_blocks_only():
    from penpal import export
    lay = export.sheet_layout({"blocks": []})
    assert [f["id"] for f in lay if f["on"]] == export.DEFAULT_FIELDS
    assert {f["id"] for f in lay if not f["on"]} == set(export.SHEET_FIELDS) - set(export.DEFAULT_FIELDS)


def test_editing_is_one_step_so_parallel_changes_are_never_lost():
    """Window and background change the same assignment at the same time: every change must survive."""
    import threading
    c = library.create_class("S4", "human_sciences", "S4", "es-s1-3", ["Ben Bauer"])
    a = library.create_assignment(c["id"], "Test", "2026-11-13", {"blocks": []})
    n = 25

    def add(tag):
        for i in range(n):
            with library.editing(a["id"]) as x:
                x.setdefault("log", []).append(f"{tag}{i}")

    threads = [threading.Thread(target=add, args=(t,)) for t in "ab"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(library.get_assignment(a["id"])["log"]) == 2 * n


def test_editing_saves_nothing_when_the_change_fails():
    c = library.create_class("S4", "human_sciences", "S4", "es-s1-3", ["Ben Bauer"])
    a = library.create_assignment(c["id"], "Test", "2026-11-13", {"blocks": []})
    try:
        with library.editing(a["id"]) as x:
            x["title"] = "half done"
            raise RuntimeError
    except RuntimeError:
        pass
    assert library.get_assignment(a["id"])["title"] == "Test"
