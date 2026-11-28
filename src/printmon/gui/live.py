"""Follow a printer live over Moonraker's websocket.

The connection subscribes to the same printer objects a regular check asks
for, keeps the full set up to date from Moonraker's ``notify_status_update``
messages, and hands it on at most twice a second. If the connection drops it
says so (the tray then checks the printer at once, so a printer switched off
mid-print is noticed) and tries again every few seconds. Turning the
objects into a status is the tray's job.
"""

import json
import logging
from typing import Any

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkRequest
from PySide6.QtWebSockets import QWebSocket

from printmon.moonraker import OBJECTS

RECONNECT_MILLISECONDS = 10_000
COALESCE_MILLISECONDS = 500

logger = logging.getLogger("printmon")


class LiveConnection(QObject):
    """One printer's websocket subscription."""

    updated = Signal(str, object)
    """(printer name, full printer objects) after a change."""

    lost = Signal(str)
    """(printer name) when the connection drops."""

    def __init__(self, name: str, url: str, api_key: str | None = None) -> None:
        """Create a connection to Moonraker's websocket at ``url``; call :meth:`start`."""
        super().__init__()
        self.name = name
        self._url = url
        self._api_key = api_key
        self._objects: dict[str, Any] = {}
        self._connected = False
        self._stopped = False
        self._socket = QWebSocket()
        self._socket.connected.connect(self._on_connected)
        self._socket.disconnected.connect(self._on_disconnected)
        self._socket.textMessageReceived.connect(self._on_message)
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.setInterval(RECONNECT_MILLISECONDS)
        self._retry.timeout.connect(self._open)
        self._flush = QTimer(self)
        self._flush.setSingleShot(True)
        self._flush.setInterval(COALESCE_MILLISECONDS)
        self._flush.timeout.connect(self._emit)

    @property
    def connected(self) -> bool:
        """Return whether the subscription is running."""
        return self._connected

    def start(self) -> None:
        """Open the connection (and keep reopening it until :meth:`stop`)."""
        self._stopped = False
        self._open()

    def stop(self) -> None:
        """Close the connection for good."""
        self._stopped = True
        self._retry.stop()
        self._flush.stop()
        self._socket.close()

    def _open(self) -> None:
        """Connect to the websocket."""
        request = QNetworkRequest(QUrl(self._url))
        if self._api_key:
            request.setRawHeader(b"X-Api-Key", self._api_key.encode())
        self._socket.open(request)

    def _on_connected(self) -> None:
        """Subscribe to the printer objects."""
        self._connected = True
        logger.debug("Live connection to %s open.", self.name)
        self._socket.sendTextMessage(subscribe_message())

    def _on_disconnected(self) -> None:
        """Say the connection dropped, and try again later."""
        was_connected, self._connected = self._connected, False
        if was_connected:
            logger.debug("Live connection to %s lost.", self.name)
            self.lost.emit(self.name)
        if not self._stopped:
            self._retry.start()

    def _on_message(self, text: str) -> None:
        """Merge a subscription answer or status update into the objects."""
        changes = status_changes(text)
        if changes is None:
            return
        if changes.get("__reset__"):
            self._objects = {}
            self._socket.sendTextMessage(subscribe_message())  # Klipper restarted: resubscribe
            return
        merge(self._objects, changes)
        if not self._flush.isActive():
            self._flush.start()

    def _emit(self) -> None:
        """Hand on the full objects."""
        if self._objects:
            self.updated.emit(self.name, json.loads(json.dumps(self._objects)))


def subscribe_message() -> str:
    """Return the JSON-RPC request that subscribes to the printer objects."""
    return json.dumps(
        {
            "jsonrpc": "2.0",
            "method": "printer.objects.subscribe",
            "params": {"objects": {name: None for name in OBJECTS}},
            "id": 1,
        }
    )


def status_changes(text: str) -> dict[str, Any] | None:
    """Return the printer objects changed by a websocket message, or None if none changed.

    A subscription answer gives the full objects; ``notify_status_update``
    gives the changed fields; ``notify_klippy_ready`` returns ``{"__reset__": True}``
    so the caller subscribes again.
    """
    try:
        message = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(message, dict):
        return None
    if message.get("method") == "notify_status_update":
        params = message.get("params")
        if isinstance(params, list) and params and isinstance(params[0], dict):
            return params[0]
        return None
    if message.get("method") == "notify_klippy_ready":
        return {"__reset__": True}
    result = message.get("result")
    if message.get("id") == 1 and isinstance(result, dict) and isinstance(result.get("status"), dict):
        status: dict[str, Any] = result["status"]
        return status
    return None


def merge(objects: dict[str, Any], changes: dict[str, Any]) -> None:
    """Merge changed fields into ``objects``, keeping the fields that did not change."""
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(objects.get(key), dict):
            merge(objects[key], value)
        else:
            objects[key] = value
