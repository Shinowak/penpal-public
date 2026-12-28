"""Which requests assessing one submission makes, in order, and how long each thinks (#198) – the one list behind the
requests' thinking levels, the duration shown before, the progress bar and the remaining time. The job asks in this
order; tests/test_assessment_plan.py compares the list with the requests it really makes."""
from dataclasses import dataclass, replace

from . import catalog, config, edits

# How thoroughly each kind of request thinks (#162, #163); None = the model's default.
THINK = {"errors": "medium", "checklist": "medium", "thorough": "high", "open": "high", "grid": "high", "curriculum": "high",
         "language": "high", "overall": None, "deviation": None}
# A request that thinks at the high level takes longer than one at medium: measured with Qwen 3.8 on one expectation,
# medium ≈ 1000 and xhigh ≈ 3900 tokens of thought (#162), with the answer itself the same for both – about 2.5×.
HIGH_WEIGHT = 2.5
# … and without thinking only the answer itself is written: about half of a medium step (same measurement).
NONE_WEIGHT = 0.5
# What the teacher can choose for all tasks (#217): auto = the table above. 'thorough' is the teacher's own word about
# one task and keeps its level; the summary never thinks.
LEVELS = ("none", "medium", "auto", "high")
# Seconds per medium step until this computer has measured its own (replaced after the first assessed pupil).
STEP_SECS_START = 60


def level() -> str:
    """The teacher's choice as it is now – it counts from the next request on, also while a job runs."""
    chosen = config.load().get("assess_thinking")
    return chosen if chosen in LEVELS else "auto"


def think(kind: str, chosen: str | None = None) -> str | None:
    """How long a request of this kind thinks, with the teacher's choice (chosen: another one, for its forecast)."""
    usual, chosen = THINK[kind], chosen or level()
    if usual is None or kind == "thorough" or chosen == "auto":
        return usual
    return None if chosen == "none" else chosen


def choices(model: str | None) -> list[str]:
    """The choices that make a difference with this model: none if it cannot think, no 'high' if it thinks no longer there."""
    if not catalog.think_value(model or "", "medium"):
        return []
    return ["none", "medium"] if _high_is_medium(model) else list(LEVELS)


def offer(model: str | None, step_secs: float | None, secs) -> dict | None:
    """What the window shows to choose from: each choice with its time, secs(choice). None = this model cannot think."""
    offered, now = choices(model), level()
    return {"level": now if now in offered else "medium", "measured": bool(step_secs),
            "secs": {x: secs(x) for x in offered}} if offered else None


def _high_is_medium(model: str | None) -> bool:
    medium = catalog.think_value(model or "", "medium")
    return bool(medium) and medium == catalog.think_value(model, "high")


@dataclass(frozen=True)
class Request:
    kind: str  # errors · part · curriculum (the marking scheme did not fit) · language · overall · deviation
    part: str | None = None
    how: str | None = None  # of a part: checklist · thorough · open · grid
    chosen: str | None = None  # the thinking to forecast with; None = the teacher's choice at that moment
    model: str | None = None  # who answers: some think no longer at high than at medium
    thorough: bool = False  # the teacher's mark on the task, whatever way it is assessed

    @property
    def think(self) -> str | None:
        return think("thorough" if self.thorough else self.how or self.kind, self.chosen)

    @property
    def weight(self) -> float:
        if self.think == "high":
            return 1.0 if _high_is_medium(self.model) else HIGH_WEIGHT
        # the summary never thinks – it is a step of its own, not one that got shorter
        return NONE_WEIGHT if self.think is None and THINK[self.how or self.kind] else 1.0


def how(part: dict, grid: bool = False) -> str:
    """How a task is assessed: by an official grid, by ticking off its expectations, or openly (fewer than two)."""
    from .assess import expectation_items
    if grid:
        return "grid"
    if len(expectation_items(part.get("expectations", ""))) < 2:
        return "open"
    return "thorough" if part.get("thorough") else "checklist"


