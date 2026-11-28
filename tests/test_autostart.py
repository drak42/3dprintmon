"""Tests for starting at login, with temporary folders and a stand-in registry."""

import plistlib
from pathlib import Path

from printmon.autostart import APP_ID, VALUE_NAME, Autostart


class FakeRegistry:
    """A stand-in for the current user's Run key."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self.values.get(name)

    def set(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        self.values.pop(name, None)


COMMAND = ["/opt/My Tools/3dprintmon"]


def test_linux_writes_an_xdg_autostart_entry(tmp_path: Path) -> None:
    """A desktop entry in the autostart folder, quoted for paths with spaces."""
    autostart = Autostart(platform="linux", home=tmp_path, environ={}, command=COMMAND)

    autostart.enable()

    entry = tmp_path / ".config" / "autostart" / "3dprintmon.desktop"
    assert autostart.is_enabled()
    assert "Exec='/opt/My Tools/3dprintmon'" in entry.read_text()
    autostart.disable()
    assert not entry.exists() and not autostart.is_enabled()


def test_linux_respects_xdg_config_home(tmp_path: Path) -> None:
    """XDG_CONFIG_HOME moves the autostart folder."""
    autostart = Autostart(
        platform="linux", home=tmp_path, environ={"XDG_CONFIG_HOME": str(tmp_path / "cfg")}, command=COMMAND
    )

    assert autostart.location == str(tmp_path / "cfg" / "autostart" / "3dprintmon.desktop")


def test_macos_writes_a_launch_agent(tmp_path: Path) -> None:
    """A LaunchAgent that runs at login."""
    autostart = Autostart(platform="darwin", home=tmp_path, command=COMMAND)

    autostart.enable()

    plist = plistlib.loads((tmp_path / "Library" / "LaunchAgents" / f"{APP_ID}.plist").read_bytes())
    assert plist["ProgramArguments"] == COMMAND
    assert plist["RunAtLoad"] is True


def test_windows_uses_the_run_key() -> None:
    """A value under the current user's Run key, with the command quoted."""
    registry = FakeRegistry()
    autostart = Autostart(platform="win32", registry=registry, command=["C:\\Program Files\\3dprintmon.exe"])

    autostart.enable()
    assert registry.values[VALUE_NAME] == '"C:\\Program Files\\3dprintmon.exe"'
    assert autostart.is_enabled()
    autostart.disable()
    assert not autostart.is_enabled()
