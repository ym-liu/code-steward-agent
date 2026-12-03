import json
import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import cast

import pytest

from app.integrations.ai.ollama import OllamaClient, OllamaError
from app.integrations.system import SystemMonitor


class FakeServer(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), FakeOllama)
        self.requests: list[dict] = []
        self.delay = 0.0  # seconds before /api/generate answers
        self.fail = False  # /api/generate answers 500
        self.chunked = False  # answers in HTTP chunks


class FakeOllama(BaseHTTPRequestHandler):
    """Answers like Ollama."""

    @property
    def fake(self) -> FakeServer:
        return cast(FakeServer, self.server)

    def do_GET(self):
        if self.path == "/api/tags":
            self._send({"models": [{"name": "qwen", "size": 3000}]})
        else:
            self._send({"models": [{"name": "qwen"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.fake.requests.append(body)
        if self.fake.fail:
            self._send({"error": "model crashed"}, 500)
            return
        time.sleep(self.fake.delay)
        self._send({"response": '{"summary": "hi"}', "prompt_eval_count": 5, "eval_count": 7, "total_duration": 2e9})

    def _send(self, data, status=200):
        payload = json.dumps(data).encode()
        self.send_response(status)
        if self.fake.chunked:
            self.send_header("Transfer-Encoding", "chunked")
            half = len(payload) // 2
            parts = [payload[:half], payload[half:], b""]  # an empty chunk ends the body
            payload = b"".join(f"{len(part):x}\r\n".encode() + part + b"\r\n" for part in parts)
        else:
            self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        with suppress(OSError):  # the client hung up
            self.wfile.write(payload)

    def log_message(self, format, *args):
        pass


@pytest.fixture
def server():
    server = FakeServer()
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(server):
    return OllamaClient(f"http://127.0.0.1:{server.server_address[1]}")


def generate(client, should_stop=lambda: False):
    return client.generate(model="qwen", prompt="hi", schema={}, options={}, keep_alive="1m", should_stop=should_stop)


def test_lists_pulled_and_loaded_models(client):
    assert client.list_models() == {"qwen": 3000}
    assert client.list_loaded() == ["qwen"]


def test_generates_with_thinking_off(client, server):
    generated = generate(client)

    assert generated.text == '{"summary": "hi"}'
    assert (generated.prompt_tokens, generated.output_tokens, generated.seconds) == (5, 7, 2)
    assert server.requests[0]["think"] is False
    assert server.requests[0]["stream"] is False


def test_reads_chunked_answers(client, server):
    server.chunked = True

    assert generate(client).text == '{"summary": "hi"}'


def test_stops_waiting_when_asked(client, server, monkeypatch):
    monkeypatch.setattr("app.integrations.ai.ollama.CHECK_SECONDS", 0.05)
    server.delay = 5
    started = time.monotonic()

    assert generate(client, should_stop=lambda: True) is None
    assert time.monotonic() - started < 2


def test_error_answer_raises(client, server):
    server.fail = True

    with pytest.raises(OllamaError, match="500"):
        generate(client)


def test_unreachable_ollama_raises():
    with pytest.raises(OllamaError, match="Can't reach Ollama"):
        OllamaClient("http://127.0.0.1:1").list_models()


def test_system_monitor_reads_this_computer():
    monitor = SystemMonitor()

    assert 0 <= monitor.cpu_percent() <= 100
    assert 0 <= monitor.cpu_percent(excluding="ollama") <= 100
    assert monitor.cpu_count() >= 1
    assert monitor.available_memory() > 0
    assert monitor.on_battery() in (True, False)