def requests(template: dict, sub: dict, only: list[str] | None = None, keep: bool = True, done: dict | None = None,
             kept: list[str] | None = None, model: str | None = None, chosen: str | None = None) -> list[Request]:
    """only: just these tasks again (and the summary). keep: what the teacher changed stays and is not asked again.
    done: interim results of an interrupted run ({'errors', 'parts'}) – they are not asked again either.
    chosen: the thinking to forecast with instead of the teacher's present choice."""
    done = done or {}
    if kept is None:  # the job says it itself: what was changed after the click stays, too
        kept = (edits.of(sub).get("parts") or {}) if keep and only is None else {}
    out = []
    if only is None and template.get("language", {}).get("mark_errors", True) and "errors" not in done:
        out.append(Request("errors"))
    for b in template.get("blocks") or []:
        if b["kind"] == "parts":
            out += [Request("part", p["id"], how(p, bool(b.get("grid"))), thorough=bool(p.get("thorough"))) for p in b["parts"]
                    if (only is None or p["id"] in only) and p["id"] not in kept and p["id"] not in (done.get("parts") or {})]
    if only is None and any(b["kind"] == "grades" for b in template.get("blocks") or []):
        out.append(Request("language"))
    out.append(Request("overall"))
    # whether there is something to explain shows only with the result (Progress.skip): the duration is an upper bound
    first = sub.get("teacher_first") or {}
    if first.get("grade") or (first.get("note") or "").strip():
        out.append(Request("deviation"))
    return [replace(r, model=model, chosen=chosen) for r in out]


def seconds(reqs: list[Request], step_secs: float | None) -> int:
    return seconds_each({"": reqs}, step_secs)[""]


def seconds_each(works: dict, step_secs: float | None) -> dict:
    """{work: its seconds} for {work: its requests}. The settings are looked at once per kind of request, not again for
    every work: each look reads and copies all of them (#250)."""
    now, weights = level(), {}

    def weight(r: Request) -> float:
        alike = (r.kind, r.how, r.chosen or now, r.model, r.thorough)
        if alike not in weights:
            weights[alike] = replace(r, chosen=r.chosen or now).weight
        return weights[alike]
    return {k: round(sum(map(weight, reqs)) * (step_secs or STEP_SECS_START)) for k, reqs in works.items()}


class Progress:
    """Share of the whole job (0…1, never going back) and the remaining seconds, over all its pupils."""

    def __init__(self, plans: dict[str, list[Request]], step_secs: float | None, model: str | None = None):
        self.sid, self.model = "", model
        self.open = {sid: list(reqs) for sid, reqs in plans.items()}
        self.step_secs = step_secs or STEP_SECS_START
        self.done = 0.0     # weight of what is finished
        self.share = 0.0
        self.now: Request | None = None
        self.spent = 0.0    # weight of the present pupil
        self.measured = [0.0, 0.0]  # seconds and weight of the pupils finished in this run

    def pupil(self, sid: str, reqs: list[Request]) -> None:
        """The present pupil, with the list as it is now (the work may have changed while the others were assessed)."""
        self.sid, self.open[sid], self.now, self.spent = sid, list(reqs), None, 0.0

    def next(self, kind: str, part: str | None = None) -> dict:
        """A request begins → {'share', 'eta'}. One that is not in the list (the curriculum has to step in) is added."""
        thorough = bool(self.now and self.now.part == part and self.now.thorough)  # the curriculum steps in for this task
        self._finish()
        mine = self.open[self.sid]
        self.now = next((r for r in mine if (r.kind, r.part) == (kind, part)), None)
        if self.now:
            mine.remove(self.now)
        else:
            self.now = Request(kind, part, model=self.model, thorough=thorough)
        self.now = replace(self.now, chosen=self.now.chosen or level())  # as it is asked: a later switch is for the next one
        return self._state()

    def skip(self, kind: str) -> None:
        """A planned request turned out not to be needed (the first impression agrees): it does not count."""
        self.open[self.sid] = [r for r in self.open[self.sid] if r.kind != kind]

    def end(self, secs: float | None = None) -> dict:
        """The present pupil is finished; secs = how long it took, if it was assessed without an interruption."""
        self._finish()
        self.open[self.sid] = []
        if secs is not None and self.spent:
            self.measured = [self.measured[0] + secs, self.measured[1] + self.spent]
            self.step_secs = self.measured[0] / self.measured[1]
        return self._state()

    def _finish(self) -> None:
        if self.now:
            self.done += self.now.weight
            self.spent += self.now.weight
            self.now = None

    def _state(self) -> dict:
        left = sum(r.weight for reqs in self.open.values() for r in reqs) + (self.now.weight if self.now else 0.0)
        self.share = max(self.share, self.done / (self.done + left) if self.done + left else 1.0)
        return {"share": self.share, "eta": round(left * self.step_secs)}
