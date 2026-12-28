"""European Schools (#41): in subjects that are not languages, language weaknesses must not lower the mark
(Arrangements for the Baccalaureate 2015-05-D-12, 6.5.5.2). Every such subject starts with errors only commented;
a deduction only when the teacher chooses it."""
from penpal import subjects


def test_subjects_that_are_not_languages_start_without_a_deduction():
    for sid, s in subjects.SUBJECTS.items():
        is_language = any(b["kind"] == "grades" for b in s["template"]["blocks"])
        if not is_language:
            assert s["template"]["language"].get("influence", "comment") == "comment", sid
