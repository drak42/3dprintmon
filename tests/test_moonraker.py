"""Tests for reading a printer's status from Moonraker, against a local stand-in."""

import pytest

from conftest import FakeMoonraker
from printmon.moonraker import MoonrakerClient, normalise_url
from printmon.status import JobState


def test_status_is_read_with_the_slicers_estimate(fake_moonraker: FakeMoonraker) -> None:
    """The client queries the printer and uses the file's estimated time."""
    status = MoonrakerClient("K2", fake_moonraker.url).status()

    assert status.online and status.job is JobState.PRINTING
    assert status.remaining_seconds == 3600.0
    paths = [path for path, _ in fake_moonraker.requests]
    assert paths[0].startswith("/printer/objects/query?print_stats")
    assert paths[1] == "/server/files/metadata?filename=kit/bracket.gcode"


def test_the_estimate_is_asked_once_per_file(fake_moonraker: FakeMoonraker) -> None:
    """Repeated checks of the same job ask for the file's metadata only once."""
    client = MoonrakerClient("K2", fake_moonraker.url)
    for _ in range(3):
        client.status()

    metadata = [path for path, _ in fake_moonraker.requests if path.startswith("/server/files")]
    assert len(metadata) == 1


def test_an_api_key_is_sent(fake_moonraker: FakeMoonraker) -> None:
    """A configured API key goes in the X-Api-Key header."""
    MoonrakerClient("K2", fake_moonraker.url, api_key="secret").status()

    assert fake_moonraker.requests[0][1].get("X-Api-Key") == "secret"


def test_an_unreachable_printer_is_offline(closed_url: str) -> None:
    """Nothing listening gives an offline status with the reason, not an exception."""
    status = MoonrakerClient("K2", closed_url, timeout=2).status()

    assert not status.online
    assert "Cannot reach" in status.message


def test_an_http_error_is_offline_with_the_code(fake_moonraker: FakeMoonraker) -> None:
    """An error answer (such as a missing API key) is reported with its code."""
    fake_moonraker.fail_with = 401

    status = MoonrakerClient("K2", fake_moonraker.url).status()

    assert not status.online
    assert status.message.startswith("Moonraker answered 401")


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("192.168.1.20", "http://192.168.1.20:7125"),
        ("http://192.168.1.20:7125/", "http://192.168.1.20:7125"),
        ("https://printer.local", "https://printer.local"),
        ("http://k2:4408", "http://k2:4408"),
    ],
)
def test_addresses_are_normalised(given: str, expected: str) -> None:
    """Bare addresses get http:// and Moonraker's port 7125."""
    assert normalise_url(given) == expected


def test_a_non_http_address_is_refused() -> None:
    """Only http and https addresses are accepted."""
    with pytest.raises(ValueError, match="Not a printer address"):
        normalise_url("ftp://printer")
