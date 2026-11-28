"""Decide what to tell the user when a printer's status changes.

Comparing one check of a printer with the next gives the events worth a
notification: a job finished, failed, was cancelled or paused, the printer
reported an error, or it stopped answering during a job. The first check
after starting gives no events, so an old finished job is not announced.
This module only compares statuses; it does not show notifications.
"""

from dataclasses import dataclass
from enum import Enum

from printmon.status import JobState, PrinterStatus, format_duration


class EventKind(Enum):
    """The kinds of event that can be notified, by their name in the settings."""

    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    PRINTER_ERROR = "printer_error"
    OFFLINE = "offline"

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
