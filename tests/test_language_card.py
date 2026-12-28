"""Language card (#95, the teacher's decision 2026-12-01): 'Sprache wird bewertet' starts switched off in every
subject that is not a language and switched on in language subjects; existing works keep their setting."""
from penpal import subjects

LANGUAGE = [k for k, v in subjects.SUBJECTS.items() if v.get("language_subject")]


def test_language_subjects_are_known():
    assert {"english_l2", "es_l1", "es_l2", "es_l3", "es_latin"} <= set(LANGUAGE)
    assert not {"history", "geography", "biology", "es_maths", "es_physics"} & set(LANGUAGE)


def test_new_work_assesses_language_only_in_language_subjects():
    for sid in subjects.SUBJECTS:
        on = subjects.template_for(sid)["language"].get("mark_errors", True) is not False
        assert on == (sid in LANGUAGE), sid
