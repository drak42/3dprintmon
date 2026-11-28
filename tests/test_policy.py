"""Tests for quiet hours, snooze and sound."""

from datetime import datetime, time, timedelta

import pytest

from printmon.events import Event, EventKind
from printmon.policy import Delivery, QuietHours, SoundMode, deliver

FINISHED = Event(EventKind.FINISHED, "K2: print finished", "bracket.")
FAILED = Event(EventKind.FAILED, "K2: print failed", "bracket: runout")
NIGHT = QuietHours(time(22, 0), time(7, 0))


def _deliver(event: Event, at: datetime, **kwargs: object) -> Delivery:
    options: dict[str, object] = {
        "quiet_hours": None, "snoozed_until": None, "sound": SoundMode.PROBLEMS, "alert_problems": True,
    }
    options.update(kwargs)
    return deliver(event, at, **options)  # type: ignore[arg-type]


def test_quiet_hours_cross_midnight() -> None:
    """22:00-07:00 covers late evening and early morning, not the day."""
    assert NIGHT.contains(datetime(2026, 11, 28, 23, 30))
    assert NIGHT.contains(datetime(2026, 11, 29, 6, 59))
    assert not NIGHT.contains(datetime(2026, 11, 29, 7, 0))
    assert QuietHours.parse(" 9:30 - 12:00 ") == QuietHours(time(9, 30), time(12, 0))
    assert str(NIGHT) == "22:00-07:00"


@pytest.mark.parametrize("text", ["22-07", "25:00-07:00", "evening"])
def test_wrong_quiet_hours_are_refused(text: str) -> None:
    """Badly written quiet hours raise ValueError with a hint."""
    with pytest.raises(ValueError, match="Quiet hours"):
        QuietHours.parse(text)


def test_daytime_events_are_shown_problems_with_sound_and_alert() -> None:
    """Outside quiet hours: finished is shown quietly, a failure with sound and the alert."""
    noon = datetime(2026, 11, 28, 12, 0)

    assert _deliver(FINISHED, noon, quiet_hours=NIGHT) == Delivery(True, False, False)
    assert _deliver(FAILED, noon, quiet_hours=NIGHT) == Delivery(True, True, True)


def test_quiet_hours_hold_back_events_but_not_problems() -> None:
    """At night a finished print waits; a failure still shows, silently."""
    night = datetime(2026, 11, 28, 23, 0)

    assert _deliver(FINISHED, night, quiet_hours=NIGHT) == Delivery(False, False, False)
    assert _deliver(FAILED, night, quiet_hours=NIGHT) == Delivery(True, False, True)


def test_snooze_works_like_quiet_hours_until_it_ends() -> None:
    """While snoozed, only problems show; after it ends, everything does."""
    now = datetime(2026, 11, 28, 12, 0)
    until = now + timedelta(hours=1)

    assert not _deliver(FINISHED, now, snoozed_until=until).show
    assert _deliver(FAILED, now, snoozed_until=until).show
    assert _deliver(FINISHED, until, snoozed_until=until).show


def test_sound_settings() -> None:
    """'all' sounds for everything, 'off' for nothing; the alert can be turned off."""
    noon = datetime(2026, 11, 28, 12, 0)

    assert _deliver(FINISHED, noon, sound=SoundMode.ALL).sound
    assert not _deliver(FAILED, noon, sound=SoundMode.OFF).sound
    assert not _deliver(FAILED, noon, alert_problems=False).alert
