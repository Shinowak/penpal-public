"""The Handschrift-Turbo's own training command (#147): the lines to measure on reach Kraken separately."""
import importlib.util
import json
from pathlib import Path

from PIL import Image

SRC = Path(__file__).resolve().parents[1] / "packaging" / "turbo" / "penpal_turbo.py"


def _turbo():
    spec = importlib.util.spec_from_file_location("penpal_turbo_under_test", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _lines(folder: Path, name: str, n: int) -> Path:
    rows = []
    for k in range(n):
        png = folder / f"{name}{k}.png"
        Image.new("L", (200, 40), 255).save(png)
        rows.append(json.dumps({"image": str(png), "text": f"{name} {k}"}))
    f = folder / f"{name}.jsonl"
    f.write_text("\n".join(rows), encoding="utf-8")
    return f


def test_kraken_is_measured_on_the_lines_it_was_given_for_that_and_learns_only_the_others(tmp_path, monkeypatch):
    t = _turbo()
    seen = {}

    def child(cmd, log, env=None):
        if "test" in cmd:   # Kraken measuring a model on the lines to measure on
            model = cmd[cmd.index("-m") + 1]
            seen.setdefault("measured", []).append((Path(model).name, Path(cmd[cmd.index("-e") + 1]).name))
            acc = "88.25%" if "best" in model else "71.50%" if "old" in model else "38.00%"
            Path(log).write_text(f"=== report  ===\n\n54\tCharacters\n{acc}\tCharacter Accuracy\n", encoding="utf-8")
        else:
            seen["cmd"] = cmd
            (tmp_path / "out" / "best_0.93.safetensors").write_bytes(b"x")
        return t.subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(t, "_child", child)
    res = t.train(str(_lines(tmp_path, "learn", 60)), str(tmp_path / "out"), base=str(tmp_path / "old.safetensors"), emit=lambda *a, **k: None,
                  eval_data=str(_lines(tmp_path, "measure", 6)))
    cmd = seen["cmd"]
    names = lambda flag: [Path(x).name for x in Path(cmd[cmd.index(flag) + 1]).read_text(encoding="utf-8").split()]
    assert names("-e") == [f"measure{k}.xml" for k in range(6)]     # measured: only these
    assert names("-t") == [f"learn{k}.xml" for k in range(60)]      # learnt: only the others
    # the model before and the new one, measured by Kraken on the same lines – comparable with each other (#147)
    # the model before, the base model (it never learnt any line) and the new one – all on the same lines (#147)
    assert seen["measured"] == [("old.safetensors", "eval.lst"), (t.BASE.name, "eval.lst"), ("best_0.93.safetensors", "eval.lst")]
    assert res == {"ok": True, "model": str(tmp_path / "out" / "best_0.93.safetensors"), "accuracy": 0.8825,
                   "base_accuracy": 0.715, "start_accuracy": 0.38}


def test_a_turbo_that_can_be_given_lines_to_measure_on_says_so():
    assert int(_turbo().VERSION) >= 4   # PenPal sends party's lines only to such a Turbo
