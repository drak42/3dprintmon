"""Tests for the settings file."""

from pathlib import Path

import pytest

from printmon.config import (
    ConfigError,
    PrinterConfig,
    Settings,
    config_path,
    load_settings,
    save_settings,
)
from printmon.events import EventKind


def test_the_settings_file_is_in_each_systems_usual_place(tmp_path: Path) -> None:
    """Linux, macOS and Windows each get their standard per-user folder."""
    linux = config_path({"XDG_CONFIG_HOME": str(tmp_path)}, "linux")
    windows = config_path({"APPDATA": str(tmp_path)}, "win32")
    mac = config_path({}, "darwin")

    assert linux == tmp_path / "3dprintmon" / "config.toml"
    assert windows == tmp_path / "3dprintmon" / "config.toml"
    assert mac.parts[-4:] == ("Library", "Application Support", "3dprintmon", "config.toml")


def test_printmon_config_overrides_the_location(isolated_config: Path) -> None:
    """PRINTMON_CONFIG names the file (the tests use it to stay out of the home folder)."""
    assert config_path() == isolated_config


def test_a_missing_file_gives_the_defaults(tmp_path: Path) -> None:
    """With no settings file, nothing is watched and every event is notified."""
    settings = load_settings(tmp_path / "none.toml")

    assert settings.printers == ()
    assert settings.poll_seconds == 5.0
    assert settings.notify == frozenset(EventKind)


def test_settings_survive_saving_and_loading(tmp_path: Path) -> None:
    """Several printers, names with quotes and the notify list are kept."""
    settings = Settings(
        printers=(
            PrinterConfig('K2 "Plus"', "http://192.168.1.20:7125", web_url="http://192.168.1.20:4408"),
            PrinterConfig("Voron", "http://voron.local:7125", api_key="abc"),
        ),
        poll_seconds=3,
        notify=frozenset({EventKind.FINISHED, EventKind.FAILED}),
    )
    path = tmp_path / "sub" / "config.toml"

    save_settings(settings, path)

    assert load_settings(path) == settings


def test_printers_are_added_replaced_and_removed() -> None:
    """A printer with the same name (any case) is replaced; removing a missing one fails."""
    settings = Settings().with_printer(PrinterConfig("K2", "http://a:7125"))
    settings = settings.with_printer(PrinterConfig("k2", "http://b:7125"))

    assert [p.url for p in settings.printers] == ["http://b:7125"]
    assert settings.without_printer("K2").printers == ()
    with pytest.raises(ConfigError, match="no printer called 'Voron'"):
        settings.without_printer("Voron")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("poll_seconds = 0.1", "at least 1"),
        ('notify = ["exploded"]', "unknown notify event 'exploded'"),
        ('[[printers]]\nname = "K2"', "needs a name and a url"),
        ('[[printers]]\nname = "K2"\nurl = "ftp://x"', "Not a printer address"),
        ("poll_seconds = ", "Cannot read"),
    ],
)
def test_wrong_settings_are_reported_clearly(tmp_path: Path, text: str, message: str) -> None:
    """Mistakes in the file name the file and what is wrong."""
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ConfigError, match=message):
        load_settings(path)


def test_the_new_settings_survive_saving_and_loading(tmp_path: Path) -> None:
    """Quiet hours, sound, alert, live updates, camera and almost-done are kept."""
    from datetime import time

    from printmon.policy import QuietHours, SoundMode

    settings = Settings(
        printers=(PrinterConfig("K2", "http://k2:7125", camera_url="http://k2:8080/snapshot"),),
        almost_done_minutes=15,
        quiet_hours=QuietHours(time(22, 30), time(6, 45)),
        sound=SoundMode.ALL,
        alert_problems=False,
        live_updates=False,
        camera=False,
    )
    path = tmp_path / "config.toml"

    save_settings(settings, path)

    assert load_settings(path) == settings


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("almost_done_minutes = -1", "almost_done_minutes"),
        ('quiet_hours = "late"', "Quiet hours must look like"),
        ('sound = "loud"', "sound must be one of"),
        ('live_updates = "yes"', "live_updates must be true or false"),
    ],
)
def test_wrong_new_settings_are_reported(tmp_path: Path, text: str, message: str) -> None:
    """Mistakes in the new settings name the setting."""
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ConfigError, match=message):
        load_settings(path)


def test_an_api_key_can_come_from_an_environment_variable(tmp_path: Path) -> None:
    """api_key_env is saved by name and read from the environment when used."""
    printer = PrinterConfig("lab", "http://lab:7125", api_key_env="LAB_KEY")
    path = tmp_path / "config.toml"
    save_settings(Settings(printers=(printer,), batchslicer_printers=True), path)

    loaded = load_settings(path)
    assert loaded.printers == (printer,) and loaded.batchslicer_printers
    assert "LAB_KEY" in path.read_text() and loaded.printers[0].api_key is None
    assert printer.resolved_api_key({"LAB_KEY": "secret"}) == "secret"
    assert printer.resolved_api_key({}) is None
    assert PrinterConfig("x", "http://x", api_key="k", api_key_env="LAB_KEY").resolved_api_key({}) == "k"
