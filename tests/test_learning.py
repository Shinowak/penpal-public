"""Learning from corrections (ADR 0006): one correction is one piece of evidence, only a confirmed work teaches, a rule
or a refinement needs two different pieces and is a suggestion."""
import pytest

from penpal import learning, library, ollama, quality, session
from penpal.app import Api

TPL = {"blocks": [{"id": "content", "kind": "parts", "weight": 100, "name": {"en": "Content", "de": "Inhalt"}, "parts": [
    {"id": "A1", "title": "Aufgabe 1", "max": 100}, {"id": "A2", "title": "Aufgabe 2", "max": 4, "expectations": "- X\n- Y"}]}]}


@pytest.fixture
def w(sandbox):
    """Two assessed works: A1 with 60 points proposed, A2 with a checklist."""
    c = library.create_class("10a", "history", "10", "de-np15-he", ["Lena Schmidt", "Ben Kaya"])
    aid = library.create_assignment(c["id"], "Arbeit", "", TPL)["id"]
    ids = [s["id"] for s in c["students"]]
    with library.editing(aid) as a:
        for s in ids:
            (library.assignment_dir(aid) / "pages").mkdir(exist_ok=True)
            a["pages"].append({"id": "p" + s, "file": "p.jpg", "order": ids.index(s), "student_id": s, "text": "Text", "status": "read"})
            library.submission(a, s).update(transcript="Text", pages=["p" + s], transcript_status="checked", assessment={"feedback": {"overall": "Gut."}, "parts": {
                "A1": {"points": 60, "ai_points": 60, "comment": ""},
                "A2": {"points": 2, "ai_points": 2, "checks": [
                    {"expectation": "X", "status": "full", "ai_status": "full"},
                    {"expectation": "Y", "status": "missing", "ai_status": "missing"}]}}})
    return {"api": Api(), "aid": aid, "ids": ids, "class_id": c["id"]}


def confirm(w, i=0, points=50, on=True):
    w["api"].update_assessment(w["aid"], w["ids"][i], {"parts": {"A1": {"points": points}}, "confirmed": on})




# ---- only a confirmed work teaches

def test_confirmation_withdrawn_teaches_nothing(w):
    confirm(w)
    assert learning.pending() == 1
    w["api"].update_assessment(w["aid"], w["ids"][0], {"confirmed": False})
    assert learning.pending() == 0


def test_the_proposal_restored_and_confirmed_teaches_nothing(w):
    confirm(w)
    confirm(w, points=60)
    assert learning.pending() == 0


def test_a_correction_in_a_confirmed_work_taken_back_teaches_nothing(w):
    """The work stays confirmed; only the value goes back to the proposal."""
    confirm(w)
    w["api"].update_assessment(w["aid"], w["ids"][0], {"parts": {"A1": {"points": 60}}})
    assert learning.pending() == 0


def test_a_tick_changed_in_a_confirmed_work_is_learned_from(w):
    confirm(w, points=60)
    w["api"].set_check_status(w["aid"], w["ids"][0], "A2", 1, "full")
    assert [o["expectation"] for o in learning.observations()] == ["Y"]
    w["api"].set_check_status(w["aid"], w["ids"][0], "A2", 1, "missing")
    assert learning.pending() == 0


# ---- one correction, one piece of evidence

def chat_change(w, task="A1", before=60, after=50, sid=""):
    with library.editing(w["aid"]) as a:
        (a["submissions"][w["ids"][0]].setdefault("session", session.new()) if sid else a)["chat"] = [{"role": "assistant", "content": "", "changes": [{"id": "c1", "sid": w["ids"][0], "status": "open", "kind": "points",
                      "task": task, "before": before, "after": after, "reason": "Lena hat es nur genannt", "confirmed": False}]}]
    r = w["api"].chat_apply(w["aid"], "c1")
    assert r["ok"], r["key"]


@pytest.mark.parametrize("sid", ["", "own"], ids=["about the assignment", "about the submission"])
def test_a_change_through_the_assistant_counts_once_with_its_reason_and_no_name(w, sid):
    chat_change(w, sid=sid)
    w["api"].update_assessment(w["aid"], w["ids"][0], {"confirmed": True})
    [o] = learning.observations()
    assert (o["ai"], o["teacher"], o["reason"]) == (60, 50, "[Name] hat es nur genannt")


def test_points_of_a_checklist_changed_through_the_assistant_are_learned_from(w):
    chat_change(w, "A2", 2, 3)
    w["api"].update_assessment(w["aid"], w["ids"][0], {"confirmed": True})
    assert [(o["ai"], o["teacher"]) for o in learning.observations()] == [(2, 3)]


def test_points_from_the_assistant_and_the_tick_for_them_are_one_correction(w):
    chat_change(w, "A2", 2, 4)
    w["api"].set_check_status(w["aid"], w["ids"][0], "A2", 1, "full")  # gives 4 points too
    w["api"].update_assessment(w["aid"], w["ids"][0], {"confirmed": True})
    assert [(o["kind"], o["reason"]) for o in learning.observations()] == [("status", "[Name] hat es nur genannt")]


