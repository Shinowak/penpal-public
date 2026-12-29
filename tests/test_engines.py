"""The AI engine the teacher chose (#208): with Magnitude, PenPal's requests reach its interface and come back as if from
Ollama. Only the engine is replaced: a small server on this computer that answers like Magnitude, and its command."""
import json
import stat
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from penpal import catalog, config, engines, ollama

SCHEMA = {"type": "object", "properties": {"points": {"type": "number"}, "note": {"type": "string"}}, "required": ["points", "note"]}
MODEL = "hf:someone/Model-GGUF/model-q2.gguf"
COMMAND = '''#!%s
import json, pathlib, sys
f = pathlib.Path(__file__).with_name("state.json")
s = json.loads(f.read_text())
a = [x for x in sys.argv[1:] if x != "--json"]
s["calls"].append(a)
if a[:2] == ["models", "pull"]:
    if s.get("refuse"):
        print(json.dumps({"error": {"message": s["refuse"], "code": "model_command_error"}})); f.write_text(json.dumps(s)); sys.exit(1)
    if s.get("local"):  # the files are in another program's folder: Magnitude uses them there, under a name of its own
        print(json.dumps({"_tag": "HuggingFace", "added": {"modelId": s["id"], "outcome": "AlreadyOnThisComputer"}}))
        s.update(have=True, id=s["local"], hf=s["id"])
    else:
        s["pulling"] = 3
        print(json.dumps({"_tag": "HuggingFace", "added": {"modelId": s["id"], "outcome": "Installing"}}))
elif a[:2] == ["models", "show"]:
    print(json.dumps({"inspection": {"versions": [{"modelId": "hf:other"}, {"modelId": s.get("hf"), "onThisComputer": s["id"]}]}}))
elif a[:2] == ["models", "stop"]:
    s["ready"] = False; print("{}")
elif a[:2] == ["models", "list"]:
    n = s.get("pulling", 0)
    if n:
        st = {"_tag": "Installing", "progress": {"stage": "downloading", "completedBytes": (4 - n) * 100, "totalBytes": 400}}
        s["pulling"] = n - 1
        s["have"] = True
    else:
        st = {"_tag": "Installed", "residencyState": {"_tag": "Ready" if s.get("ready") else "Unloaded"}}
    print(json.dumps({"models": [{"modelId": s["id"], "acquisitionState": st, "drafterPending": False}] if s.get("have") else []}))
else:
    print("{}")
f.write_text(json.dumps(s))
'''


@pytest.fixture
def magnitude(sandbox, tmp_path, monkeypatch):
    """magnitude.answers: what the AI writes, one after the other (the last one again and again); .asked: the requests"""
    class M:
        answers, think, asked, cut, status = ['{"points": 2, "note": "ok"}'], "", [], False, 200
        slow = left = False
        error = "out of memory"
    m = M()
    m.asked = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"object": "list", "data": []}')

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            m.asked.append((self.path, body))
            self.send_response(m.status)
            self.end_headers()
            if m.status != 200:
                self.wfile.write(json.dumps({"error": {"message": m.error, "type": "server_error"}}).encode())
                return
            text = m.answers.pop(0) if len(m.answers) > 1 else m.answers[0]
            send = lambda d: self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")  # noqa: E731
            if m.think:
                send({"choices": [{"index": 0, "delta": {"reasoning_content": m.think}}]})
            if m.slow:  # writes on and on, as an engine does in a long answer; the connection ends with the answer
                end = time.time() + 8
                try:
                    while time.time() < end:
                        send({"choices": [{"index": 0, "delta": {"content": "x "}}]})
                        time.sleep(0.002)
                except OSError:
                    m.left = True
                return
            if isinstance(text, dict):
                return send(text)
            if isinstance(text, list):  # tool calls, in pieces as the engine sends them
                for d in text:
                    send({"choices": [{"index": 0, "delta": {"tool_calls": [d]}}]})
            else:
                for i in range(0, len(text), 7):
                    send({"choices": [{"index": 0, "delta": {"content": text[i:i + 7]}}]})
            if m.cut:
                return
            send({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
            send({"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 5}})
            self.wfile.write(b"data: [DONE]\n\n")
    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    monkeypatch.setenv("PENPAL_MAGNITUDE_URL", f"http://127.0.0.1:{server.server_port}/inference/v1")
    home = tmp_path / "home"
    exe = home / ".magnitude" / "bin" / ("magnitude.exe" if sys.platform == "win32" else "magnitude")
    exe.parent.mkdir(parents=True)
    exe.write_text(COMMAND % sys.executable)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    state = exe.with_name("state.json")
    state.write_text(json.dumps({"id": MODEL, "calls": []}))
    monkeypatch.setattr(engines.Path, "home", lambda: home)
    m.state = lambda **kw: (kw and state.write_text(json.dumps({**json.loads(state.read_text()), **kw})), json.loads(state.read_text()))[1]
    config.update(engine="magnitude", model=MODEL, model_key="qwen4-35b-s", engine_models={"magnitude": {"qwen4-35b-s": MODEL}})
    yield m
    server.shutdown()


def test_an_answer_in_the_form_that_was_asked_for(magnitude):
    got = ollama.chat_json(MODEL, [{"role": "user", "content": "Bewerte."}], SCHEMA)
    assert got == {"points": 2, "note": "ok"}
    path, body = magnitude.asked[0]
    assert path == "/inference/v1/chat/completions" and body["model"] == MODEL
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    assert "Bewerte." in body["messages"][-1]["content"] and '"points"' in body["messages"][-1]["content"]  # the form beside the task
    assert body["reasoning_effort"] == "none"


def test_photos_and_thinking_reach_the_engine(magnitude):
    magnitude.think = "hm"
    text, final = ollama.chat(MODEL, [{"role": "user", "content": "Lies.", "images": ["QUJD"]}], think="high")
    assert text == '{"points": 2, "note": "ok"}' and final["eval_count"] == 5 and final["prompt_eval_count"] == 11
    body = magnitude.asked[0][1]
    kinds = [p["type"] for p in body["messages"][0]["content"]]
    assert kinds == ["image_url", "text"] and body["messages"][0]["content"][0]["image_url"]["url"].endswith("base64,QUJD")
    assert body["reasoning_effort"] == "high"
    assert body["max_tokens"] > ollama.ANSWER_ROOM  # room for the thinking on top of the answer


def test_stop_ends_a_long_answer_at_once(magnitude):
    magnitude.slow, out = True, {}

    def run():
        try:
            ollama.chat(MODEL, [{"role": "user", "content": "x"}])
        except ollama.Cancelled:
            out["ended"] = time.time()
    t = threading.Thread(target=run, daemon=True)
    t.start()
    time.sleep(0.7)
    asked = time.time()
    ollama.abort(t.ident)
    t.join(10)
    ollama.clear_abort(t.ident)
    assert out["ended"] - asked < 1
    time.sleep(0.3)
    assert magnitude.left  # the engine is told, too: it does not write on for nobody


def test_the_chat_uses_its_tools_with_magnitude(magnitude):
    magnitude.answers = [[{"index": 0, "id": "c1", "function": {"name": "grade"}}, {"index": 0, "function": {"arguments": '{"who":'}},
                          {"index": 0, "function": {"arguments": ' "A"}'}}], "fertig"]
    tools = [{"type": "function", "function": {"name": "grade", "parameters": {"type": "object", "properties": {}}}}]
    out = list(ollama.stream_chat(MODEL, [{"role": "user", "content": "Note?"}], tools=tools))
    calls = out[-1][1]
    assert calls[0]["function"] == {"name": "grade", "arguments": {"who": "A"}}
    # the conversation goes on with the call and its result, as chat.py keeps them
    history = [{"role": "user", "content": "Note?"}, {"role": "assistant", "content": "", "tool_calls": calls},
               {"role": "tool", "tool_name": "grade", "content": "7,5"}]
    assert "".join(v for k, v in ollama.stream_chat(MODEL, history, tools=tools) if k == "text") == "fertig"
    sent = magnitude.asked[1][1]["messages"]
    assert sent[1]["tool_calls"][0]["id"] == sent[2]["tool_call_id"]
    assert json.loads(sent[1]["tool_calls"][0]["function"]["arguments"]) == {"who": "A"}


def test_an_answer_in_the_wrong_form_is_asked_for_once_more(magnitude):
    magnitude.answers = ['{"points": 2, "note": ["a", "b"]}', '{"points": 3, "note": "ok"}']
    assert ollama.chat_json(MODEL, [{"role": "user", "content": "x"}], SCHEMA)["points"] == 3
    assert len(magnitude.asked) == 2


def test_twice_in_the_wrong_form_is_an_error_not_a_result(magnitude):
    magnitude.answers = ['{"points": 2, "note": ["a", "b"]}']
    with pytest.raises(ollama.OllamaError) as e:
        ollama.chat_json(MODEL, [{"role": "user", "content": "x"}], SCHEMA)
    assert e.value.key == "err_ollama" and len(magnitude.asked) == 2


def test_the_engines_own_error_is_told(magnitude):
    magnitude.status = 500
    with pytest.raises(ollama.OllamaError) as e:
        ollama.chat(MODEL, [{"role": "user", "content": "x"}])
    assert e.value.detail == "out of memory"


def test_a_model_is_downloaded_with_progress_and_gets_penpals_context(magnitude):
    seen = []
    name = ollama.pull("someone/Model-GGUF:Q2", lambda done, total, status: seen.append((done, total)), lambda *_: None)
    assert name == MODEL
    assert (100, 400) in seen and (300, 400) in seen
    assert ["models", "context", MODEL, str(ollama.CTX_LARGE)] in magnitude.state()["calls"]
    assert ollama.has_model(MODEL)


def test_a_model_that_is_already_there_is_used_under_its_own_name(magnitude):
    magnitude.state(local="local:model-q2:1234")
    assert ollama.pull("someone/Model-GGUF:Q2", lambda *a: None, lambda *_: None) == "local:model-q2:1234"


def test_a_refused_download_says_why(magnitude):
    magnitude.state(refuse="Needs more memory than this computer has.")
    with pytest.raises(ollama.OllamaError) as e:
        ollama.pull("someone/Model-GGUF:Q2", lambda *a: None, lambda *_: None)
    assert "more memory" in e.value.detail


def test_switching_the_ai_off_frees_the_memory_of_the_engine_in_use(magnitude):
    magnitude.state(have=True, ready=True)
    ollama.warm_up(MODEL)
    assert ollama.is_loaded(MODEL)
    assert ollama.unload_used() == [MODEL]
    assert ["models", "stop", MODEL] in magnitude.state()["calls"] and not ollama.is_loaded(MODEL)


def test_the_setup_tries_another_engine_while_the_old_one_stays_in_use(magnitude):
    config.update(engine="ollama")
    with engines.using("magnitude"):
        assert engines.current() is not None and ollama.is_running()
        other = []
        t = threading.Thread(target=lambda: other.append(engines.current()))
        t.start()
        t.join()
        assert other == [None]  # a job that runs meanwhile keeps Ollama
    assert engines.current() is None


def test_every_engine_offers_only_models_it_can_run(sandbox):
    hw = {"accel": "gpu", "vram_gb": 16, "ram_gb": 32, "disk_free_gb": 200}
    before = [m["key"] for m in catalog.recommend(hw)]
    assert "qwen38-q3" in before and not any(k.startswith("qwen4-") for k in before)
    mag = catalog.recommend(hw, engine="magnitude")
    assert {"qwen4-35b-s", "qwen4-35b-l"} <= {m["key"] for m in mag} and "qwen38-q3" not in [m["key"] for m in mag]
    assert catalog.plan(hw, engine="magnitude")["assess"] == "qwen4-35b-s"
    small = {"accel": "gpu", "vram_gb": 8, "ram_gb": 16, "disk_free_gb": 100}
    assert catalog.plan(small, engine="magnitude")["assess"] == "qwen4-35b-s"  # spread over the card and RAM (#322)
    assert catalog.plan(small | {"vram_gb": 6}, engine="magnitude")["assess"] != "qwen4-35b-s"


def test_thinking_levels_are_known_for_a_model_under_its_engines_name(magnitude):
    assert catalog.think_value(MODEL, "medium") == "low" and catalog.think_value(MODEL, "high") == "high"
    assert catalog.think_value(MODEL, None) is False


def _setup(api, **kw):
    seen = []
    api._emit = seen.append
    assert api.setup_models("single", "qwen4-35b-s", engine="magnitude", **kw)
    api._setup_thread.join(30)
    return [e for e in seen if e.get("type") == "setup"]  # the model is warmed up in the background afterwards


def test_the_setup_takes_the_engine_over_when_its_model_has_passed_the_test(magnitude):
    from penpal.app import Api
    config.update(engine="ollama", model="qwen3.8:27b", model_key="qwen38-q3", read_model="qwen3.5:9b-q8_0",
                  read_model_key="qwen35-9b", engine_models={})
    seen = _setup(Api())
    assert seen[-1].get("finished"), seen[-1]
    s = config.load()
    assert (s["engine"], s["model"], s["model_key"], s["setup_done"]) == ("magnitude", MODEL, "qwen4-35b-s", True)
    assert s["read_model"] is None  # a reading model of the old engine does not exist here
    assert any(e.get("progress") == 2 and e["done"] == 200 for e in seen)


def test_a_failed_setup_leaves_the_engine_and_the_model_in_use(magnitude):
    from penpal.app import Api
    magnitude.state(refuse="No kernels for this architecture.")
    config.update(engine="ollama", model="qwen3.8:27b", model_key="qwen38-q3")
    seen = _setup(Api())
    assert seen[-1]["error"] == "err_ollama" and "kernels" in seen[-1]["detail"]
    s = config.load()
    assert (s["engine"], s["model"], s["model_key"]) == ("ollama", "qwen3.8:27b", "qwen38-q3")


def test_a_chosen_folder_for_another_engine_does_not_move_ollamas_models(magnitude, tmp_path):
    from penpal.app import Api
    config.update(engine="ollama", model="qwen3.8:27b", model_key="qwen38-q3", engine_models={})
    _setup(Api(), places={"models": str(tmp_path / "ki")})
    s = config.load()
    assert s["models_dir"] is None and s["engine_dirs"] == {"magnitude": str(tmp_path / "ki")}


def test_the_setup_shows_the_folder_of_the_engine_being_set_up(magnitude):
    from penpal.app import Api
    config.update(engine="ollama")
    api = Api()
    rows = api.storage_overview(25, "magnitude")
    assert "ollama" not in rows and rows["models"]["path"].endswith("models") and ".magnitude" in rows["models"]["path"]
    assert "ollama" in api.storage_overview(25)


# ---------------------------------------------------------------- Strata (#209)

STRATA = '''#!%s
import json, os, pathlib, sys
d = pathlib.Path(os.environ["STRATA_DATA_DIR"])
f = d / "state.json"
s = json.loads(f.read_text())
a = sys.argv[1:]
s["calls"].append(a)
if "--plan" in a:  # only says what it would do
    print(json.dumps({"plan": {"download": {"gb": 38.2}}}))
elif a == ["--version"]:
    print("strata 0.1.85 (/some/where/python3.12)")
elif "--stop" in a:
    s["up"] = False
elif a[0] == "update":
    s["engine"] = True
elif a[0] in ("launch", "--yes"):  # --yes: called as its installer
    assert s.get("engine") or a[0] == "launch"
    if s.get("full") and a[0] == "--yes":
        print("  [ok] size\\n  [X]  not enough free disk space: need ~62 GB\\nSetup stopped."); sys.exit(1)
    c = pathlib.Path(os.environ["STRATA_INSTALL_DIR"]) / "strata-qwen4-35b-a3b-ud-q4_k_m.json"
    c.parent.mkdir(parents=True, exist_ok=True)
    if not c.exists():
        n = int(a[a.index("--vision-tokens") + 1]) if "--vision-tokens" in a else 300
        c.write_text(json.dumps({"vision": {"max_tokens": n}}))
    s["tokens"] = json.loads(c.read_text())["vision"]["max_tokens"]
    s["up"] = a[0] == "launch"
    if "dflash2" in a and not s.get("offline"):  # named at the start, it is downloaded; offline it starts without
        p = pathlib.Path(a[a.index("--data-dir") + 1]) / "dflash2" / "qwen4.pack"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()
f.write_text(json.dumps(s))
'''


@pytest.fixture
def strata(magnitude, tmp_path, monkeypatch):
    """Strata beside the same small server: it answers only while the command has launched it."""
    eng, home = engines.ENGINES["strata"], tmp_path / "strata"
    exe = home / "bin" / ("strata.exe" if sys.platform == "win32" else "strata")
    exe.parent.mkdir(parents=True)
    exe.write_text(STRATA % sys.executable)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    term = home / "terminal" / "current"
    (term / "python" / "bin").mkdir(parents=True)
    (term / "setup.py").write_text(STRATA % sys.executable)
    (term / "python" / "bin" / "python3").symlink_to(sys.executable)
    state = home / "state.json"
    state.write_text(json.dumps({"calls": [], "up": False}))
    monkeypatch.setenv("PENPAL_STRATA_URL", engines.ENGINES["magnitude"].url)
    monkeypatch.setattr(type(eng), "home", lambda self: home)
    monkeypatch.setattr(type(eng), "_limited", lambda self, cmd: cmd)
    monkeypatch.setattr(type(eng), "_serving", lambda self: json.loads(state.read_text())["up"])
    monkeypatch.setattr(engines, "free_ram_gb", lambda: 26.0)
    monkeypatch.setattr(eng, "_closed", False)
    magnitude.state = lambda **kw: (kw and state.write_text(json.dumps({**json.loads(state.read_text()), **kw})), json.loads(state.read_text()))[1]
    config.update(engine="strata", model="strata:UD-Q4_K_M", model_key="qwen4-35b-l",
                  engine_models={"strata": {"qwen4-35b-l": "strata:UD-Q4_K_M"}})
    return magnitude


def _launches(s):
    return [c for c in s.state()["calls"] if c[0] == "launch" and not {"--stop", "--plan"} & set(c)]


def test_strata_starts_with_its_limits_when_work_comes(strata):
    assert ollama.chat_json("strata:UD-Q4_K_M", [{"role": "user", "content": "x"}], SCHEMA)["points"] == 2
    ollama.chat("strata:UD-Q4_K_M", [{"role": "user", "content": "x"}])
    (cmd,) = _launches(strata)  # once, not for every request
    assert "resident-budget-gib=7" in cmd and "conversation-cache-mib=0" in cmd and cmd[cmd.index("--context") + 1] == "32k"
    assert ollama.unload_used() == ["strata:UD-Q4_K_M"] and not ollama.is_loaded("strata:UD-Q4_K_M")


def test_strata_is_not_started_with_too_little_free_memory(strata, monkeypatch):
    monkeypatch.setattr(engines, "free_ram_gb", lambda: 9.0)
    with pytest.raises(ollama.OllamaError) as e:
        ollama.chat("strata:UD-Q4_K_M", [{"role": "user", "content": "x"}])
    assert e.value.key == "err_ram" and not _launches(strata)


def test_strata_reads_pictures_in_detail(strata):
    assert ollama.pull("UD-Q4_K_M", lambda *a: None, lambda *_: None) == "strata:UD-Q4_K_M"
    ollama.warm_up("strata:UD-Q4_K_M")
    assert strata.state()["tokens"] == 3000


def test_an_answer_strata_itself_refused_is_asked_for_once_more(strata):
    refused = {"error": {"message": "model did not return valid JSON", "code": "structured_output_failed"}}
    strata.answers = [refused, '{"points": 3, "note": "ok"}']
    assert ollama.chat_json("strata:UD-Q4_K_M", [{"role": "user", "content": "x"}], SCHEMA)["points"] == 3
    strata.answers = [refused]
    with pytest.raises(ollama.OllamaError) as e:
        ollama.chat_json("strata:UD-Q4_K_M", [{"role": "user", "content": "x"}], SCHEMA)
    assert "valid JSON" in e.value.detail


# ---------------------------------------------------------------- found in the review (#208, #209)

def test_trying_another_engine_in_another_folder_does_not_lose_strata(magnitude, tmp_path, monkeypatch):
    from penpal.app import Api
    mine = tmp_path / "mine"
    config.update(engine="strata", model="strata:UD-Q4_K_M", model_key="qwen4-35b-l", engine_dirs={"strata": str(mine)})
    magnitude.state(refuse="no")
    seen = _setup(Api(), places={"models": str(tmp_path / "other")})
    assert seen[-1].get("error")
    assert engines.ENGINES["strata"].home() == mine / "strata" and config.load()["engine"] == "strata"


def test_a_model_whose_test_fails_does_not_stay_in_the_memory(magnitude):
    from penpal.app import Api
    config.update(engine="ollama", model="qwen3.8:27b", model_key="qwen38-q3", engine_models={})
    magnitude.status = 500
    seen = _setup(Api())
    assert seen[-1]["error"] == "err_ollama" and config.load()["engine"] == "ollama"
    assert ["models", "stop", MODEL] in magnitude.state()["calls"]


def test_a_job_waits_while_the_new_engine_is_tried_and_then_uses_it(magnitude, monkeypatch):
    from penpal.app import Api
    config.update(engine="ollama", model="qwen3.8:27b", model_key="qwen38-q3", engine_models={})
    api, used, real = Api(), [], ollama.warm_up

    def slow(model):
        if not used:
            api._runner.submit("ai", "ai", lambda report: used.append((engines.name(), api._runner.model())))
            time.sleep(0.6)
            assert used == []  # it waits
        return real(model)
    monkeypatch.setattr(ollama, "warm_up", slow)
    assert _setup(api)[-1].get("finished")
    for _ in range(100):
        if used:
            break
        time.sleep(0.05)
    assert used == [("magnitude", MODEL)]


@pytest.mark.parametrize("first", ['[{"points": 1, "note": "x"}]', "keine Ahnung", 'Hier: {"points": 2, "note": ["a"]} – fertig'])
def test_every_kind_of_wrong_answer_is_asked_for_once_more(magnitude, first):
    magnitude.answers = [first, '{"points": 3, "note": "ok"}']
    assert ollama.chat_json(MODEL, [{"role": "user", "content": "x"}], SCHEMA)["points"] == 3
    assert len(magnitude.asked) == 2


def test_a_wrong_type_is_not_hidden_behind_a_missing_field(magnitude):
    magnitude.answers = ['{"note": ["a"]}']
    with pytest.raises(ollama.OllamaError):
        ollama.chat_json(MODEL, [{"role": "user", "content": "x"}], SCHEMA)


def test_an_answer_that_ends_in_the_middle_is_an_error(magnitude):
    magnitude.cut = True
    with pytest.raises(ollama.OllamaError) as e:
        ollama.chat(MODEL, [{"role": "user", "content": "x"}])
    assert "middle" in e.value.detail


def test_strata_downloads_without_starting(strata):
    ollama.pull("UD-Q4_K_M", lambda *a: None, lambda *_: None)
    (cmd,) = [c for c in strata.state()["calls"] if c[0] == "--yes"]
    assert "--no-start" in cmd and cmd[cmd.index("--vision-tokens") + 1] == "3000" and not _launches(strata)
    ollama.pull("UD-Q4_K_M", lambda *a: None, lambda *_: None)  # already there: not a second time
    assert len([c for c in strata.state()["calls"] if c[0] == "--yes"]) == 1


def test_why_strata_could_not_install_is_told(strata):
    strata.state(full=True)
    with pytest.raises(ollama.OllamaError) as e:
        ollama.pull("UD-Q4_K_M", lambda *a: None, lambda *_: None)
    assert e.value.detail == "not enough free disk space: need ~62 GB"


def test_stratas_version_is_a_number(strata):
    assert ollama.version() == "0.1.85"


def test_the_panel_says_when_strata_is_off(strata):
    from penpal.app import Api
    row = lambda: next(r for r in Api().modules()["rows"] if r["id"] == "engine")  # noqa: E731
    assert row()["on"] is False
    ollama.warm_up("strata:UD-Q4_K_M")
    assert row()["on"] is True


# ---------------------------------------------------------------- Strata's accelerator, chosen by the teacher (#209)

def _drafting(cmd):
    return cmd[cmd.index("--drafting") + 1]


def test_stratas_accelerator_is_off_until_the_teacher_chooses_it(strata):
    from penpal.app import Api
    ollama.warm_up("strata:UD-Q4_K_M")
    assert Api().set_setting("strata_accelerator", True)["strata_accelerator"] is True
    for _ in range(100):  # nothing is working: it is loaded anew with the next work
        if not strata.state()["up"]:
            break
        time.sleep(0.05)
    ollama.warm_up("strata:UD-Q4_K_M")
    assert [_drafting(c) for c in _launches(strata)] == ["off", "dflash2"]


def test_choosing_the_accelerator_does_not_cut_off_the_work_that_runs(strata):
    from penpal.app import Api
    api = Api()
    ollama.warm_up("strata:UD-Q4_K_M")
    with api._runner.ai_gate:
        api.set_setting("strata_accelerator", True)
        time.sleep(0.3)
        assert strata.state()["up"]
    for _ in range(100):
        if not strata.state()["up"]:
            break
        time.sleep(0.05)
    assert not strata.state()["up"]  # … but holds as soon as that work is done


def test_the_teacher_learns_when_the_accelerator_could_not_be_downloaded(strata):
    from penpal.app import Api
    api = Api()
    config.update(strata_accelerator=True)
    strata.state(offline=True)
    assert ollama.chat_json("strata:UD-Q4_K_M", [{"role": "user", "content": "x"}], SCHEMA)["points"] == 2  # the work goes on
    told = lambda: [i["key"] for s in api.notices()["sessions"] for i in s["items"]].count("nt_accelerator_missing")  # noqa: E731
    assert told() == 1
    ollama.unload_used()
    strata.state(offline=False)
    ollama.warm_up("strata:UD-Q4_K_M")
    assert told() == 1


# ---------------------------------------------------------------- Strata ends when it should (#249)

LOADING = '''#!%s
import os, pathlib, signal, subprocess, sys, time
pid = pathlib.Path(os.environ["STRATA_DATA_DIR"]) / "server.pid"
if "--stop" in sys.argv:
    if pid.exists():
        os.kill(int(pid.read_text()), signal.SIGTERM); pid.unlink()
elif "launch" in sys.argv:  # as the real one: the server is a service of its own, the command waits for it
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"], start_new_session=True)
    pid.with_suffix(".new").write_text(str(p.pid)); pid.with_suffix(".new").rename(pid)
    p.wait()
'''


def _until(cond, secs=5):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def loading(strata, tmp_path):
    """Strata that takes long to load; loading.started(): how many servers were started; .alive(): is one still there?"""
    if sys.platform != "linux":
        pytest.skip("looks at the processes of Linux")
    from penpal.app import Api
    engines.Path(engines.ENGINES["strata"].find_binary()).write_text(LOADING % sys.executable)

    class L:
        pid, servers, seen = tmp_path / "strata" / "server.pid", set(), []

        def __init__(self):
            self.api, self.seen = Api(), []
            self.servers = set()
            self.api._emit = self.api._runner.emit = self.seen.append

        def started(self):
            try:
                self.servers.add(int(self.pid.read_text()))
            except OSError:
                pass  # none, or just stopped
            return len(self.servers)

        def alive(self):
            self.started()
            stats = [engines.Path(f"/proc/{n}/stat") for n in self.servers]
            return any(f.exists() and f.read_text().split()[2] != "Z" for f in stats)

        def row(self, kind="engine"):
            return next(r for r in self.api.modules()["rows"] if r["id"].startswith(kind))

        def failed(self):
            return [e for e in self.seen if e["type"] == "ai_failed"]
    x = L()
    yield x
    engines.ENGINES["strata"].end()
    assert _until(lambda: not x.alive())


def _load(out):
    """Work that needs the model, in a thread of its own."""
    def job():
        try:
            ollama.warm_up("strata:UD-Q4_K_M")
        except ollama.OllamaError as e:
            out.append(e)
    t = threading.Thread(target=job, daemon=True)
    t.start()
    return t


@pytest.mark.parametrize("how", ["stop", "closing"])
def test_nothing_goes_on_loading_after_a_stop_or_when_penpal_closes(loading, how):
    ended = []
    t = _load(ended)
    assert _until(loading.started) and loading.alive()
    if how == "stop":
        ollama.abort(t.ident)
    else:
        engines.ENGINES["strata"].end()
        assert not loading.alive()  # at once: PenPal's process is gone right after
    t.join(5)
    ollama.clear_abort(t.ident)
    assert ended and _until(lambda: not loading.alive(), 1)


def test_the_panel_shows_that_the_ai_loads_and_can_end_it(loading):
    assert loading.api.module_set("engine", True)["ok"]
    assert _until(loading.started)
    for kind in ("engine", "model:"):
        row = loading.row(kind)
        assert row["loading"] and row["can"] and not row["on"]
    loading.api.module_set("engine", True)  # clicked again: no second load behind the first
    loading.api.module_set(loading.row("model:")["id"], True)
    assert loading.api.module_set("engine", False)["ok"]
    assert not loading.row()["loading"] and not loading.row("model:")["loading"] and not loading.alive()
    time.sleep(0.7)
    assert loading.started() == 1 and loading.failed() == []  # switched off: no failure


def test_the_model_can_be_switched_off_while_it_loads(loading):
    loading.api.module_set("engine", True)
    assert _until(loading.started)
    assert loading.api.module_set(loading.row("model:")["id"], False)["ok"]
    assert not loading.alive() and loading.failed() == []


@pytest.mark.parametrize("way", ["cancel_task", "pause_task"])
def test_stop_and_pause_reach_a_job_that_waits_for_the_load_of_the_switch(loading, way):
    loading.api.module_set("engine", True)
    assert _until(loading.started)
    r = loading.api._runner
    r.submit("ai", "ai", r.prepare_ai)
    assert _until(lambda: r.current)
    if way == "pause_task":
        r.current["resume"] = {"fn": "prepare_ai", "args": []}
    time.sleep(0.3)
    getattr(loading.api, way)()
    assert _until(lambda: not r.current, 3) and _until(lambda: not loading.alive(), 3)
    assert loading.started() == 1 and loading.failed() == []


def test_work_that_waits_for_a_load_does_not_start_it_again_when_it_is_switched_off_or_penpal_closes(loading):
    for end in (lambda: loading.api.module_set("engine", False), engines.ENGINES["strata"].end):
        before, ended = loading.started(), []
        loading.api.module_set("engine", True)
        assert _until(lambda: loading.started() > before)  # noqa: B023
        waits = _load(ended)
        time.sleep(0.3)
        end()
        waits.join(5)
        assert isinstance(ended[0], ollama.Cancelled) and not loading.alive() and loading.started() == before + 1


def test_the_engines_own_reason_is_told(strata, monkeypatch):
    from penpal.app import Api
    exe = engines.Path(engines.ENGINES["strata"].find_binary())
    exe.write_text(f"#!{sys.executable}\nimport sys\nprint('  [ok] size\\n  [X]  the driver is too old')\nsys.exit(1)\n")
    api, seen = Api(), []
    api._emit = seen.append
    api.module_set("engine", True)
    failed = lambda: [e for e in seen if e["type"] == "ai_failed"]  # noqa: E731
    assert _until(failed) and failed() == [{"type": "ai_failed", "key": "err_start", "why": "the driver is too old"}]


def test_a_strata_left_by_a_crash_ends_when_penpal_closes(strata, monkeypatch):
    strata.state(up=True)  # PenPal ended hard while it was loaded
    monkeypatch.setattr(ollama, "_USED", set())
    monkeypatch.setattr(engines.ENGINES["strata"], "_model", None)
    assert ollama.unload_used() == ["strata:UD-Q4_K_M"] and not strata.state()["up"]


def test_a_strata_left_by_a_crash_leaves_the_memory_after_the_idle_minutes(strata, monkeypatch):
    from penpal.app import Api
    strata.state(up=True)
    monkeypatch.setattr(ollama, "_USED", set())
    monkeypatch.setattr(engines.ENGINES["strata"], "_model", None)
    monkeypatch.setitem(ollama._LAST, "use", time.time() - 3600)
    assert Api().keep_ai_warm() == {"loaded": False} and not strata.state()["up"]


def test_switching_the_ai_on_says_why_it_does_not_start(strata, monkeypatch):
    from penpal.app import Api
    monkeypatch.setattr(engines, "free_ram_gb", lambda: 9.0)
    api, seen = Api(), []
    api._emit = seen.append
    assert api.module_set("engine", True)["ok"]
    failed = lambda: [e for e in seen if e["type"] == "ai_failed"]  # noqa: E731
    assert _until(failed) and failed() == [{"type": "ai_failed", "key": "err_ram", "why": ""}]  # the window shows it and keeps it


# ---------------------------------------------------------------- the graphics card is in use by another program

def test_a_busy_graphics_card_is_told_in_plain_words(magnitude):
    magnitude.status = 500
    magnitude.error = ("Not enough GPU memory (VRAM) right now. This model needs 4.6 GB of GPU memory (VRAM) and 107.5 MB is available. "
                       "Close other apps or services using the GPU, or choose a smaller model.")
    with pytest.raises(ollama.OllamaError) as e:
        ollama.chat_json(MODEL, [{"role": "user", "content": "x"}], SCHEMA)
    assert e.value.key == "err_vram" and "107.5 MB" in e.value.detail


def test_the_first_setup_starts_with_the_proposed_engine_later_the_one_in_use_stays(sandbox, monkeypatch):
    from penpal import hardware
    from penpal.app import Api
    monkeypatch.setattr(hardware, "detect", lambda: {"os": "linux", "accel": "gpu", "vram_gb": 16, "ram_gb": 32, "disk_free_gb": 300})
    monkeypatch.setattr(hardware, "free_disk_gb", lambda *a: 300)
    api = Api()
    config.update(setup_done=False)
    first = api.detect_hardware()
    assert first["engine"] == "magnitude" and first["plan"]["assess"] == "qwen4-35b-s"
    assert first["advice"]["magnitude"]["recommended"] and first["advice"]["ollama"]["model"]
    config.update(setup_done=True)
    assert api.detect_hardware()["engine"] == "ollama"


def test_corrected_hardware_brings_its_own_proposal_in_the_first_setup(sandbox, monkeypatch):
    """'Something wrong?' in the setup: 16 GB instead of 6 – the engine proposed then is the one ticked (#308)."""
    from penpal import hardware
    from penpal.app import Api
    monkeypatch.setattr(hardware, "detect", lambda: {"os": "linux", "accel": "gpu", "vram_gb": 6, "ram_gb": 32, "disk_free_gb": 300})
    monkeypatch.setattr(hardware, "free_disk_gb", lambda *a: 300)
    api = Api()
    config.update(setup_done=False)
    assert api.detect_hardware()["engine"] == "ollama"
    assert api.recommend_for({"vram_gb": 16})["engine"] == "magnitude"
    assert api.recommend_for({}, "ollama")["engine"] == "ollama"  # the teacher's own choice stays
