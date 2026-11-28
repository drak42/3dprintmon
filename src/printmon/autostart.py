"""Start 3dprintmon when the user logs in, on Linux, macOS and Windows.

- **Linux:** a desktop entry in ``~/.config/autostart`` (the XDG autostart
  folder every desktop reads).
- **macOS:** a LaunchAgent in ``~/Library/LaunchAgents`` that runs at login.
- **Windows:** a value under ``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``.

Only the current user's settings are touched, never system-wide ones. The
command started is the installed ``3dprintmon`` program, the packaged app, or
``python -m printmon`` (with ``pythonw`` on Windows so no console window opens).
"""

import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol

APP_ID = "io.github.drak42.3dprintmon"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "3dprintmon"


class AutostartError(OSError):
    """Raised when starting at login cannot be turned on or off."""


class Registry(Protocol):
    """The part of the Windows registry used: one value under the current user's Run key."""

    def get(self, name: str) -> str | None:
        """Return the value called ``name``, or None."""

    def set(self, name: str, value: str) -> None:
        """Set the value called ``name``."""

    def delete(self, name: str) -> None:
        """Delete the value called ``name`` if it exists."""


def launch_command() -> list[str]:
    """Return the command that starts 3dprintmon's tray."""
    if getattr(sys, "frozen", False):  # a packaged app
        return [sys.executable]
    program = shutil.which("3dprintmon")
    if program:
        return [program]
    python = Path(sys.executable)
    if sys.platform == "win32":
        windowless = python.with_name("pythonw.exe")
        if windowless.exists():
            python = windowless
    return [str(python), "-m", "printmon"]


class Autostart:
    """Turn starting at login on and off for the current user."""

    def __init__(
        self,
        *,
        platform: str | None = None,
        home: Path | None = None,
        environ: Mapping[str, str] | None = None,
        registry: Registry | None = None,
        command: Sequence[str] | None = None,
    ) -> None:
        """Create the autostart helper; the arguments are replaced in tests."""
        self._platform = platform or sys.platform
        self._home = home or Path.home()
        self._environ = os.environ if environ is None else environ
        self._registry = registry
        self._command = list(command) if command is not None else launch_command()

    @property
    def location(self) -> str:
        """Return where the autostart setting lives, for messages."""
        if self._platform == "win32":
            return rf"HKCU\{RUN_KEY}\{VALUE_NAME}"
        return str(self._file())

    def is_enabled(self) -> bool:
        """Return whether 3dprintmon starts at login."""
        if self._platform == "win32":
            return self._windows_registry().get(VALUE_NAME) is not None
        return self._file().is_file()

    def enable(self) -> None:
        """Start 3dprintmon at login from now on."""
        try:
            if self._platform == "win32":
                self._windows_registry().set(VALUE_NAME, subprocess.list2cmdline(self._command))
                return
            path = self._file()
            path.parent.mkdir(parents=True, exist_ok=True)
            if self._platform == "darwin":
                path.write_bytes(
                    plistlib.dumps(
                        {
                            "Label": APP_ID,
                            "ProgramArguments": self._command,
                            "RunAtLoad": True,
                            "ProcessType": "Interactive",
                        }
                    )
                )
            else:
                path.write_text(self._desktop_entry(), encoding="utf-8")
        except OSError as error:
            raise AutostartError(f"Could not turn on starting at login: {error}") from error

    def disable(self) -> None:
        """Stop starting 3dprintmon at login."""
        try:
            if self._platform == "win32":
                self._windows_registry().delete(VALUE_NAME)
            else:
                self._file().unlink(missing_ok=True)
        except OSError as error:
            raise AutostartError(f"Could not turn off starting at login: {error}") from error

    def _file(self) -> Path:
        """Return the autostart file on Linux or macOS."""
        if self._platform == "darwin":
            return self._home / "Library" / "LaunchAgents" / f"{APP_ID}.plist"
        config = self._environ.get("XDG_CONFIG_HOME") or str(self._home / ".config")
        return Path(config) / "autostart" / "3dprintmon.desktop"

    def _desktop_entry(self) -> str:
        """Return the Linux desktop entry."""
        return "\n".join(
            [
                "[Desktop Entry]",
                "Type=Application",
                "Name=3dprintmon",
                "Comment=Watch your 3D printers from the system tray",
                f"Exec={shlex.join(self._command)}",
                "Icon=printer",
                "Terminal=false",
                "X-GNOME-Autostart-enabled=true",
                "",
            ]
        )

    def _windows_registry(self) -> Registry:
        """Return the registry access (the real one unless replaced)."""
        if self._registry is None:
            self._registry = WindowsRunKey()
        return self._registry


class WindowsRunKey:
    """The current user's ``Run`` key in the Windows registry."""

    def get(self, name: str) -> str | None:
        """Return the value called ``name``, or None."""
        if sys.platform != "win32":
            raise AutostartError("The Windows registry is only on Windows.")
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                value, _ = winreg.QueryValueEx(key, name)
        except FileNotFoundError:
            return None
        return str(value)

    def set(self, name: str, value: str) -> None:
        """Set the value called ``name``."""
        if sys.platform != "win32":
            raise AutostartError("The Windows registry is only on Windows.")
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    def delete(self, name: str) -> None:
        """Delete the value called ``name`` if it exists."""
        if sys.platform != "win32":
            raise AutostartError("The Windows registry is only on Windows.")
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass
