"""Decide what to tell the user when a printer's status changes.

Comparing one check of a printer with the next gives the events worth a
notification: a job finished, failed, was cancelled or paused, the printer
reported an error, or it stopped answering during a job. A
:class:`JobTracker` also follows each job to say when its first layer is done
and when it is almost finished. The first check after starting gives no
events, so an old finished job is not announced. This module only compares
statuses; it does not show notifications.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from time import monotonic

from printmon.status import JobState, PrinterStatus, format_duration


class EventKind(Enum):
    """The kinds of event that can be notified, by their name in the settings."""

    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    PRINTER_ERROR = "printer_error"
    OFFLINE = "offline"
    FIRST_LAYER = "first_layer"
    ALMOST_DONE = "almost_done"

    @property
    def is_problem(self) -> bool:
        """Return whether the event is a problem (shown as a warning)."""
        return self in (EventKind.FAILED, EventKind.PRINTER_ERROR, EventKind.OFFLINE)


ALL_EVENTS = frozenset(EventKind)


@dataclass(frozen=True, slots=True)
class Event:
    """Something worth telling the user, with the text of its notification."""

    kind: EventKind
    title: str
    message: str


def detect_events(previous: PrinterStatus | None, current: PrinterStatus) -> list[Event]:
    """Return the events between two checks of the same printer."""
    if previous is None:
        return []
    events: list[Event] = []
    name = current.printer
    job_name = current.short_filename or previous.short_filename or "the print"

    if previous.online and not current.online:
        if previous.is_active:
            events.append(
                Event(
                    EventKind.OFFLINE,
                    f"{name}: connection lost",
                    f"The printer stopped answering while printing {job_name}. "
                    "Check it is switched on and on the network.",
                )
            )
        return events
    if not current.online:
        return events

    if previous.klippy_ready and not current.klippy_ready:
        events.append(
            Event(
                EventKind.PRINTER_ERROR,
                f"{name}: printer error",
                current.message or "Klipper stopped. Check the printer's screen.",
            )
        )

    if current.job is previous.job or not previous.online:
        return events
    was_active = previous.job in (JobState.PRINTING, JobState.PAUSED)
    if current.job is JobState.COMPLETE and was_active:
        took = (
            f" in {format_duration(current.print_seconds)}"
            if current.print_seconds is not None
            else ""
        )
        events.append(Event(EventKind.FINISHED, f"{name}: print finished", f"{job_name}{took}."))
    elif current.job is JobState.ERROR:
        reason = current.message or "no reason given"
        events.append(
            Event(EventKind.FAILED, f"{name}: print failed", f"{job_name}: {reason}")
        )
    elif current.job is JobState.CANCELLED and was_active:
        events.append(Event(EventKind.CANCELLED, f"{name}: print cancelled", f"{job_name}."))
    elif current.job is JobState.PAUSED and previous.job is JobState.PRINTING:
        reason = f": {current.message}" if current.message else ""
        events.append(Event(EventKind.PAUSED, f"{name}: print paused", f"{job_name}{reason}."))
    return events


FIRST_LAYER_MARGIN_MM = 0.05
"""How far above the first layer's height the nozzle must be to count as past it."""

FIRST_LAYER_HOLD_SECONDS = 20.0
"""How long the nozzle must stay above the first layer (so a quick Z-hop does not count)."""


class JobTracker:
    """Follow one printer's checks: changes between them, and milestones of each job.

    Besides :func:`detect_events`, it says once per job when the first layer
    is done and when the job is almost finished (``almost_done_minutes`` left;
    0 turns that off). A job already past a milestone when first seen is not
    announced.
    """

    def __init__(self, almost_done_minutes: float = 10, clock: "Clock" = monotonic) -> None:
        """Create a tracker; ``clock`` returns seconds and is replaced in tests."""
        self._almost_done_seconds = almost_done_minutes * 60
        self._clock = clock
        self._previous: PrinterStatus | None = None
        self._job: str | None = None
        self._first_layer_done = False
        self._almost_done_sent = False
        self._above_since: float | None = None
        self._at_first_layer = False
        """Whether the nozzle has been at first-layer height in this job."""

    def feed(self, status: PrinterStatus) -> list[Event]:
        """Return the events since the last status fed, and remember this one."""
        events = detect_events(self._previous, status)
        if status.is_active:
            new_job = self._job != status.filename or not (
                self._previous is not None and self._previous.is_active
            )
            if new_job:
                self._start_job(status, quietly=self._previous is None or not status.online)
            events += self._milestones(status)
        self._previous = status
        return events

    def _start_job(self, status: PrinterStatus, *, quietly: bool) -> None:
        """Begin following a job; one already under way when first seen is not announced."""
        self._job = status.filename
        self._above_since = None
        self._at_first_layer = False
        started = (status.progress or 0) > 0.02
        self._first_layer_done = quietly and started
        self._almost_done_sent = quietly and self._within_almost_done(status)

    def _milestones(self, status: PrinterStatus) -> list[Event]:
        """Return the first-layer and almost-done events due for an active job."""
        events = []
        name, job = status.printer, status.short_filename or "the print"
        if not self._first_layer_done and self._past_first_layer(status):
            self._first_layer_done = True
            events.append(
                Event(
                    EventKind.FIRST_LAYER,
                    f"{name}: first layer done",
                    f"{job}: a good time to check the first layer stuck.",
                )
            )
        if not self._almost_done_sent and self._within_almost_done(status):
            self._almost_done_sent = True
            left = format_duration(status.remaining_seconds or 0)
            events.append(
                Event(EventKind.ALMOST_DONE, f"{name}: almost done", f"{job}: about {left} left.")
            )
        return events

    def _past_first_layer(self, status: PrinterStatus) -> bool:
        """Return whether the job has moved past its first layer."""
        if status.current_layer is not None:
            return status.current_layer >= 2
        if status.z_height is None or status.job is not JobState.PRINTING:
            return False
        first = status.first_layer_height or 0.2
        if status.z_height < first + FIRST_LAYER_MARGIN_MM:
            self._above_since = None
            self._at_first_layer = self._at_first_layer or (status.progress or 0) > 0
            return False
        if not self._at_first_layer:  # still parked or purging before the first layer
            return False
        now = self._clock()
        if self._above_since is None:
            self._above_since = now
        return now - self._above_since >= FIRST_LAYER_HOLD_SECONDS

    def _within_almost_done(self, status: PrinterStatus) -> bool:
        """Return whether the job's time left is within the almost-done window."""
        left = status.remaining_seconds
        return (
            self._almost_done_seconds > 0
            and status.job is JobState.PRINTING
            and left is not None
            and 0 < left <= self._almost_done_seconds
        )


Clock = Callable[[], float]
