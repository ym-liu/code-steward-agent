import json
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

TIMEOUT_SECONDS = 600  # one answer, at most
CHECK_SECONDS = 1.0  # how often `generate` asks whether to stop


class OllamaError(Exception):
    """Ollama isn't running, or answered with an error."""


@dataclass(frozen=True, kw_only=True)
class Generated:
    text: str
    prompt_tokens: int
    output_tokens: int
    seconds: float


class OllamaClient:
    """Talks to Ollama on this computer through its HTTP API.

    Plain sockets instead of an HTTP library: a read with a timeout can be retried, so `generate` can check
    between reads whether to stop, then close the connection, which makes Ollama stop working on the answer.
    """

    def __init__(self, url: str) -> None:
        parsed = urlparse(url)
        self._url = url
        self._address = (parsed.hostname or "127.0.0.1", parsed.port or 11434)

    def list_models(self) -> dict[str, int]:
        """Pulled models and their size in bytes."""
        models = self._call("GET", "/api/tags")["models"]
        return {model["name"]: model["size"] for model in models}

    def list_loaded(self) -> list[str]:
        """Models in memory now."""
        return [model["name"] for model in self._call("GET", "/api/ps")["models"]]

    def generate(
        self,
        *,
        model: str,
        prompt: str,
        schema: dict[str, Any],
        options: dict[str, Any],
        keep_alive: str,
        should_stop: Callable[[], bool],
    ) -> Generated | None:
        """One answer in the JSON shape of `schema`. `None` if `should_stop` said so before it was done."""
        body = {
            "model": model,
            "prompt": prompt,
            "format": schema,
            "options": options,
            "keep_alive": keep_alive,
            "stream": False,
            "think": False,  # thinking models write ~1400 hidden tokens per answer: 7x slower, same answers
        }
        data = self._call("POST", "/api/generate", body, should_stop)
        if data is None:
            return None
        return Generated(
            text=data["response"],
            prompt_tokens=data.get("prompt_eval_count", 0),
            output_tokens=data.get("eval_count", 0),
            seconds=data.get("total_duration", 0) / 1e9,
        )

    def _call(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> Any:
        """The JSON answer. `None` if stopped."""
        payload = json.dumps(body).encode() if body is not None else b""
        request = (
            f"{method} {path} HTTP/1.1\r\nHost: {self._address[0]}\r\nConnection: close\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n\r\n"
        ).encode()
        try:
            connection = socket.create_connection(self._address, timeout=CHECK_SECONDS)
        except OSError as error:
            raise OllamaError(f"Can't reach Ollama at {self._url}: {error}") from error

        with connection:
            try:
                connection.sendall(request + payload)
                response = _receive(connection, should_stop)
            except OSError as error:
                raise OllamaError(f"Ollama at {self._url} stopped answering: {error}") from error
        if response is None:
            return None
        return _parse(response)


def _receive(connection: socket.socket, should_stop: Callable[[], bool]) -> bytes | None:
    """Everything until Ollama closes the connection. `None` if `should_stop` said so first."""
    chunks = []
    waited = 0.0
    while True:
        try:
            chunk = connection.recv(65536)
        except TimeoutError:
            waited += CHECK_SECONDS
            if should_stop():
                return None
            if waited > TIMEOUT_SECONDS:
                raise TimeoutError(f"no answer in {TIMEOUT_SECONDS} seconds") from None
            continue
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


def _parse(response: bytes) -> Any:
    head, _, body = response.partition(b"\r\n\r\n")
    status_line, *header_lines = head.decode("latin-1").split("\r\n")
    status = int(status_line.split()[1])
    headers = {}
    for line in header_lines:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip().lower()
    if headers.get("transfer-encoding") == "chunked":
        body = _join_chunks(body)
    if status != 200:
        raise OllamaError(f"Ollama answered {status}: {body.decode(errors='replace')[:200]}")
    return json.loads(body)


def _join_chunks(body: bytes) -> bytes:
    """Decode HTTP chunked encoding: size in hex, then that many bytes, until a size of 0."""
    parts = []
    while body:
        size_line, _, body = body.partition(b"\r\n")
        size = int(size_line.split(b";")[0], 16)
        if size == 0:
            break
        parts.append(body[:size])
        body = body[size + 2 :]
    return b"".join(parts)