def test_a_change_through_the_assistant_taken_back_teaches_nothing(w):
    chat_change(w)
    assert w["api"].chat_undo(w["aid"], "c1")["ok"]
    assert learning.pending() == 0
    w["api"].update_assessment(w["aid"], w["ids"][0], {"confirmed": True})
    assert learning.pending() == 0


def test_a_remembered_decision_on_a_flagged_pair_counts_once(w):
    with library.editing(w["aid"]) as a:
        a["submissions"][w["ids"][1]]["assessment"]["parts"]["A2"]["checks"][1].update(status="full", ai_status="full")
        a["consistency"] = {"flags": [{"part": "A2", "expectation": "Y", "reason": "gleich", "a": {"sid": w["ids"][0], "status": "missing"},
                                       "b": {"sid": w["ids"][1], "status": "full"}}]}
    w["api"].resolve_consistency(w["aid"], 0, "b", remember=True)
    w["api"].update_assessment(w["aid"], w["ids"][0], {"confirmed": True})
    assert [o["kind"] for o in learning.observations()] == ["consistency"]


# ---- a rule and a refinement need two different pieces of evidence

def learn(monkeypatch, **op):
    """The AI answers with this one step."""
    monkeypatch.setattr(ollama, "chat_json", lambda *a, **k: {"ops": [
        {"op": "add", "text": "Weniger Punkte geben.", "area": "marking", "subject": "history"} | op]})
    return learning.learn("m", [])


def accepted(text="Umschreibungen zählen."):
    r = learning.suggest(text, "marking", "history")
    learning.save_rule({"id": r["id"], "active": True, "accept": True})
    return r["id"]


def test_one_observation_named_twice_is_no_rule(w, monkeypatch):
    confirm(w)
    assert learn(monkeypatch, evidence=[1, 1])["added"] == 0


def test_a_single_piece_of_evidence_waits_for_the_second(w, monkeypatch):
    confirm(w)
    for _ in range(4):  # however often it is looked at
        assert learn(monkeypatch, evidence=[1])["added"] == 0
    assert learning.pending() == 1
    confirm(w, 1)
    assert learn(monkeypatch, evidence=[1, 2])["added"] == 1
    assert learning.pending() == 0


def test_an_assignment_or_task_renamed_does_not_make_its_corrections_new(w, monkeypatch):
    confirm(w)
    confirm(w, 1)
    learn(monkeypatch, evidence=[1, 2])
    with library.editing(w["aid"]) as a:
        a["title"] = a["template"]["blocks"][0]["parts"][0]["title"] = "Neu"
    confirm(w)
    confirm(w, 1)
    assert learning.pending() == 0


def test_an_observation_the_ai_names_nowhere_stays_for_next_time(w, monkeypatch):
    confirm(w)
    for _ in range(4):
        learn(monkeypatch, evidence=[])
    assert learning.pending() == 1


def test_a_correction_learned_already_is_not_counted_again(w, monkeypatch):
    confirm(w)
    confirm(w, 1)
    learn(monkeypatch, evidence=[1, 2])
    confirm(w, on=False)
    confirm(w)
    assert learning.pending() == 0 and len(learning.observations()) == 2


def test_waiting_evidence_does_not_start_learning_at_every_confirmation(w, monkeypatch):
    monkeypatch.setattr(learning, "LEARN_EVERY", 2)
    started = []
    monkeypatch.setattr(w["api"]._runner, "submit", lambda *a, **k: started.append(a[0]))
    confirm(w)
    learn(monkeypatch, evidence=[1])
    confirm(w, 1)
    assert started == []  # one is new, the other was looked at


def test_an_accepted_rule_is_not_changed_by_one_observation(w, monkeypatch):
    rid = accepted()
    confirm(w)
    assert learn(monkeypatch, op="update", id=rid, text="Umschreibungen zählen nie.", evidence=[1])["updated"] == 0
    assert [r["text"] for r in learning.rules()] == ["Umschreibungen zählen."] and learning.pending() == 1


def refined(w, monkeypatch, text="Umschreibungen zählen nur ganz."):
    rid = accepted()
    confirm(w)
    confirm(w, 1)
    assert learn(monkeypatch, op="update", id=rid, text=text, evidence=[1, 2])["updated"] == 1
    return rid, next(r for r in learning.rules() if r.get("refines") == rid)


