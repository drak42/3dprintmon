"""Read a printer's status from Moonraker, the web API of Klipper printers.

One request, ``GET /printer/objects/query``, gives the job's state, file,
progress, times, layers, nozzle height and temperatures. What the job's file
says about itself (time estimate, layer count, thumbnail) comes from
``GET /server/files/metadata`` or, when Moonraker has not indexed it (the
Creality K2), from the first and last few kilobytes of the file itself. It is
fetched once per file. A camera snapshot comes from a configured URL or
Moonraker's webcam list. Only the Python standard library is used, and only
GET requests are sent: this module never changes anything on the printer.
"""

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from printmon.fileinfo import HEAD_BYTES, TAIL_BYTES, FileInfo, parse_gcode_ends
from printmon.status import PrinterStatus, parse_status

OBJECTS = (
    "print_stats",
    "display_status",
    "virtual_sdcard",
    "webhooks",
    "extruder",
    "heater_bed",
    "gcode_move",
)
"""The printer objects asked for on every check (and subscribed to over the websocket)."""

QUERY = "/printer/objects/query?" + "&".join(OBJECTS)

DEFAULT_TIMEOUT_SECONDS = 5.0
MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024


class PrinterError(Exception):
    """Raised when a printer cannot be reached or answers with something unexpected."""


