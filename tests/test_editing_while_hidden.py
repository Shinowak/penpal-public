"""Editing and undoing while names are hidden: the window only holds ▇▇▇. What is stored afterwards is the original with
exactly the teacher's change; what cannot be matched is refused and nothing is saved (#241, ADR 0008, 0014)."""
import json

import pytest

from penpal import config, library, privacy

FIRST, OTHER = "Zyxa", "Brimo"
NAME = f"{FIRST} Quorbel"
M = privacy.MASK


@pytest.fixture
def w(sandbox):
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", [NAME, f"{OTHER} Talvek"])
    sid = c["students"][0]["id"]
    tpl = {"teacher_focus": "streng", "blocks": [{"id": "b1", "kind": "parts", "weight": 100, "parts": [
        {"id": "A1", "title": "Aufgabe 1", "max": 10, "task": "Erkläre.", "expectations": "- Grund"}]}]}
    a = library.create_assignment(c["id"], "KA", "", tpl)
    lines = [{"text": f"Name: {NAME}", "ai": f"Name: {NAME}", "box": [0, 0, 1, .1]}, {"text": "Der Sommer ist heiss.", "box": [0, .1, 1, .2]}]
    text = "\n".join(x["text"] for x in lines)
    a["pages"].append({"id": "p1", "file": "p1.jpg", "original": "p1.jpg", "student_id": sid, "text": text, "status": "read", "lines": lines})
    library.submission(a, sid).update(pages=["p1"], transcript=text, transcript_status="auto", assessment={
        "parts": {"A1": {"points": 6, "ai_points": 6, "comment": "alt", "ai_comment": "alt"}}, "feedback": {"overall": "Gut."}})
    library.save_assignment(a)
    config.update(model="fake", setup_done=True)
    api = Api()
    assert api.set_pin("4711")["ok"]
    return World(api, a["id"], sid)


class World:
    def __init__(self, api, aid, sid):
        self.api, self.aid, self.sid = api, aid, sid

    def show(self):
        assert self.api.unlock("4711")["ok"]

    def hide(self):
        self.api.lock()

    def page(self):
        return library.get_assignment(self.aid)["pages"][0]

    def sub(self):
        return library.get_assignment(self.aid)["submissions"][self.sid]

    def seen_page(self):
        return self.api.get_assignment(self.aid)["pages"][0]

    def seen_sub(self):
        return self.api.get_assignment(self.aid)["submissions"][self.sid]

    def page_step(self):       # like snapPage in the window
        p = self.seen_page()
        return {"aid": self.aid, "pid": "p1", "lines": p["lines"], "text": p["text"], "ink": [],
                "context_fixes": p.get("context_fixes") or [], "checked": False}

    def step(self):            # like pickAssess in the window
        sub = self.seen_sub()
        return {k: sub.get(k) for k in self.api.UNDO_KEYS}

    def stored(self, **fields):
        """What is stored before the test: 'feedback' and 'comment' of the assessment, or fields of the submission."""
        with library.editing(self.aid) as a:
            sub = a["submissions"][self.sid]
            sub["assessment"]["feedback"].update(fields.pop("feedback", {}))
            if "comment" in fields:
                sub["assessment"]["parts"]["A1"]["comment"] = fields.pop("comment")
            sub.update(fields)

    def lines(self, *texts):
        with library.editing(self.aid) as a:
            a["pages"][0]["lines"] = [{"text": x} for x in texts]

    def edit(self, **feedback):
        return self.api.update_assessment(self.aid, self.sid, {"feedback": feedback})

    def feedback(self):
        return self.sub()["assessment"]["feedback"]


# ------------------------------------------------------------------ texts of the pages

def test_name_line_deleted_and_undone_comes_back(w):
    step = w.page_step()
    before = w.page()["lines"]
    w.api.save_lines(w.aid, "p1", step["lines"][1:])
    w.api.restore_page(w.aid, "p1", step)
    assert w.page()["lines"] == before


