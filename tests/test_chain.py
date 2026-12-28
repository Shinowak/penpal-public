"""The five steps build on each other (#49, the teacher's wish): what is set up in step 1 – task, marking scheme,
criteria, the teacher's own standard, task material, curriculum – reaches the local AI where it is needed, the
text as checked in step 3 is what step 4 assesses, and step 5 prints it. A probe AI records every request; each
document carries a marker word so it can be found."""
import pytest
from PIL import Image

from penpal import library

M = {k: f"MARK{k.upper()}" for k in ("task", "exp1", "exp2", "mat", "cur", "focus", "crit", "year", "text")}


@pytest.fixture
def world(sandbox, tmp_path, monkeypatch):
    from penpal import ollama, pipeline
    c = library.create_class("S5 Geo", "history", M["year"], "es-s4-6", ["Pupil One"])
    sid = c["students"][0]["id"]
    tpl = {"criteria": [{"id": "k1", "code": {"en": "K1"}, "name": {"en": "Knowledge", "de": "Wissen"}, "covers": {"en": M["crit"], "de": M["crit"]}}],
           "teacher_focus": M["focus"], "language": {"mark_errors": True},
           "blocks": [{"id": "b1", "kind": "parts", "weight": 70, "name": {"en": "Content", "de": "Inhalt"},
                       "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 12, "task": M["task"], "criteria": ["k1"],
                                  "expectations": f"- {M['exp1']}\n- {M['exp2']}"}]},
                      {"id": "b2", "kind": "grades", "weight": 30, "name": {"en": "Language", "de": "Sprache"},
                       "parts": [{"id": "L1", "title": "Accuracy", "hint": "grammar"}]}]}
    a = library.create_assignment(c["id"], "Klima", "", tpl)
    img = tmp_path / "p.jpg"
    Image.new("RGB", (300, 400), "white").save(img)
    page = library.add_page(a, img, img.read_bytes())
    text = f"Das Klima ist {M['text']} warm."
    page.update(student_id=sid, typed=True, text=text, status="read", lines=[{"text": text, "box": [0, 0, 1, .1]}])
    library.submission(a, sid).update(pages=[page["id"]], transcript=text)
    (library.assignment_dir(a["id"]) / "content").mkdir(exist_ok=True)
    (library.assignment_dir(a["id"]) / "content" / "d1.txt").write_text(f"Quelle: {M['mat']}")
    a["content_docs"] = [{"file": "d1", "name": "Quelle"}]
    a["curriculum_refs"] = [{"code": "1.2", "title": M["cur"], "doc": "Lehrplan", "page": 3}]
    library.save_assignment(a)

    sent = []

    def probe(model, messages, schema=None, **kw):
        prompt = "\n".join(m.get("content", "") for m in messages)
        props = (schema or {}).get("properties", {})
        kind = ("context" if "fixes" in props else "errors" if "errors" in props else "checklist" if "items" in props
                else "language" if "categories" in props else "overall" if "overall" in props else "other")
        sent.append((kind, prompt))
        return {"items": [{"n": 1, "status": "full", "quote": M["text"], "note": ""}, {"n": 2, "status": "missing", "quote": "", "note": ""}],
                "overall": "Gut gemacht.", "categories": [{"id": "L1", "grade": 7, "comment": "ok"}]}
    monkeypatch.setattr(ollama, "chat_json", probe)
    monkeypatch.setattr(pipeline.Runner, "_wake", lambda self, report, model=None: None)
    monkeypatch.setattr(pipeline.Runner, "model", lambda self: "fake")
    return {"aid": a["id"], "sid": sid, "cid": c["id"], "sent": sent, "runner": pipeline.Runner(lambda e: None)}


def prompts(world, kind):
    got = [p for k, p in world["sent"] if k == kind]
    assert got, f"no {kind} request was made – kinds seen: {[k for k, _ in world['sent']]}"
    return "\n".join(got)


def test_step3_reading_is_corrected_with_task_scheme_material_and_curriculum(world):
    world["runner"].fix_from_context(lambda **kw: None, world["aid"])
    p = prompts(world, "context")
    for k in ("task", "exp1", "exp2", "mat", "cur", "year"):
        assert M[k] in p, k


@pytest.fixture
def assessed(world):
    world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    return world


def test_step4_each_task_is_assessed_with_everything_from_step1(assessed):
    p = prompts(assessed, "checklist")
    for k in ("task", "exp1", "exp2", "mat", "focus", "crit", "text"):
        assert M[k] in p, k


