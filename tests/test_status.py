"""Tests for reading Moonraker's status and turning it into words."""

from conftest import k2_status
from printmon.fileinfo import FileInfo
from printmon.status import JobState, PrinterStatus, Temperature, format_duration, parse_status


def test_a_printing_job_is_read_with_progress_times_and_temperatures() -> None:
    """A K2-shaped answer gives the job, file, progress, remaining time and temperatures."""
    status = parse_status("K2", k2_status(), FileInfo(estimated_seconds=4800.0))

    assert status.online and status.klippy_ready
    assert status.job is JobState.PRINTING
    assert status.filename == "kit/bracket.gcode"
    assert status.short_filename == "bracket"
    assert status.progress == 0.25
    assert status.print_seconds == 1200.0
    assert status.remaining_seconds == 3600.0  # the slicer's estimate minus time printed
    assert status.extruder == Temperature(220.1, 220.0)
    assert status.bed == Temperature(60.2, 60.0)


def test_remaining_time_falls_back_to_progress() -> None:
    """Without the slicer's estimate, time left is worked out from progress."""
    status = parse_status("K2", k2_status())

    assert status.remaining_seconds == 3600.0  # 1200 s for 25 % -> 4800 s in all


def test_finished_and_idle_jobs_have_no_remaining_time() -> None:
    """Only a running or paused job has time left."""
    assert parse_status("K2", k2_status(state="complete")).remaining_seconds is None
    assert parse_status("K2", k2_status(state="standby")).remaining_seconds is None


def test_a_klipper_error_takes_its_message_from_webhooks() -> None:
    """When Klipper shuts down, its own message is kept."""
    objects = k2_status()
    objects["webhooks"] = {"state": "shutdown", "state_message": "MCU 'mcu' shutdown: Timer too close"}

    status = parse_status("K2", objects)

    assert not status.klippy_ready
    assert status.message == "MCU 'mcu' shutdown: Timer too close"
    assert status.summary() == "K2: printer error (MCU 'mcu' shutdown: Timer too close)"


def test_unknown_states_and_missing_objects_do_not_break_reading() -> None:
    """Odd answers give an unknown job rather than an error."""
    status = parse_status("K2", {"print_stats": {"state": "warming_up"}, "extruder": "x"})

    assert status.job is JobState.UNKNOWN
    assert status.progress is None and status.extruder is None


def test_summaries_read_naturally() -> None:
    """The one-line summary gives what matters for each state."""
    printing = parse_status("K2", k2_status(), FileInfo(estimated_seconds=4800.0))
    failed = parse_status("K2", k2_status(state="error", message="Filament runout"))
    idle = parse_status("K2", k2_status(state="standby"))
    offline = PrinterStatus(printer="K2", online=False, message="Connection refused")

    assert printing.summary() == "K2: printing bracket, 25 %, 1h 0m left"
    assert failed.summary() == "K2: failed bracket, Filament runout"
    assert idle.summary() == "K2: idle"
    assert offline.summary() == "K2: offline (Connection refused)"


def test_durations_are_short() -> None:
    """Durations show hours and minutes, or seconds when short."""
    assert format_duration(7500) == "2h 5m"
    assert format_duration(2700) == "45m"
    assert format_duration(30) == "30s"
    assert format_duration(-5) == "0s"