def test_line_deleted_on_a_page_without_positions_keeps_the_others(w):
    w.lines("Überschrift", f"{FIRST} schreibt.", f"{OTHER} schreibt.", "Ende.")
    lines = w.seen_page()["lines"]
    w.api.save_lines(w.aid, "p1", lines[1:])
    assert [x["text"] for x in w.page()["lines"]] == [f"{FIRST} schreibt.", f"{OTHER} schreibt.", "Ende."]
    w.api.save_lines(w.aid, "p1", [dict(lines[1], text=f"{M} schreibt gut."), *lines[2:]])
    assert [x["text"] for x in w.page()["lines"]] == [f"{FIRST} schreibt gut.", f"{OTHER} schreibt.", "Ende."]


def test_text_check_step_made_while_hidden_undone_with_names_visible(w):
    """The window saves the line first and the step a moment later – the name line may be gone by then."""
    step = w.page_step()
    w.api.save_lines(w.aid, "p1", step["lines"][1:])
    w.api.save_history(w.aid, {"undo": [step], "redo": []})
    w.show()
    back = w.api.get_history(w.aid)["undo"][-1]
    assert M not in json.dumps(back, ensure_ascii=False)
    w.api.restore_page(w.aid, "p1", back)
    assert [x["text"] for x in w.page()["lines"]] == [f"Name: {NAME}", "Der Sommer ist heiss."]


def test_text_check_step_is_undone_while_hidden_after_a_restart(w):
    from penpal.app import Api
    step = w.page_step()
    w.api.save_lines(w.aid, "p1", step["lines"][1:])
    w.api.save_history(w.aid, {"undo": [step], "redo": []})
    w.api = Api()
    w.api.restore_page(w.aid, "p1", w.api.get_history(w.aid)["undo"][-1])
    assert w.page()["lines"][0]["text"] == f"Name: {NAME}"


def test_reading_fixes_in_a_step_keep_the_name(w):
    fixes = [{"wrong": "Zyxo", "right": FIRST, "applied": True}]
    with library.editing(w.aid) as a:
        a["pages"][0]["context_fixes"] = fixes
    w.api.restore_page(w.aid, "p1", w.page_step())
    assert w.page()["context_fixes"] == fixes


def test_old_step_whose_name_is_gone_is_refused(w):
    """Steps stored before #241 hold ▇▇▇; nothing knows any more which name stood there."""
    with library.editing(w.aid) as a:
        del a["pages"][0]["lines"][0]
    w.show()
    before = w.page()
    with pytest.raises(privacy.MaskUnmatched):
        w.api.restore_page(w.aid, "p1", {"lines": [{"text": f"Name: {M} {M}", "box": [0, 0, 1, .1]}]})
    assert w.page() == before


# ------------------------------------------------------------------ assessments

def test_assessment_step_made_while_hidden_undone_with_names_visible(w):
    w.stored(feedback={"overall": f"{FIRST}, gut."})
    step = w.step()
    w.edit(overall="Gut.")                # the name is deleted: only the step still held it
    w.show()
    w.api.restore_assessment(w.aid, w.sid, step)
    assert w.feedback()["overall"] == f"{FIRST}, gut."


def test_not_an_error_undone_restores_the_error(w):
    errs = [{"quote": f"{FIRST} gehen", "correction": "geht", "mark": "Gr"}, {"quote": "das Haus", "correction": "dass", "mark": "R"}]
    w.stored(errors=errs)
    step = w.step()
    w.api.remove_error(w.aid, w.sid, 0)
    w.api.restore_assessment(w.aid, w.sid, step)
    assert w.sub()["errors"] == errs


def test_first_strength_deleted_keeps_the_second(w):
    w.stored(feedback={"strengths": [f"{OTHER} hilft", f"{FIRST} belegt gut"]})
    shown = w.seen_sub()["assessment"]["feedback"]["strengths"]
    w.edit(strengths=shown[1:])
    assert w.feedback()["strengths"] == [f"{FIRST} belegt gut"]


def test_deleting_the_first_name_keeps_the_right_one(w):
    w.stored(feedback={"overall": f"Wie {OTHER} erklärt auch {FIRST} den Grund."})
    w.edit(overall=f"Gut erklärt {M} den Grund.")
    assert w.feedback()["overall"] == f"Gut erklärt {FIRST} den Grund."