def test_step4_the_curriculum_is_there_for_feedback_only(assessed):
    """The teacher's decision: the curriculum shapes feedback and next steps; the points come from the scheme."""
    p = prompts(assessed, "checklist")
    assert M["cur"] in p and "do not change" in p.lower()


def test_step4_the_overall_feedback_knows_tasks_maxima_material_and_curriculum(assessed):
    p = prompts(assessed, "overall")
    for k in ("task", "mat", "cur", "focus", "text"):
        assert M[k] in p, k
    assert "of 12" in p  # points with their maximum, not a bare number


def test_step4_language_is_judged_for_the_year_group(assessed):
    p = prompts(assessed, "language")
    assert M["year"] in p


def test_step4_assesses_the_text_as_checked_in_step3(world):
    a = library.get_assignment(world["aid"])
    library.submission(a, world["sid"])["transcript"] = "Vom Lehrer korrigiert: MARKCHECKED"
    library.save_assignment(a)
    world["runner"].assess_students(lambda **kw: None, world["aid"], [world["sid"]])
    assert "MARKCHECKED" in prompts(world, "checklist")


def test_step5_the_sheet_carries_curriculum_result_and_feedback(assessed, tmp_path):
    import docx
    from penpal import export, scales
    a = library.get_assignment(assessed["aid"])
    c = library.get_class(assessed["cid"])
    sub = a["submissions"][assessed["sid"]]
    out = export.feedback_doc(tmp_path / "b.docx", c, a, c["students"][0], sub, scales.get(c["scale_id"]), "de")
    d = docx.Document(str(out))
    body = "\n".join([p.text for p in d.paragraphs] + [cell.text for t in d.tables for row in t.rows for cell in row.cells])
    assert M["cur"] in body and "Gut gemacht." in body and "12" in body


# ---------------------------------------------------------------- #50: level descriptors, own sheet, curriculum fallback

@pytest.fixture
def hs(world):
    """The same test in Human Sciences (European Schools): the official descriptors of criterion 1 (AO1) exist."""
    from penpal import subjects
    c = library.get_class(world["cid"])
    c["subject"] = "human_sciences"
    library.save_class(c)
    a = library.get_assignment(world["aid"])
    a["template"]["criteria"] = subjects.ES_HS_CRITERIA
    a["template"]["blocks"][0]["parts"][0]["criteria"] = ["1"]
    a["template"]["teacher_focus"] = M["focus"] + " (own marking sheet)"
    library.save_assignment(a)
    world["descr"] = subjects.descriptor("human_sciences", "1", "A", "de")[:40]
    return world


def test_step4_descriptors_and_own_sheet_reach_each_task_and_the_feedback(hs):
    hs["runner"].assess_students(lambda **kw: None, hs["aid"], [hs["sid"]])
    for kind in ("checklist", "overall"):
        p = prompts(hs, kind)
        assert hs["descr"] in p and M["focus"] in p, kind
        assert "teacher's sheet wins" in p, kind
    assert M["exp1"] in prompts(hs, "overall")  # the feedback sees the marking scheme too


def test_step4_where_no_expectation_fits_the_curriculum_decides(hs, monkeypatch):
    """Another variant: every expectation 'na' → a proposal from curriculum + descriptors, marked, not silently 0."""
    from penpal import ollama
    probe = ollama.chat_json

    def other_variant(model, messages, schema=None, **kw):
        r = probe(model, messages, schema, **kw)
        if "items" in (schema or {}).get("properties", {}):
            return {"items": [{"n": 1, "status": "na"}, {"n": 2, "status": "na"}]}
        if "points" in (schema or {}).get("properties", {}):
            return {"points": 8, "positives": ["x"], "negatives": [], "evidence": [], "comment": "nach Lehrplan"}
        return r
    monkeypatch.setattr(ollama, "chat_json", other_variant)
    hs["runner"].assess_students(lambda **kw: None, hs["aid"], [hs["sid"]])
    p = prompts(hs, "other")  # the holistic request
    assert M["cur"] in p and hs["descr"] in p and "does NOT fit" in p
    r = library.get_assignment(hs["aid"])["submissions"][hs["sid"]]["assessment"]["parts"]["A1"]
    assert (r["points"], r["judged_by"], r["mode"]) == (8, "curriculum", "curriculum")


def test_step4_a_task_without_scheme_is_judged_by_the_curriculum(hs):
    a = library.get_assignment(hs["aid"])
    a["template"]["blocks"][0]["parts"][0]["expectations"] = ""
    library.save_assignment(a)
    hs["runner"].assess_students(lambda **kw: None, hs["aid"], [hs["sid"]])
    p = prompts(hs, "other")
    assert M["cur"] in p and hs["descr"] in p and "propose points" in p
    r = library.get_assignment(hs["aid"])["submissions"][hs["sid"]]["assessment"]["parts"]["A1"]
    assert r["judged_by"] == "curriculum"


