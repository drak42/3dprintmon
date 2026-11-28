"""Tests for deciding what to notify about between two checks."""

from dataclasses import replace

from printmon.events import EventKind, detect_events
from printmon.status import JobState, PrinterStatus

PRINTING = PrinterStatus(
    printer="K2", online=True, job=JobState.PRINTING, filename="kit/bracket.gcode",
    progress=0.5, print_seconds=3725.0,
)


def _kinds(previous: PrinterStatus | None, current: PrinterStatus) -> list[EventKind]:
    return [event.kind for event in detect_events(previous, current)]


def test_the_first_check_announces_nothing() -> None:
    """An old finished job is not announced when monitoring starts."""
    assert _kinds(None, replace(PRINTING, job=JobState.COMPLETE)) == []


def test_a_finished_print_is_announced_with_its_time() -> None:
    """Printing to complete gives a 'finished' notification naming the file and time."""
    events = detect_events(PRINTING, replace(PRINTING, job=JobState.COMPLETE))

    assert [event.kind for event in events] == [EventKind.FINISHED]
    assert events[0].title == "K2: print finished"
    assert events[0].message == "bracket in 1h 2m."


def test_a_failed_print_gives_its_reason() -> None:
    """A job in error is announced with Klipper's message."""
    events = detect_events(PRINTING, replace(PRINTING, job=JobState.ERROR, message="Heater extruder not heating"))

    assert [event.kind for event in events] == [EventKind.FAILED]
    assert events[0].message == "bracket: Heater extruder not heating"
    assert events[0].kind.is_problem


def test_cancel_and_pause_are_announced() -> None:
    """Cancelling and pausing a running job are announced; resuming is not."""
    paused = replace(PRINTING, job=JobState.PAUSED, message="Filament runout")

    assert _kinds(PRINTING, replace(PRINTING, job=JobState.CANCELLED)) == [EventKind.CANCELLED]
    assert _kinds(PRINTING, paused) == [EventKind.PAUSED]
    assert detect_events(PRINTING, paused)[0].message == "bracket: Filament runout."
    assert _kinds(paused, PRINTING) == []


def test_losing_the_printer_during_a_job_is_announced() -> None:
    """A printer that stops answering mid-print gives an 'offline' warning; an idle one does not."""
    offline = PrinterStatus(printer="K2", online=False, message="timed out")
    idle = replace(PRINTING, job=JobState.STANDBY)

    assert _kinds(PRINTING, offline) == [EventKind.OFFLINE]
    assert _kinds(idle, offline) == []
    assert _kinds(offline, offline) == []


def test_coming_back_online_does_not_replay_old_states() -> None:
    """After being offline, the first answer is not compared with stale state."""
    offline = PrinterStatus(printer="K2", online=False)

    assert _kinds(offline, replace(PRINTING, job=JobState.COMPLETE)) == []


def test_a_klipper_shutdown_is_announced() -> None:
    """Klipper stopping (shutdown or error) gives a 'printer error' warning."""
    events = detect_events(PRINTING, replace(PRINTING, klippy_ready=False, message="MCU shutdown"))

    assert [event.kind for event in events] == [EventKind.PRINTER_ERROR]
    assert events[0].message == "MCU shutdown"