def test_comment_in_which_the_ai_wrote_the_mask_can_be_edited(w):
    """The AI reads ▇▇▇ for the name and repeats it."""
    w.stored(comment=f"{M} nennt einen Grund, {FIRST} auch.")
    w.api.update_assessment(w.aid, w.sid, {"parts": {"A1": {"comment": f"{M} nennt zwei Gründe, {M} auch."}}})
    assert w.sub()["assessment"]["parts"]["A1"]["comment"] == f"{M} nennt zwei Gründe, {FIRST} auch."


def test_mask_the_ai_wrote_comes_back_by_undo_with_names_visible(w):
    w.stored(comment=f"{M} nennt einen Grund.")
    w.show()
    step = w.step()
    w.api.update_assessment(w.aid, w.sid, {"parts": {"A1": {"comment": f"{FIRST} nennt einen Grund."}}})
    w.api.restore_assessment(w.aid, w.sid, step)
    assert w.sub()["assessment"]["parts"]["A1"]["comment"] == f"{M} nennt einen Grund."


@pytest.mark.parametrize("stored, edited", [
    (f"{FIRST} und {OTHER} helfen.", f"{M} hilft."),            # which of the two?
    ("Gut.", f"{M} ist gut."),                                 # no name stood there
    (f"{FIRST} ist gut.", f"{M} und {M} sind gut."),           # one more than there were
    (f"{FIRST} ist gut.", f"{M[:2]} ist gut.")])               # half deleted
def test_a_mask_that_fits_no_name_is_refused_and_nothing_is_saved(w, stored, edited):
    w.stored(feedback={"overall": stored})
    with pytest.raises(privacy.MaskUnmatched):
        w.edit(overall=edited)
    assert w.feedback()["overall"] == stored


@pytest.mark.parametrize("stored, edited", [
    (f"{FIRST} arbeitet gut mit {OTHER}.", f"{M}."),                             # only the full stop is left
    (f"{FIRST}, gut gemacht! Anders als {OTHER}!", f"{M}!"),
    (f"{FIRST} ist gut. {OTHER} war schwach.", f"{M} ist schwach."),              # "ist" of the one, "schwach" of the other
    (f"{FIRST} ist gut. {OTHER} ist schwach.", f"{M} ist schwach. {M} ist gut."),  # sentences swapped
    (f"{FIRST} schreibt gut. {OTHER} schreibt schwach.", f"{M} schreibt schwach. {M} schreibt gut."),
    (f"{FIRST} ist gut. {OTHER} ist schwach. Weiter so.", f"{M} ist schwach. {M} ist gut. Weiter so."),
    (f"{FIRST} ist gut. Alle üben das Lesen. {OTHER} schreibt schwach.", f"{M} schreibt schwach. Alle üben das Lesen. {M} ist gut."),
    (f"{FIRST} lobt {OTHER}.", f"{M} und {M}, prima!")])                         # nothing of the text is left
def test_a_mask_that_could_be_another_pupil_is_refused(w, stored, edited):
    w.stored(feedback={"overall": stored})
    with pytest.raises(privacy.MaskUnmatched):
        w.edit(overall=edited)
    assert w.feedback()["overall"] == stored


TWO = "{0} ist gut. {1} ist schwach. Beide üben das Lesen."


@pytest.mark.parametrize("stored, edited", [
    (TWO, "{0} ist sehr gut. {1} ist schwach. Beide üben das Lesen."),
    (TWO, "{0} ist mutig. {1} ist schwach. Beide üben das Lesen."),
    (TWO, "{0} ist gut. {1} ist schwach. Alle üben zu Hause das Schreiben."),
    (TWO, "Hinweis: {0} ist gut. {1} ist schwach."),
    (TWO, "{0} ist gut."),
    (TWO, "{1} ist schwach. Beide üben."),
    ("{0} ist schwach. Alle üben mit {0}. {1} schreibt schwach.", "{0} ist schwach. {1} schreibt schwach."),
    ("{0} ist schwach. {1} schreibt schwach. {0} ist gut.", "{0} ist schwach. {0} ist gut."),
    ("{0} und {1} helfen.", "{0} und {1} helfen oft."),
    ("{0}, {1}", "{0} und {1}"),
    ("{0} arbeitet gut mit {1}.", "{0} arbeitet gern mit {1}.")])
