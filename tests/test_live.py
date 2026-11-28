"""Tests for reading Moonraker's websocket messages (without a network)."""

import json

from printmon.gui.live import merge, status_changes, subscribe_message
from printmon.moonraker import OBJECTS


def test_the_subscription_asks_for_every_object() -> None:
    """The subscribe request lists the same objects a regular check asks for."""
    message = json.loads(subscribe_message())

    assert message["method"] == "printer.objects.subscribe"
    assert list(message["params"]["objects"]) == list(OBJECTS)


def test_updates_are_merged_into_the_full_objects() -> None:
    """The subscription answer gives everything; updates change only what they name."""
    objects: dict[str, object] = {}
    first = status_changes(json.dumps({"id": 1, "result": {"status": {"print_stats": {"state": "printing", "filename": "a.gcode"}}}}))
    update = status_changes(json.dumps({"method": "notify_status_update", "params": [{"print_stats": {"state": "complete"}}, 12.3]}))
    assert first is not None and update is not None

    merge(objects, first)
    merge(objects, update)

    assert objects == {"print_stats": {"state": "complete", "filename": "a.gcode"}}


def test_klipper_restarting_asks_for_a_new_subscription() -> None:
    """notify_klippy_ready means subscribe again; other messages change nothing."""
    assert status_changes(json.dumps({"method": "notify_klippy_ready"})) == {"__reset__": True}
    assert status_changes(json.dumps({"method": "notify_proc_stat_update", "params": [{}]})) is None
    assert status_changes("not json") is None
