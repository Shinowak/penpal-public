"""What breaks off in the middle is never taken for complete (#249): an answer of the AI, a model, a downloaded file.
Only the other side is replaced: a small server on this computer that ends the connection too early."""
import http.server
import json
import threading

import pytest

from penpal import ollama, syllabi, transcribe


@pytest.fixture
def server(monkeypatch):
    """server.send: what is written; server.length: the length that was announced"""
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a): pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(srv.length))
            self.end_headers()
            self.wfile.write(srv.send)
            self.close_connection = True

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")  # as Ollama answers
            self.end_headers()
            for event in srv.send:
                line = json.dumps(event).encode() + b"\n"
                self.wfile.write(b"%x\r\n%s\r\n" % (len(line), line))
            self.close_connection = True  # without the last chunk
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    srv.url = f"http://127.0.0.1:{srv.server_address[1]}"
    monkeypatch.setattr(ollama, "OLLAMA_URL", srv.url)
    yield srv
    srv.shutdown()


def _words(*words):
    return [{"message": {"content": w}, "done": False} for w in words]


def test_half_a_page_is_not_taken_for_the_whole_page(server):
    server.send = _words("Die Dampfmaschine\n", "machte Fabriken ")
    with pytest.raises(ollama.OllamaError) as e:
        transcribe.read_page("m", "QUJD")
    assert e.value.key == "err_ollama"


def test_half_a_chat_answer_is_not_taken_for_the_whole(server):
    server.send = _words("Anna hat ")
    with pytest.raises(ollama.OllamaError):
        list(ollama.stream_chat("m", [{"role": "user", "content": "x"}]))


def test_a_model_whose_download_broke_off_is_not_taken_as_there(server):
    server.send = [{"status": "pulling", "digest": "a", "total": 100, "completed": 40}]
    with pytest.raises(ollama.OllamaError):
        ollama.pull("m", lambda *a: None, lambda *a: None)
    server.send.append({"status": "success"})
    assert ollama.pull("m", lambda *a: None, lambda *a: None) == "m"


def test_a_program_whose_download_broke_off_is_not_run(server, tmp_path):
    server.send, server.length = b"#!/bin/sh\necho half\n", 1_000_000
    with pytest.raises(ollama.OllamaError) as e:
        ollama._download(server.url + "/install.sh", tmp_path / "install.sh", lambda *a: None)
    assert e.value.key == "err_offline"
    server.length = len(server.send)
    ollama._download(server.url + "/install.sh", tmp_path / "install.sh", lambda *a: None)
    assert (tmp_path / "install.sh").read_bytes() == server.send


def test_half_a_curriculum_is_not_taken_for_the_whole(server, monkeypatch):
    server.send, server.length = b"%PDF-1.7 half", 1_000_000
    monkeypatch.setattr(syllabi, "resolve", lambda entry, lang: (server.url + "/history.pdf", "en"))
    monkeypatch.setattr(syllabi.time, "sleep", lambda s: None)
    with pytest.raises(OSError):
        syllabi.download({})
