"""Shared test fixtures: an isolated settings file, a stand-in Moonraker, offscreen Qt."""

import json
import os
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the settings file at a temporary folder, never the real home folder."""
    path = tmp_path / "config" / "config.toml"
    monkeypatch.setenv("PRINTMON_CONFIG", str(path))
    return path


def k2_status(**print_stats: Any) -> dict[str, Any]:
    """Return a Moonraker object-query status shaped like a Creality K2 Plus's."""
    stats = {
        "filename": "kit/bracket.gcode",
        "total_duration": 1300.0,
        "print_duration": 1200.0,
        "state": "printing",
        "message": "",
    }
    stats.update(print_stats)
    return {
        "print_stats": stats,
        "display_status": {"progress": 0.25, "message": None},
        "virtual_sdcard": {"progress": 0.25, "is_active": True},
        "webhooks": {"state": "ready", "state_message": "Printer is ready"},
        "extruder": {"temperature": 220.1, "target": 220.0},
        "heater_bed": {"temperature": 60.2, "target": 60.0},
    }


@dataclass
class FakeMoonraker:
    """A stand-in Moonraker: answers object queries and file metadata on a local port."""

    url: str = ""
    status: dict[str, Any] = field(default_factory=k2_status)
    estimated_time: float | None = 4800.0
    requests: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    fail_with: int | None = None


@pytest.fixture
def fake_moonraker() -> Iterator[FakeMoonraker]:
    """Run a stand-in Moonraker on a free local port for one test."""
    fake = FakeMoonraker()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (http.server's name)
            parts = urlsplit(self.path)
            fake.requests.append((self.path, dict(self.headers)))
            if fake.fail_with is not None:
                self.send_error(fake.fail_with)
                return
            if parts.path == "/printer/objects/query":
                body: Any = {"result": {"eventtime": 1.0, "status": fake.status}}
            elif parts.path == "/server/files/metadata":
                name = parse_qs(parts.query).get("filename", [""])[0]
                body = {"result": {"filename": name, "estimated_time": fake.estimated_time}}
            else:
                self.send_error(404)
                return
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def closed_url() -> str:
    """Return the address of a local port nothing listens on."""
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}"
