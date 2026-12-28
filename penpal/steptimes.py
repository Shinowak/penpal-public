"""Steps that cannot say how far they are (loading the AI, understanding a file, learning): how long they took on this computer
before, so the bar shows real progress and a remaining time (#11). Everything else reports 'i of n' itself."""
import time

from . import config

STEPS = {"engine", "loading", "extract", "understand", "scheme", "figure", "refs", "deviation", "learning", "qc_tasks", "read_line",
         "turbo_train", "party_train"}
SHORT = 1.5  # seconds: the AI was loaded already – says nothing about how long loading takes


class Timed:
    """The report function of one job. Adds to a step of STEPS: spent (seconds so far) and usual (what it takes here, if known)."""

    def __init__(self, report):
        self.report, self.key, self.since = report, None, 0.0

    def __call__(self, **kw):
        step = kw.get("step")
        if step not in STEPS or step == "extract" and kw.get("n"):  # several files: counted
            if step != "covered_head":  # a remark in between, the step goes on
                self.end(True)
            return self.report(**kw)
        key = step + (f":{kw['phase']}" if kw.get("phase") else ":tasks" if kw.get("tasks") else "")
        if key != self.key:
            self.end(True)
            self.key, self.since = key, time.time()
        usual = (config.load().get("step_secs") or {}).get(key)
        self.report(**kw, spent=round(time.time() - self.since, 1), **({"usual": usual} if usual else {}))

    def end(self, finished: bool) -> None:
        """The step is over; only one that ran to its end is measured."""
        key, took = self.key, time.time() - self.since
        self.key = None
        if not key or not finished or took < SHORT:
            return
        known = config.load().get("step_secs") or {}
        config.update(step_secs=known | {key: round((known[key] + took) / 2 if key in known else took, 1)})
