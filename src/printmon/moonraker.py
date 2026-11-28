"""Read a printer's status from Moonraker, the web API of Klipper printers.

One request, ``GET /printer/objects/query``, gives the job's state, file,
progress, times and the temperatures. The slicer's time estimate for the
file comes from ``GET /server/files/metadata`` and is kept per file, so it is
asked once per job. Only the Python standard library is used, and only GET
requests are sent: this module never changes anything on the printer.
"""

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from printmon.status import PrinterStatus, parse_status

QUERY = (
    "/printer/objects/query?print_stats&display_status&virtual_sdcard"
    "&webhooks&extruder&heater_bed"
)
"""The objects asked for on every check."""

DEFAULT_TIMEOUT_SECONDS = 5.0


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
        self._api_key = api_key
        self._timeout = timeout
        self._estimates: dict[str, float | None] = {}

    def status(self) -> PrinterStatus:
        """Return the printer's status; an unreachable printer gives an offline status."""
        try:
            objects = self._status_objects()
        except PrinterError as error:
            return PrinterStatus(printer=self.name, online=False, message=str(error))
        stats = objects.get("print_stats")
        filename = stats.get("filename") if isinstance(stats, dict) else None
        estimate = self._estimate(str(filename)) if filename else None
        return parse_status(self.name, objects, estimate)

    def _status_objects(self) -> dict[str, Any]:
        """Return the ``status`` object of the printer's object query."""
        result = self._get(QUERY)
        status = result.get("status") if isinstance(result, dict) else None
        if not isinstance(status, dict):
            raise PrinterError("Moonraker's answer has no printer status.")
        return status

    def _estimate(self, filename: str) -> float | None:
        """Return the slicer's time estimate for ``filename``, asking once per file."""
        if filename not in self._estimates:
            try:
                metadata = self._get(f"/server/files/metadata?filename={quote(filename)}")
                value = metadata.get("estimated_time") if isinstance(metadata, dict) else None
                self._estimates[filename] = (
                    float(value) if isinstance(value, int | float) and value > 0 else None
                )
            except PrinterError:
                self._estimates[filename] = None
        return self._estimates[filename]

    def _get(self, path: str) -> Any:
        """Send a GET request and return the ``result`` of Moonraker's JSON answer."""
        request = Request(self.url + path, headers={"Accept": "application/json"})
        if self._api_key:
            request.add_header("X-Api-Key", self._api_key)
        try:
            with urlopen(request, timeout=self._timeout) as response:  # noqa: S310
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            raise PrinterError(f"Moonraker answered {error.code} {error.reason}.") from error
        except (URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise PrinterError(f"Cannot reach {self.url}: {reason}") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PrinterError(f"{self.url} did not answer like Moonraker.") from error
        if not isinstance(body, dict) or "result" not in body:
            raise PrinterError(f"{self.url} did not answer like Moonraker.")
        return body["result"]


def normalise_url(url: str) -> str:
    """Return a printer address as a base URL: ``192.168.1.20`` becomes ``http://192.168.1.20:7125``.

    Raises ``ValueError`` if it is not an http(s) address.
    """
    text = url.strip().rstrip("/")
    if "://" not in text:
        text = "http://" + text
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"Not a printer address: {url!r}. Use http://host:port.")
    if parts.port is None and parts.scheme == "http" and not parts.path:
        text = f"{text}:7125"
    return text