# ---------------------------------------------------------------- #54: the chat knows what the assessment knows

def chat_context(world, private=True):
    from penpal import chat
    a, c = library.get_assignment(world["aid"]), library.get_class(world["cid"])
    return chat.context(a, c, "de", private)


def chat_tool(world, name, **args):
    from penpal import chat
    a, c = library.get_assignment(world["aid"]), library.get_class(world["cid"])
    return chat._tool(name, args, a, c, "de", True)


def test_chat_has_the_teachers_guidance_strictness_and_tone(world):
    a = library.get_assignment(world["aid"])
    a["template"].update(strictness="strict", tone="direct")
    library.save_assignment(a)
    p = chat_context(world)
    assert M["focus"] in p and "THE TEACHER'S OWN GUIDANCE" in p
    from penpal import assess
    assert assess.STRICTNESS["strict"] in p and assess.TONE["direct"] in p


def test_chat_has_the_level_descriptors(hs):
    p = chat_context(hs)
    assert hs["descr"] in p and "teacher's sheet wins" in p


def test_chat_has_the_curriculum_quotes_not_only_titles(world):
    c = library.get_class(world["cid"])
    c["curricula"] = [{"title": "Lehrplan", "items": [{"code": "1.2", "title": M["cur"], "quote": "MARKQUOTE", "page": 3}]}]
    library.save_class(c)
    assert "MARKQUOTE" in chat_context(world)


def test_chat_gets_the_whole_marking_scheme(world):
    a = library.get_assignment(world["aid"])
    a["template"]["blocks"][0]["parts"][0]["expectations"] = "- " + "lang " * 400 + "MARKEND"
    library.save_assignment(a)
    assert "MARKEND" in chat_context(world)


def test_chat_reads_long_material_whole_or_says_it_is_cut(world):
    d = library.assignment_dir(world["aid"]) / "content" / "d1.txt"
    d.write_text("Quelle " * 1500 + "MARKEND")  # ≈ 10 500 characters
    assert "MARKEND" in chat_tool(world, "read_task_material", which="all")
    d.write_text("x" * 200_000 + "MARKEND")
    r = chat_tool(world, "read_task_material", which="all")
    assert "MARKEND" not in r and "cut" in r.lower()  # never a silent cut


def test_chat_sees_a_pupils_assessment_like_the_teacher(assessed):
    a = library.get_assignment(assessed["aid"])
    sub = a["submissions"][assessed["sid"]]
    sub["teacher_first"] = {"grade": "8", "note": "MARKFIRST", "at": 0}
    sub["errors"] = [{"quote": "MARKERR", "mark": "R", "correction": "MARKFIX"}]
    library.save_assignment(a)
    r = chat_tool(assessed, "pupil_work", pupil="S-01")
    for k in (M["exp1"], M["exp2"], "full", "MARKFIRST", "MARKERR", "MARKFIX", "of 12"):
        assert k in r, k
    assert "GRADE:" in r


def test_chat_overview_is_never_cut_mid_way(assessed, monkeypatch):
    import json
    from penpal import grading
    big = {"n": 30, "weak": [{"expectation": "x" * 300, "count": i} for i in range(40)]}  # far over the old 5000
    monkeypatch.setattr(grading, "class_overview", lambda *a, **k: big)
    assert json.loads(chat_tool(assessed, "overview"))["weak"][-1]["count"] == 39


# ---------------------------------------------------------------- #54, review of PR #57

def run_chat(world, monkeypatch, tool_result=None, question="Wie steht es?"):
    """One chat turn with a probe model; returns every message list the model got."""
    from penpal import chat, ollama
    got = []

    def stream(model, messages, tools=None, cancel=None):
        got.append([dict(m) for m in messages])
        if tool_result and len(got) == 1:
            yield ("calls", [{"function": {"name": tool_result, "arguments": {"pupil": "S-01", "which": "all"}}}])
        else:
            yield ("text", "ok")
    monkeypatch.setattr(ollama, "stream_chat", stream)
    a, c = library.get_assignment(world["aid"]), library.get_class(world["cid"])
    reply = chat.answer("fake", a, c, question, "de", False)
    return got, reply


