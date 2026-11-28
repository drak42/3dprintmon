"""Tests for checking several printers and summing them up for the tray."""

from dataclasses import replace

from printmon.config import PrinterConfig, Settings
from printmon.events import EventKind
from printmon.monitor import Monitor, Overall, overall
from printmon.status import JobState, PrinterStatus


class FakeClient:
    """A client that returns prepared statuses, one per check."""

    def __init__(self, statuses: list[PrinterStatus]) -> None:
        self._statuses = statuses

    def status(self) -> PrinterStatus:
        return self._statuses.pop(0) if len(self._statuses) > 1 else self._statuses[0]


def _status(name: str, job: JobState, progress: float | None = None) -> PrinterStatus:
    return PrinterStatus(printer=name, online=True, job=job, filename="a.gcode", progress=progress)


def _monitor(script: dict[str, list[PrinterStatus]], **settings: object) -> Monitor:
    printers = tuple(PrinterConfig(name, f"http://{name}:7125") for name in script)
    clients = {name: FakeClient(list(statuses)) for name, statuses in script.items()}
    return Monitor(
        Settings(printers=printers, **settings),  # type: ignore[arg-type]
        client_factory=lambda printer: clients[printer.name],  # type: ignore[arg-type,return-value]
    )


def test_every_printer_is_checked_and_events_follow_each_one() -> None:
    """Two printers are checked together; each one's own changes give events."""
    monitor = _monitor(
        {
            "K2": [_status("K2", JobState.PRINTING), _status("K2", JobState.COMPLETE)],
            "Voron": [_status("Voron", JobState.PRINTING), _status("Voron", JobState.PRINTING)],
        }
    )

    first = monitor.check()
    second = monitor.check()

    assert [s.printer for s in first.statuses] == ["K2", "Voron"]
    assert first.events == ()
    assert [(e.kind, e.title) for e in second.events] == [(EventKind.FINISHED, "K2: print finished")]


def test_events_not_wanted_in_the_settings_are_left_out() -> None:
    """Only the kinds listed in 'notify' are returned."""
    monitor = _monitor(
        {"K2": [_status("K2", JobState.PRINTING), _status("K2", JobState.PAUSED)]},
        notify=frozenset({EventKind.FINISHED}),
    )
    monitor.check()

    assert monitor.check().events == ()


def test_the_tray_shows_the_most_urgent_printer() -> None:
    """A problem beats paused, which beats printing, finished, idle and offline."""
    printing = _status("A", JobState.PRINTING, 0.6)
    behind = _status("B", JobState.PRINTING, 0.2)
    failed = _status("C", JobState.ERROR)
    offline = PrinterStatus(printer="D", online=False)

    assert overall([printing, behind]) == (Overall.PRINTING, 0.2)
    assert overall([printing, failed, offline]) == (Overall.PROBLEM, None)
    assert overall([offline, _status("E", JobState.COMPLETE)]) == (Overall.FINISHED, None)
    assert overall([replace(printing, klippy_ready=False)]) == (Overall.PROBLEM, None)
    assert overall([]) == (Overall.OFFLINE, None)
