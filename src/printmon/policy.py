"""Decide how loudly to tell the user about an event: quiet hours, snooze and sound.

Problems (a failed print, a printer error, a lost connection) are never
hidden: during quiet hours or a snooze they still pop up and raise the alert
window, just without sound. Other events (finished, paused, almost done...)
are held back while quiet or snoozed. This module only decides; showing and
playing is the tray's job.
"""

import re
from dataclasses import dataclass
from datetime import datetime, time
from enum import Enum

from printmon.events import Event


class SoundMode(Enum):
    """When to play a sound with a notification."""

    OFF = "off"
    PROBLEMS = "problems"
    ALL = "all"


@dataclass(frozen=True, slots=True)
class QuietHours:
    """A daily stretch of time without non-urgent notifications, such as 22:00–07:00."""

    start: time
    end: time

    @classmethod
    def parse(cls, text: str) -> "QuietHours":
        """Return quiet hours written as ``HH:MM-HH:MM``; raises ``ValueError`` otherwise."""
        match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*", text)
        if not match:
            raise ValueError(f"Quiet hours must look like 22:00-07:00, not {text!r}.")
        hours = [int(group) for group in match.groups()]
        try:
            return cls(time(hours[0], hours[1]), time(hours[2], hours[3]))
        except ValueError as error:
            raise ValueError(f"Quiet hours {text!r}: {error}.") from error

    def contains(self, moment: datetime) -> bool:
        """Return whether ``moment`` falls in the quiet hours (which may cross midnight)."""
        now = moment.time()
        if self.start <= self.end:
            return self.start <= now < self.end
        return now >= self.start or now < self.end

    def __str__(self) -> str:
        """Return the quiet hours as ``HH:MM-HH:MM``."""
        return f"{self.start:%H:%M}-{self.end:%H:%M}"


@dataclass(frozen=True, slots=True)
class Delivery:
    """How an event is delivered."""

    show: bool
    sound: bool
    alert: bool
    """Whether the alert window, which stays until dismissed, is raised."""


def deliver(
    event: Event,
    now: datetime,
    *,
    quiet_hours: QuietHours | None,
    snoozed_until: datetime | None,
    sound: SoundMode,
    alert_problems: bool,
) -> Delivery:
    """Return how to deliver ``event`` at ``now``."""
    muted = (snoozed_until is not None and now < snoozed_until) or (
        quiet_hours is not None and quiet_hours.contains(now)
    )
    problem = event.kind.is_problem
    if muted and not problem:
        return Delivery(show=False, sound=False, alert=False)
    wants_sound = sound is SoundMode.ALL or (sound is SoundMode.PROBLEMS and problem)
    return Delivery(show=True, sound=wants_sound and not muted, alert=problem and alert_problems)