def test_chat_never_sends_a_name_the_teacher_wrote_in_the_guidance(world, monkeypatch):
    a = library.get_assignment(world["aid"])
    a["template"]["teacher_focus"] = "Pupil One schreibt immer zu knapp."
    a["template"]["blocks"][0]["parts"][0]["expectations"] = "- wie bei Pupil One"
    library.save_assignment(a)
    got, _ = run_chat(world, monkeypatch)
    system = got[0][0]["content"]
    assert "schreibt immer zu knapp" in system and "Pupil One" not in system and "S-01" in system


def test_chat_shows_the_criterion_level_by_its_code(hs):
    hs["runner"].assess_students(lambda **kw: None, hs["aid"], [hs["sid"]])
    r = chat_tool(hs, "pupil_work", pupil="S-01")
    assert "BK1 Wissen und Verstehen: 6.0 of 12" in r  # one of two expectations ticked by the probe
    assert "level 5.0" in r and "level E" not in r  # from S4 the criterion's level is its number, no letter (#111)


def test_chat_says_a_criterion_is_not_complete(hs):
    a = library.get_assignment(hs["aid"])
    blk = a["template"]["blocks"][0]
    blk["parts"].append(dict(blk["parts"][0], id="A2", title="Aufgabe 2"))
    library.save_assignment(a)
    hs["runner"].assess_students(lambda **kw: None, hs["aid"], [hs["sid"]], {hs["sid"]: ["A1"]})
    r = chat_tool(hs, "pupil_work", pupil="S-01")
    assert "not every task assessed" in r.split("BK1", 1)[1].splitlines()[0]


def test_chat_names_who_judged(hs, monkeypatch):
    from penpal import ollama
    probe = ollama.chat_json

    def other_variant(model, messages, schema=None, **kw):
        props = (schema or {}).get("properties", {})
        if "items" in props:
            return {"items": [{"n": 1, "status": "na"}, {"n": 2, "status": "na"}]}
        if "points" in props:
            return {"points": 8, "positives": ["x"], "negatives": [], "evidence": [], "comment": "nach Lehrplan"}
        return probe(model, messages, schema, **kw)
    monkeypatch.setattr(ollama, "chat_json", other_variant)
    hs["runner"].assess_students(lambda **kw: None, hs["aid"], [hs["sid"]])
    assert "judged by: curriculum" in chat_tool(hs, "pupil_work", pupil="S-01")


def test_chat_grade_set_by_the_teacher_is_not_provisional(assessed):
    a = library.get_assignment(assessed["aid"])
    sub = a["submissions"][assessed["sid"]]
    sub["assessment"]["language_scores"] = {}  # the language block is missing → PenPal's grade is provisional
    library.save_assignment(a)
    r = chat_tool(assessed, "pupil_work", pupil="S-01")
    assert "GRADE:" in r and "provisional" in r
    sub["final_override"] = "9"
    library.save_assignment(a)
    r = chat_tool(assessed, "pupil_work", pupil="S-01")
    grade = next(ln for ln in r.splitlines() if ln.startswith("GRADE:"))
    assert "9" in grade and "set by the teacher" in grade and "provisional" not in grade


def test_chat_uses_the_quote_stored_with_the_reference(world):
    a = library.get_assignment(world["aid"])
    a["curriculum_refs"][0]["quote"] = "MARKREFQ"
    library.save_assignment(a)
    assert "MARKREFQ" in chat_context(world)


def test_chat_that_does_not_fit_the_model_is_trimmed_and_says_so(world, monkeypatch):
    from penpal import chat
    monkeypatch.setattr(chat, "CHAR_BUDGET", 8000)
    with library.editing(world["aid"]) as a:
        a["chat"] = [{"role": r, "content": f"alt {i} " + "x" * 600} for i in range(10) for r in ("user", "assistant")]
    got, reply = run_chat(world, monkeypatch)
    assert sum(len(m.get("content") or "") for m in got[0]) <= 8000
    assert got[0][-1]["content"] == "Wie steht es?"  # the question itself always goes
    assert reply["trimmed"]["turns"] > 0


def test_a_tool_result_that_does_not_fit_is_cut_and_said(world, monkeypatch):
    from penpal import chat
    monkeypatch.setattr(chat, "CHAR_BUDGET", 10000)
    (library.assignment_dir(world["aid"]) / "content" / "d1.txt").write_text("Quelle " * 3000)
    got, reply = run_chat(world, monkeypatch, tool_result="read_task_material")
    assert sum(len(m.get("content") or "") for m in got[1]) <= 10000
    assert "cut" in got[1][-1]["content"].lower() and reply["trimmed"]["cut"]
