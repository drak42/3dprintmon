"""Tests for following a job: first layer done and almost done."""

from dataclasses import replace

from printmon.events import FIRST_LAYER_HOLD_SECONDS, EventKind, JobTracker
from printmon.status import JobState, PrinterStatus

START = PrinterStatus(
    printer="K2", online=True, job=JobState.STANDBY, filename="bracket.gcode"
)
PRINTING = replace(
    START, job=JobState.PRINTING, progress=0.01, print_seconds=60, remaining_seconds=3600,
    z_height=0.2, first_layer_height=0.2,
)


class Clock:
    """A clock the test moves forward."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _kinds(tracker: JobTracker, status: PrinterStatus) -> list[EventKind]:
    return [event.kind for event in tracker.feed(status)]


def test_first_layer_done_is_announced_once_after_the_nozzle_stays_higher() -> None:
    """Z above the first layer for a while counts; a quick Z-hop does not."""
    clock = Clock()
    tracker = JobTracker(clock=clock)
    tracker.feed(START)
    assert _kinds(tracker, PRINTING) == []

    assert _kinds(tracker, replace(PRINTING, z_height=0.6)) == []  # a Z-hop starts the wait
    clock.now += 2
    assert _kinds(tracker, replace(PRINTING, z_height=0.2)) == []  # back down: not past it yet
    assert _kinds(tracker, replace(PRINTING, z_height=0.4)) == []
    clock.now += FIRST_LAYER_HOLD_SECONDS
    assert _kinds(tracker, replace(PRINTING, z_height=0.45)) == [EventKind.FIRST_LAYER]
    clock.now += 60
    assert _kinds(tracker, replace(PRINTING, z_height=0.8)) == []


def test_a_nozzle_parked_high_before_printing_is_not_the_first_layer() -> None:
    """Heating or purging with the nozzle up does not count as past the first layer."""
    clock = Clock()
    tracker = JobTracker(clock=clock)
    tracker.feed(START)
    tracker.feed(replace(PRINTING, z_height=10, progress=0.0))
    clock.now += 120

    assert _kinds(tracker, replace(PRINTING, z_height=10, progress=0.0)) == []


def test_the_printers_layer_count_is_used_when_it_has_one() -> None:
    """Layer 2 reported by the printer means the first layer is done."""
    tracker = JobTracker()
    tracker.feed(START)
    tracker.feed(replace(PRINTING, current_layer=1))

    assert _kinds(tracker, replace(PRINTING, current_layer=2)) == [EventKind.FIRST_LAYER]


def test_almost_done_is_announced_once() -> None:
    """Within the set minutes of the end, one 'almost done' notice is given."""
    tracker = JobTracker(almost_done_minutes=10)
    tracker.feed(START)
    tracker.feed(replace(PRINTING, current_layer=5))

    events = tracker.feed(replace(PRINTING, current_layer=5, remaining_seconds=540))
    assert [event.kind for event in events] == [EventKind.ALMOST_DONE]
    assert events[0].message == "bracket: about 9m left."
    assert _kinds(tracker, replace(PRINTING, current_layer=5, remaining_seconds=300)) == []


def test_almost_done_can_be_turned_off() -> None:
    """0 minutes means no almost-done notice."""
    tracker = JobTracker(almost_done_minutes=0)
    tracker.feed(START)
    tracker.feed(replace(PRINTING, current_layer=5))

    assert _kinds(tracker, replace(PRINTING, current_layer=5, remaining_seconds=30)) == []


def test_a_job_already_under_way_when_first_seen_is_not_announced() -> None:
    """Starting the monitor near the end of a print announces neither milestone."""
    tracker = JobTracker()
    late = replace(PRINTING, progress=0.97, current_layer=200, remaining_seconds=120)

    assert _kinds(tracker, late) == []
    assert _kinds(tracker, late) == []


def test_the_next_job_is_followed_afresh() -> None:
    """A new file gets its own milestones."""
    tracker = JobTracker()
    tracker.feed(START)
    tracker.feed(replace(PRINTING, current_layer=2))
    tracker.feed(replace(PRINTING, job=JobState.COMPLETE))

    second = replace(PRINTING, filename="next.gcode", current_layer=1)
    assert _kinds(tracker, second) == []
    assert _kinds(tracker, replace(second, current_layer=2)) == [EventKind.FIRST_LAYER]