class MoonrakerClient:
    """Check one printer's status through Moonraker."""

    def __init__(
        self,
        name: str,
        url: str,
        *,
        api_key: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        """Create a client for the printer at ``url`` (such as ``http://192.168.1.20:7125``)."""
        self.name = name
        self.url = normalise_url(url)
        self.api_key = api_key
        self._timeout = timeout
        self._files: dict[str, FileInfo] = {}

    @property
    def websocket_url(self) -> str:
        """Return the address of Moonraker's websocket."""
        parts = urlsplit(self.url)
        scheme = "wss" if parts.scheme == "https" else "ws"
        return urlunsplit((scheme, parts.netloc, parts.path + "/websocket", "", ""))

    def status(self) -> PrinterStatus:
        """Return the printer's status; an unreachable printer gives an offline status."""
        try:
            objects = self._status_objects()
        except PrinterError as error:
            return PrinterStatus(printer=self.name, online=False, message=str(error))
        return self.status_from(objects)

    def status_from(self, objects: dict[str, Any]) -> PrinterStatus:
        """Return the status for a set of printer objects, adding the job's file info."""
        stats = objects.get("print_stats")
        filename = stats.get("filename") if isinstance(stats, dict) else None
        info = self.file_info(str(filename)) if filename else None
        return parse_status(self.name, objects, info)

    def file_info(self, filename: str) -> FileInfo:
        """Return what ``filename`` says about itself, fetched once per file."""
        if filename not in self._files:
            info = self._metadata_info(filename)
            if info.estimated_seconds is None or info.thumbnail is None:
                info = info.merged(self._file_ends_info(filename))
            self._files[filename] = info
        return self._files[filename]

    def snapshot(self, camera_url: str | None = None) -> bytes | None:
        """Return a camera picture from ``camera_url`` or Moonraker's first webcam, or None."""
        url = camera_url or self._webcam_snapshot_url()
        if not url:
            return None
        try:
            data = self._fetch(urljoin(self.url + "/", url), limit=MAX_SNAPSHOT_BYTES)
        except PrinterError:
            return None
        return data if data[:3] == b"\xff\xd8\xff" or data[:4] == b"\x89PNG" else None

    def _status_objects(self) -> dict[str, Any]:
        """Return the ``status`` object of the printer's object query."""
        result = self._get(QUERY)
        status = result.get("status") if isinstance(result, dict) else None
        if not isinstance(status, dict):
            raise PrinterError("Moonraker's answer has no printer status.")
        return status

    def _metadata_info(self, filename: str) -> FileInfo:
        """Return the file info Moonraker has indexed, if any."""
        try:
            metadata = self._get(f"/server/files/metadata?filename={quote(filename)}")
        except PrinterError:
            return FileInfo()
        if not isinstance(metadata, dict):
            return FileInfo()
        estimate = _positive(metadata.get("estimated_time"))
        layers = _positive(metadata.get("layer_count"))
        return FileInfo(
            estimated_seconds=estimate,
            total_layers=int(layers) if layers else None,
            first_layer_height=_positive(metadata.get("first_layer_height")),
            thumbnail=self._metadata_thumbnail(filename, metadata.get("thumbnails")),
        )

    def _metadata_thumbnail(self, filename: str, thumbnails: Any) -> bytes | None:
        """Return the largest indexed thumbnail up to 400 px, or None."""
        if not isinstance(thumbnails, list):
            return None
        usable = [
            item
            for item in thumbnails
            if isinstance(item, dict)
            and isinstance(item.get("relative_path"), str)
            and isinstance(item.get("width"), int)
            and item["width"] <= 400
        ]
        if not usable:
            return None
        best = max(usable, key=lambda item: item["width"])
        folder = filename.rsplit("/", 1)[0] + "/" if "/" in filename else ""
        try:
            data = self._fetch(
                "/server/files/gcodes/" + quote(folder + best["relative_path"]), limit=2 * 1024**2
            )
        except PrinterError:
            return None
        return data if data.startswith(b"\x89PNG") else None

    def _file_ends_info(self, filename: str) -> FileInfo:
        """Return what the first and last few kilobytes of the G-code file say."""
        path = "/server/files/gcodes/" + quote(filename)
        try:
            head = self._fetch(path, byte_range=f"bytes=0-{HEAD_BYTES - 1}", limit=HEAD_BYTES)
            tail = self._fetch(path, byte_range=f"bytes=-{TAIL_BYTES}", limit=TAIL_BYTES)
        except PrinterError:
            return FileInfo()
        return parse_gcode_ends(
            head.decode("utf-8", errors="replace"), tail.decode("utf-8", errors="replace")
        )

    def _webcam_snapshot_url(self) -> str | None:
        """Return the snapshot address of Moonraker's first enabled webcam, if any."""
        try:
            result = self._get("/server/webcams/list")
        except PrinterError:
            return None
        cams = result.get("webcams") if isinstance(result, dict) else None
        for cam in cams if isinstance(cams, list) else []:
            if isinstance(cam, dict) and cam.get("enabled", True) and cam.get("snapshot_url"):
                return str(cam["snapshot_url"])
        return None

    def _get(self, path: str) -> Any:
        """Send a GET request and return the ``result`` of Moonraker's JSON answer."""
        raw = self._fetch(path, accept="application/json")
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PrinterError(f"{self.url} did not answer like Moonraker.") from error
        if not isinstance(body, dict) or "result" not in body:
            raise PrinterError(f"{self.url} did not answer like Moonraker.")
        return body["result"]

    def _fetch(
        self,
        path_or_url: str,
        *,
        accept: str = "*/*",
        byte_range: str | None = None,
        limit: int = 1024**2,
    ) -> bytes:
        """Send a GET request and return up to ``limit`` bytes of the answer."""
        url = path_or_url if "://" in path_or_url else self.url + path_or_url
        request = Request(url, headers={"Accept": accept})
        if byte_range:
            request.add_header("Range", byte_range)
        if self.api_key and url.startswith(self.url):
            request.add_header("X-Api-Key", self.api_key)
        try:
            with urlopen(request, timeout=self._timeout) as response:  # noqa: S310
                return bytes(response.read(limit))
        except HTTPError as error:
            raise PrinterError(f"Moonraker answered {error.code} {error.reason}.") from error
        except (URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise PrinterError(f"Cannot reach {self.url}: {reason}") from error


def normalise_url(url: str, *, default_port: bool = True) -> str:
    """Return a printer address as a base URL: ``192.168.1.20`` becomes ``http://192.168.1.20:7125``.

    With ``default_port=False`` no port is added (for addresses written for
    another program, which means them as given). Raises ``ValueError`` if it is
    not an http(s) address.
    """
    text = url.strip().rstrip("/")
    if "://" not in text:
        text = "http://" + text
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"Not a printer address: {url!r}. Use http://host:port.")
    if default_port and parts.port is None and parts.scheme == "http" and not parts.path:
        text = f"{text}:7125"
    return text


def _positive(value: Any) -> float | None:
    """Return ``value`` if it is a positive number, else None."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        return float(value)
    return None
