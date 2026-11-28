"""Shared test fixtures: an isolated settings file, a stand-in Moonraker, offscreen Qt."""

import gc
import json
import os
import struct
import threading
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")



def make_png(width: int = 2, height: int = 2) -> bytes:
    """Return a valid grey PNG picture of the given size."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + b"\x80\x80\x80" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


PNG = make_png()
"""A small valid PNG picture."""


@pytest.fixture(scope="session")
def qt_app() -> Iterator[Any]:
    """Return the one offscreen Qt application, and shut it down cleanly after the tests.

    Without this, Python may free the application before the windows that
    need it while exiting, and Qt crashes after the tests have passed.
    """
    widgets = pytest.importorskip("PySide6.QtWidgets")
    app = widgets.QApplication.instance() or widgets.QApplication([])
    yield app
    core = pytest.importorskip("PySide6.QtCore")
    gc.collect()
    for widget in app.topLevelWidgets():
        widget.hide()
        widget.deleteLater()
    app.sendPostedEvents(None, core.QEvent.Type.DeferredDelete)
    gc.collect()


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
    metadata_thumbnail: bytes | None = None
    files: dict[str, bytes] = field(default_factory=dict)
    """G-code files served from /server/files/gcodes/ (with Range support)."""

    webcams: list[dict[str, Any]] = field(default_factory=list)
    snapshot: bytes = PNG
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
                result: dict[str, Any] = {"filename": name, "estimated_time": fake.estimated_time}
                if fake.metadata_thumbnail is not None:
                    result["thumbnails"] = [
                        {"width": 32, "height": 32, "relative_path": ".thumbs/small.png"},
                        {"width": 300, "height": 300, "relative_path": ".thumbs/big.png"},
                    ]
                body = {"result": result}
            elif parts.path == "/server/webcams/list":
                body = {"result": {"webcams": fake.webcams}}
            elif parts.path == "/snapshot":
                self._send(200, fake.snapshot, "image/png")
                return
            elif parts.path.startswith("/server/files/gcodes/"):
                name = unquote(parts.path.removeprefix("/server/files/gcodes/"))
                if name.endswith(".thumbs/big.png") and fake.metadata_thumbnail is not None:
                    self._send(200, fake.metadata_thumbnail, "image/png")
                    return
                if name not in fake.files:
                    self.send_error(404)
                    return
                self._send_range(fake.files[name])
                return
            else:
                self.send_error(404)
                return
            self._send(200, json.dumps(body).encode(), "application/json")

        def _send_range(self, data: bytes) -> None:
            spec = self.headers.get("Range", "")
            if spec.startswith("bytes=-"):
                part = data[-int(spec.removeprefix("bytes=-")):]
            elif spec.startswith("bytes="):
                start, _, end = spec.removeprefix("bytes=").partition("-")
                part = data[int(start): int(end) + 1 if end else None]
            else:
                part = data
            self._send(206 if spec else 200, part, "text/plain")

        def _send(self, code: int, data: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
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