def test_a_refinement_is_a_suggestion_and_takes_effect_when_accepted(w, monkeypatch):
    rid, s = refined(w, monkeypatch)
    assert s["suggested"] and "nur ganz" not in learning.rules_text("marking", "history")
    learning.save_rule({"id": s["id"], "text": s["text"], "active": True, "accept": True})
    [r] = learning.rules()  # one rule, not two
    assert (r["id"], r["text"], r["evidence"], r["from"]) == (rid, "Umschreibungen zählen nur ganz.", 3, [w["aid"]])
    assert "nur ganz" in learning.rules_text("marking", "history")
    assert learning.changelog()[-1]["before"] == "Umschreibungen zählen."


def test_a_refinement_discarded_leaves_the_rule(w, monkeypatch):
    rid, s = refined(w, monkeypatch)
    learning.delete_rule(s["id"])
    assert [(r["id"], r["text"]) for r in learning.rules()] == [(rid, "Umschreibungen zählen.")]


def test_a_refinement_whose_rule_was_deleted_becomes_a_rule_of_its_own(w, monkeypatch):
    rid, s = refined(w, monkeypatch)
    learning.delete_rule(rid)
    learning.save_rule({"id": s["id"], "active": True, "accept": True})
    assert "nur ganz" in learning.rules_text("marking", "history")


def test_a_second_refinement_replaces_the_open_one(w, monkeypatch):
    rid, s = refined(w, monkeypatch)
    confirm(w, points=40)
    confirm(w, 1, points=40)
    learn(monkeypatch, op="update", id=rid, text="Umschreibungen zählen halb.", evidence=[1, 2])
    assert [r["text"] for r in learning.rules() if r.get("suggested")] == ["Umschreibungen zählen halb."]


def test_with_rules_applied_at_once_a_refinement_applies_marked_and_can_be_taken_back(w, monkeypatch):
    from penpal import config
    config.update(auto_rules=True)
    rid = accepted()
    confirm(w)
    confirm(w, 1)
    learn(monkeypatch, op="update", id=rid, text="Umschreibungen zählen nur ganz.", evidence=[1, 2])
    [r] = learning.rules()
    assert r["text"] == "Umschreibungen zählen nur ganz." and r["refined"] and r["before"] == "Umschreibungen zählen."


# ---- what an assignment taught

def test_rules_from_this_assignment_are_only_those_it_taught(w):
    old = {"text": "Alt", "area": "marking", "subject": "history", "active": True,
           "examples": [{"kind": "status", "ai": "missing", "teacher": "full", "expectation": "anderes"}]}
    # r2, r4: from before the origin was kept – equal examples do not prove that they come from here
    learning._save("regeln.json", [old | {"id": "r1", "from": ["other"]}, old | {"id": "r2"},
                                   old | {"id": "r4", "examples": [{"kind": "status", "ai": "missing", "teacher": "full", "expectation": "Y"}]},
                                   old | {"id": "r3", "text": "Von hier", "from": [w["aid"]]}])
    confirm(w, points=60)
    w["api"].set_check_status(w["aid"], w["ids"][0], "A2", 1, "full")
    here = quality.learned(library.get_assignment(w["aid"]), "history")["rules_here"]
    assert [r["text"] for r in here] == ["Von hier"]


def test_a_rule_the_assistant_writes_down_holds_no_pupils_name(w):
    r = learning.suggest("Bei Lenas Antworten zählt die Umschreibung.", "marking", "history", names=["Lena Schmidt"])
    assert r["text"] == "Bei [Name] Antworten zählt die Umschreibung."


def test_a_new_wording_accepted_for_a_paused_rule_makes_it_apply_again(w, monkeypatch):
    rid, s = refined(w, monkeypatch)
    learning.save_rule({"id": rid, "active": False})
    learning.save_rule({"id": s["id"], "active": True, "accept": True})
    assert "nur ganz" in learning.rules_text("marking", "history")


# ---- no confirmed work any more

def test_a_confirmed_work_without_its_pages_teaches_nothing_until_they_are_back(w):
    confirm(w)
    w["api"].delete_page(w["aid"], "p" + w["ids"][0])
    assert learning.pending() == 0
    entry = library.get_assignment(w["aid"])["trash"][0]["id"]
    w["api"].restore_trash(w["aid"], entry)
    assert learning.pending() == 1  # the confirmed work is back


def test_a_work_to_be_checked_again_after_a_change_of_scale_teaches_nothing(w):
    w["api"].update_assessment(w["aid"], w["ids"][0], {"final_override": "15", "confirmed": True})
    assert learning.pending() == 1
    w["api"].update_class(w["class_id"], {"scale_id": "de-1-6"})
    assert not library.get_assignment(w["aid"])["submissions"][w["ids"][0]]["confirmed"]
    assert learning.pending() == 0


def test_a_long_rule_is_kept_whole(w, monkeypatch):
    long = "Umschreibungen zählen als erfüllt. " * 15 + "Ende."
    assert learning.suggest(long, "marking", "history", names=["Lena Schmidt"])["text"] == long
    confirm(w)
    confirm(w, 1)
    learn(monkeypatch, text=long, evidence=[1, 2])
    assert learning.rules()[-1]["text"] == long
