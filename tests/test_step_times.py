"""A step that cannot count shows how long it takes on this computer (#11)."""
import pytest

from penpal import config, steptimes


@pytest.fixture
def w(sandbox, monkeypatch):
    now, said = [1000.0], []
    monkeypatch.setattr(steptimes.time, "time", lambda: now[0])

    def job(*steps, finished=True):
        said.clear()
        r = steptimes.Timed(lambda **kw: said.append(kw))
        for step, secs in steps:
            r(**step)
            now[0] += secs
        r.end(finished)
        return list(said)
    return job


LOAD, READ = {"step": "loading"}, {"step": "read", "i": 0, "n": 3}


def test_the_first_time_is_unknown_the_next_one_known(w):
    assert w((LOAD, 20), (READ, 5)) == [LOAD | {"spent": 0.0}, READ]
    assert w((LOAD, 40), (READ, 5))[0] == LOAD | {"spent": 0.0, "usual": 20.0}
    assert w((LOAD, 1))[0]["usual"] == 30.0                                                # settles between the runs
    assert config.load()["step_secs"] == {"loading": 30.0}                                 # loaded already (1 s): no measurement


def test_reports_within_a_step_belong_to_it(w):
    u = {"step": "understand"}
    said = w((u, 4), (u | {"tokens": 90}, 4), ({"step": "covered_head", "n": 1}, 2), (u | {"tokens": 99}, 2))
    assert [x.get("spent") for x in said] == [0.0, 4.0, None, 10.0]
    assert config.load()["step_secs"] == {"understand": 12.0}
    w((u | {"tasks": True}, 30))
    assert config.load()["step_secs"] == {"understand": 12.0, "understand:tasks": 30.0}


def test_a_stopped_step_and_counted_files_are_not_measured(w):
    w((LOAD, 60), finished=False)
    w(({"step": "extract", "i": 0, "n": 4}, 60))
    assert not config.load().get("step_secs")
