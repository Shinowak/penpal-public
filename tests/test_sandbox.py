"""The tests' own safety net: nothing they start may reach the teacher's real library or settings."""
import pytest
from conftest import REAL_HOME


def test_work_that_outlives_its_test_does_not_reach_the_real_library(monkeypatch):
    """A background job may end after its test, when the test's own settings are gone again: its notices and logs used to
    land in ~/Documents/PenPal and pushed the teacher's own notices out (2026-12-22)."""
    from penpal import config, library
    monkeypatch.undo()  # as after the end of a test
    assert REAL_HOME not in library.root().parents
    assert REAL_HOME not in config.config_dir().parents


@pytest.mark.parametrize("engine", ["ollama", "magnitude", "strata"])
def test_no_ai_engine_of_this_computer_is_found(engine):
    """A test that reached the real Magnitude started it; it ran on and used the processor (2026-12-22)."""
    from penpal import config, ollama
    config.update(engine=engine)
    assert ollama.find_binary() is None
