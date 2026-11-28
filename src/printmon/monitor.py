"""Check every configured printer and work out what changed since the last check.

:class:`Monitor` keeps each printer's last status, checks all printers (at the
same time when there are several), and returns their statuses with the events
worth notifying about, filtered by the settings. :func:`overall` sums up all
printers as one state for the tray icon. Nothing here draws or shows anything,
so the same logic serves the tray and the terminal.
"""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum

from printmon.config import PrinterConfig, Settings
from printmon.events import Event, detect_events
from printmon.moonraker import MoonrakerClient
from printmon.status import JobState, PrinterStatus


class Overall(Enum):
    """The state the tray icon shows, most urgent first."""

    PROBLEM = "problem"
    PAUSED = "paused"
    PRINTING = "printing"
    FINISHED = "finished"
    IDLE = "idle"
    OFFLINE = "offline"


@dataclass(frozen=True, slots=True)
class CheckResult:
    """The outcome of checking every printer once."""

    statuses: tuple[PrinterStatus, ...]
    events: tuple[Event, ...]


ClientFactory = Callable[[PrinterConfig], MoonrakerClient]


def _client_for(printer: PrinterConfig) -> MoonrakerClient:
    """Return a Moonraker client for a configured printer."""
    return MoonrakerClient(printer.name, printer.url, api_key=printer.api_key)


class Monitor:
    """Watch the configured printers, one check at a time."""

    def __init__(self, settings: Settings, client_factory: ClientFactory = _client_for) -> None:
        """Create a monitor for the printers in ``settings``."""
        self._settings = settings
        self._clients = [client_factory(printer) for printer in settings.printers]
        self._last: dict[str, PrinterStatus] = {}

    def check(self) -> CheckResult:
        """Check every printer and return their statuses and the events since the last check."""
        if len(self._clients) > 1:
            with ThreadPoolExecutor(max_workers=len(self._clients)) as pool:
                statuses = tuple(pool.map(lambda client: client.status(), self._clients))
        else:
            statuses = tuple(client.status() for client in self._clients)
        events: list[Event] = []
        for status in statuses:
            found = detect_events(self._last.get(status.printer), status)
            events += [event for event in found if event.kind in self._settings.notify]
            self._last[status.printer] = status
        return CheckResult(statuses, tuple(events))


def overall(statuses: Sequence[PrinterStatus]) -> tuple[Overall, float | None]:
    """Return the most urgent state of all printers, and the progress of the printing job.

    With several printing, the progress shown is that of the one furthest behind.
    """
    if not statuses:
        return Overall.OFFLINE, None
    states = [_state(status) for status in statuses]
    worst = min(states, key=list(Overall).index)
    progress = None
    if worst in (Overall.PRINTING, Overall.PAUSED):
        values = [
            status.progress
            for status, state in zip(statuses, states, strict=True)
            if state is worst and status.progress is not None
        ]
        progress = min(values) if values else None
    return worst, progress


def _state(status: PrinterStatus) -> Overall:
    """Return one printer's state for the tray icon."""
    if not status.online:
        return Overall.OFFLINE
    if not status.klippy_ready or status.job is JobState.ERROR:
        return Overall.PROBLEM
    return {
        JobState.PRINTING: Overall.PRINTING,
        JobState.PAUSED: Overall.PAUSED,
        JobState.COMPLETE: Overall.FINISHED,
    }.get(status.job, Overall.IDLE)
