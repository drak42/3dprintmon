"""Tests for the 3dprintmon command (everything except running the tray)."""

from pathlib import Path

import pytest

from conftest import FakeMoonraker
from printmon.cli import main
from printmon.config import load_settings


def test_add_list_and_remove_printers(
    fake_moonraker: FakeMoonraker,
    closed_url: str,
    isolated_config: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Printers are added (and checked once), listed and removed."""
    assert main(["add", "K2 Plus", fake_moonraker.url, "--web-url", "http://k2:4408"]) == 0
    assert main(["add", "Voron", closed_url]) == 0  # unreachable: saved anyway
    output = capsys.readouterr().out
    assert "Now: K2 Plus: printing bracket" in output
    assert "did not answer just now" in output

    assert [p.name for p in load_settings(isolated_config).printers] == ["K2 Plus", "Voron"]
    assert main(["list"]) == 0
    assert f"Voron: {closed_url}" in capsys.readouterr().out

    assert main(["remove", "voron"]) == 0
    assert [p.name for p in load_settings(isolated_config).printers] == ["K2 Plus"]
    assert main(["remove", "nothing"]) == 1
    assert "no printer called 'nothing'" in capsys.readouterr().err


def test_status_prints_a_line_per_printer(
    fake_moonraker: FakeMoonraker, closed_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """'status' checks once; any printer offline makes it fail."""
    assert main(["--printer", fake_moonraker.url, "status"]) == 0
    assert "printing bracket, 25 %, 1h 0m left" in capsys.readouterr().out

    assert main(["--printer", fake_moonraker.url, "--printer", closed_url, "status"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and "offline" in lines[1]


def test_status_without_printers_says_how_to_add_one(capsys: pytest.CaptureFixture[str]) -> None:
    """With nothing set up, 'status' explains what to do."""
    assert main(["status"]) == 1
    assert "3dprintmon add NAME URL" in capsys.readouterr().err


def test_config_path_is_printed(isolated_config: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """'config-path' prints the settings file's location."""
    assert main(["config-path"]) == 0
    assert capsys.readouterr().out.strip() == str(isolated_config)


def test_a_broken_settings_file_is_reported(
    isolated_config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A mistake in the settings file gives a clear message and exit status 1."""
    isolated_config.parent.mkdir(parents=True)
    isolated_config.write_text("poll_seconds = 0", encoding="utf-8")

    assert main(["list"]) == 1
    assert "poll_seconds must be" in capsys.readouterr().err
