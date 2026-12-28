"""Small building blocks of the background work."""
from penpal.pipeline import _swap


def test_swap_changes_the_same_occurrence_in_text_and_lines():
    page = {"text": "Catanla liegt am Meer.\nCatanla ist warm.",
            "lines": [{"text": "Catanla liegt am Meer."}, {"text": "Catanla ist warm."}]}
    at = _swap(page, "Catanla", "Catania", near=page["text"].rindex("Catanla"))
    assert page["text"] == "Catanla liegt am Meer.\nCatania ist warm."
    assert [l["text"] for l in page["lines"]] == ["Catanla liegt am Meer.", "Catania ist warm."]
    assert at == page["text"].index("Catania")


def test_swap_only_whole_words():
    page = {"text": "Romantik in Rom", "lines": [{"text": "Romantik in Rom"}]}
    _swap(page, "Rom", "Paris")
    assert page["text"] == "Romantik in Paris"


def _two_pages(text2=""):
    return {"pages": [{"id": "p1", "order": 0, "student_id": "s1", "text": "page one"},
                      {"id": "p2", "order": 1, "student_id": "s1", "text": text2}],
            "submissions": {}}


def test_transcript_follows_a_page_read_later():
    """Page 2 is read after a pause: same pages, status 'auto', no 'stale' – the text must still be added."""
    from penpal.pipeline import Runner
    a = _two_pages()
    Runner._rebuild_transcripts(a)
    assert a["submissions"]["s1"]["transcript"] == "page one"
    a["pages"][1]["text"] = "page two"
    Runner._rebuild_transcripts(a)
    sub = a["submissions"]["s1"]
    assert sub["transcript"] == "page one\n\npage two" and sub["transcript_status"] == "auto"


def test_transcript_keeps_the_teachers_text():
    from penpal.pipeline import Runner
    for own in ({"transcript_status": "checked"}, {"free_text": True, "transcript_status": "auto"}):
        a = _two_pages()
        Runner._rebuild_transcripts(a)
        a["submissions"]["s1"].update(own, transcript="Lehrkraft")
        a["pages"][1]["text"] = "page two"
        Runner._rebuild_transcripts(a)
        assert a["submissions"]["s1"]["transcript"] == "Lehrkraft"