def test_an_ordinary_edit_beside_two_names_is_saved(w, stored, edited):
    w.stored(feedback={"overall": stored.format(FIRST, OTHER)})
    w.edit(overall=edited.format(M, M))
    assert w.feedback()["overall"] == edited.format(FIRST, OTHER)


def test_step_that_could_mean_two_pupils_is_refused(w):
    w.stored(feedback={"overall": f"{FIRST}, gut."})
    step = w.step()
    w.stored(feedback={"overall": f"{OTHER}, gut."})           # e.g. assessed again meanwhile
    w.seen_sub()
    with pytest.raises(privacy.MaskUnmatched):
        w.api.restore_assessment(w.aid, w.sid, step)
    assert w.feedback()["overall"] == f"{OTHER}, gut."


# ------------------------------------------------------------------ the assignment and photos

def test_title_edited_while_hidden_keeps_the_name(w):
    with library.editing(w.aid) as a:
        a["title"] = f"Nachschrift {NAME}"
    shown = w.api.get_assignment(w.aid)["title"]
    w.api.update_assignment(w.aid, {"title": shown + " (2)"})
    assert library.get_assignment(w.aid)["title"] == f"Nachschrift {NAME} (2)"


def test_copy_made_while_hidden_gets_the_title_with_the_name(w):
    with library.editing(w.aid) as a:
        a["title"], cid = f"Nachschrift {FIRST}", a["class_id"]
    shown = w.api.get_assignment(w.aid)["title"]
    new = w.api.copy_assignment(w.aid, cid, shown + " (2)", "2026-12-22")
    assert library.get_assignment(new["id"])["title"] == f"Nachschrift {FIRST} (2)"
    assert FIRST not in json.dumps(new, ensure_ascii=False)
    with pytest.raises(privacy.MaskUnmatched):
        w.api.copy_assignment(w.aid, cid, f"{M} und {M}", "2026-12-22")
    assert len(library.class_assignments(cid)) == 2


def test_undone_decision_on_an_inconsistency_keeps_the_names(w):
    cons = {"flags": [{"part": "A1", "reason": f"{FIRST} bekam mehr."}]}
    with library.editing(w.aid) as a:
        a["consistency"] = cons
    shown = w.api.get_assignment(w.aid)["consistency"]
    w.api.update_assignment(w.aid, {"consistency": None})
    w.api.update_assignment(w.aid, {"consistency": shown})
    assert library.get_assignment(w.aid)["consistency"]["flags"][0]["reason"] == f"{FIRST} bekam mehr."


def test_note_on_a_photo_edited_while_hidden_keeps_the_name(w):
    ref = {"kind": "page", "aid": w.aid, "pid": "p1"}
    w.api.doc_save(ref, {"note": f"Mit {FIRST} sprechen"})
    w.api.doc_save(ref, {"note": f"Bald mit {M} sprechen"})
    assert w.page()["note"] == f"Bald mit {FIRST} sprechen"


def test_a_long_page_is_matched_quickly(w):
    """Every save of a line goes through the matching."""
    import time
    with library.editing(w.aid) as a:
        a["pages"][0]["lines"] = [{"text": f"{FIRST} schreibt in Zeile {i} über den Sommer und das Meer", "ai": f"{FIRST} schreibt in Zeile {i}",
                                   "box": [.1, i / 50, .9, (i + 1) / 50]} for i in range(50)]
    lines = w.seen_page()["lines"]
    lines[25]["text"] += "."
    start = time.time()
    w.api.save_lines(w.aid, "p1", lines[:40] + lines[41:])
    assert time.time() - start < 1.5
    assert M not in w.page()["text"] and w.page()["lines"][25]["text"].endswith("Meer.")


def test_steps_of_quick_corrections_are_kept_quickly_and_with_the_name(w):
    """Two lines corrected before the save: the state between them was never saved, its step has to be matched."""
    import copy
    import time
    with library.editing(w.aid) as a:
        a["pages"][0]["lines"] = [{"text": (f"{FIRST} " if i in (0, 20) else "") + f"{i} der Sommer ist heiss und das Meer war sehr blau",
                                   "ai": "der Sommer ist heiss und das Meer war sehr blau", "box": [.1, i / 50, .9, (i + 1) / 50]} for i in range(40)]
    lines, undo, slowest = w.seen_page()["lines"], [], 0
    text = w.seen_page()["text"]
    for k in range(5):
        for i in (1 + k * 2, 18 + k * 2 + 1):
            undo.append({"aid": w.aid, "pid": "p1", "lines": copy.deepcopy(lines), "text": text, "ink": [], "context_fixes": [], "checked": False})
            lines[i]["text"] += f" x{k}"
        w.api.save_lines(w.aid, "p1", copy.deepcopy(lines))
        start = time.time()
        w.api.save_history(w.aid, {"undo": copy.deepcopy(undo), "redo": []})
        slowest = max(slowest, time.time() - start)
    w.show()
    steps = w.api.get_history(w.aid)["undo"]
    assert M not in json.dumps(steps, ensure_ascii=False) and all(s["lines"][20]["text"].startswith(FIRST) for s in steps)
    assert slowest < 1           # measured: under 0.2 s; it was 5 s


# ------------------------------------------------------------------ rules, comment bank, photo notes (#242)

def test_an_own_rule_edited_while_hidden_keeps_the_name(w):
    w.show()
    rule = w.api.save_rule({"text": f"Bei {FIRST} kurze Sätze schreiben.", "area": "feedback"})[0]
    w.hide()
    shown = w.api.learning_state()["rules"][0]
    assert shown["text"] == f"Bei {M} kurze Sätze schreiben."
    w.api.save_rule({"id": rule["id"], "text": f"Bei {M} sehr kurze Sätze schreiben."})
    w.show()
    assert w.api.learning_state()["rules"][0]["text"] == f"Bei {FIRST} sehr kurze Sätze schreiben."


def test_a_refined_rule_taken_back_while_hidden_keeps_the_name(w):
    from penpal import learning
    learning._save("regeln.json", [{"id": "r1", "area": "feedback", "subject": "", "by": "PenPal", "active": True, "text": "Kurze Sätze.",
                                    "refined": "2026-12-01", "before": f"Bei {FIRST} kurze Sätze."}])
    w.hide()
    w.api.save_rule({"id": "r1", "text": w.api.learning_state()["rules"][0]["before"]})
    assert learning.rules()[0]["text"] == f"Bei {FIRST} kurze Sätze."


def test_a_new_rule_or_comment_with_a_hidden_name_is_refused(w):
    """Copied from a shown text: whose name it is cannot be told – the window says why, nothing is stored."""
    w.hide()
    with pytest.raises(privacy.MaskUnmatched):
        w.api.add_comment(f"{M}, bitte Quellen angeben.")
    with pytest.raises(privacy.MaskUnmatched):
        w.api.save_rule({"text": f"Bei {M} kurze Sätze.", "area": "feedback"})
    assert w.api.comments() == [] and w.api.learning_state()["rules"] == []
    assert [c["text"] for c in w.api.add_comment("Bitte Quellen angeben.")] == ["Bitte Quellen angeben."]


def test_a_photo_note_edited_while_hidden_keeps_the_name(w):
    ref = {"kind": "page", "aid": w.aid, "pid": "p1"}
    w.api.doc_save(ref, {"note": f"Mit {FIRST} sprechen"})
    w.hide()
    assert w.api.doc_get(ref)["note"] == f"Mit {M} sprechen"
    w.api.doc_save(ref, {"note": f"Mit {M} morgen sprechen"})
    assert w.page()["note"] == f"Mit {FIRST} morgen sprechen"


def test_a_bank_comment_with_a_hidden_name_is_refused_in_an_assessment(w):
    """Taken from the comment bank while names are hidden: nobody knows whom ▇▇▇ means – never stored as ▇▇▇ (#242)."""
    w.show()
    w.api.add_comment(f"{OTHER} hat geholfen.")
    w.api.lock()
    text = w.api.comments()[0]["text"]
    assert M in text
    with pytest.raises(privacy.MaskUnmatched):
        w.api.update_assessment(w.aid, w.sid, {"parts": {"A1": {"comment": "alt\n" + text}}})
    assert library.get_assignment(w.aid)["submissions"][w.sid]["assessment"]["parts"]["A1"]["comment"] == "alt"
