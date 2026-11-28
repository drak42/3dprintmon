"""Read and write 3dprintmon's settings: the printers to watch and what to notify about.

The settings are a small TOML file in the standard per-user place:
``~/.config/3dprintmon/config.toml`` on Linux (or ``$XDG_CONFIG_HOME``),
``~/Library/Application Support/3dprintmon/config.toml`` on macOS and
``%APPDATA%\\3dprintmon\\config.toml`` on Windows. ``PRINTMON_CONFIG`` points
to another file. This module does not contact printers.
"""

import os
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from printmon.events import ALL_EVENTS, EventKind
from printmon.moonraker import normalise_url

APP_NAME = "3dprintmon"
DEFAULT_POLL_SECONDS = 5.0
MIN_POLL_SECONDS = 1.0


class ConfigError(ValueError):
    """Raised when the settings file cannot be read or holds a wrong value."""


@dataclass(frozen=True, slots=True)
class PrinterConfig:
    """One printer to watch."""

    name: str
    url: str
    api_key: str | None = None
    web_url: str | None = None
    """The printer's web page (Fluidd, Mainsail), opened from the tray menu."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Everything 3dprintmon is set to do."""

    printers: tuple[PrinterConfig, ...] = ()
    poll_seconds: float = DEFAULT_POLL_SECONDS
    notify: frozenset[EventKind] = field(default_factory=lambda: ALL_EVENTS)

    def with_printer(self, printer: PrinterConfig) -> "Settings":
        """Return these settings with ``printer`` added, or replacing one of the same name."""
        others = tuple(p for p in self.printers if p.name.casefold() != printer.name.casefold())
        return replace(self, printers=(*others, printer))

    def without_printer(self, name: str) -> "Settings":
        """Return these settings without the printer called ``name``.

        Raises ``ConfigError`` if there is no such printer.
        """
        kept = tuple(p for p in self.printers if p.name.casefold() != name.casefold())
        if len(kept) == len(self.printers):
            raise ConfigError(f"There is no printer called {name!r}.")
        return replace(self, printers=kept)


def config_path(environ: Mapping[str, str] | None = None, platform: str | None = None) -> Path:
    """Return where the settings file is, for this user and system."""
    env = os.environ if environ is None else environ
    if env.get("PRINTMON_CONFIG"):
        return Path(env["PRINTMON_CONFIG"]).expanduser()
    system = platform or sys.platform
    if system == "win32":
        base = Path(env.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif system == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_NAME / "config.toml"


def load_settings(path: Path) -> Settings:
    """Return the settings in ``path``; a missing file gives the defaults."""
    if not path.is_file():
        return Settings()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"Cannot read {path}: {error}") from error
    return settings_from(data, path)


def settings_from(data: Mapping[str, Any], path: Path) -> Settings:
    """Return the settings in a parsed settings file; ``path`` is named in errors."""
    printers = []
    entries = data.get("printers", [])
    if not isinstance(entries, list):
        raise ConfigError(f"{path}: 'printers' must be a list of [[printers]] tables.")
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict) or not entry.get("name") or not entry.get("url"):
            raise ConfigError(f"{path}: printer {number} needs a name and a url.")
        try:
            url = normalise_url(str(entry["url"]))
        except ValueError as error:
            raise ConfigError(f"{path}: printer {entry['name']!r}: {error}") from error
        printers.append(
            PrinterConfig(
                name=str(entry["name"]),
                url=url,
                api_key=str(entry["api_key"]) if entry.get("api_key") else None,
                web_url=str(entry["web_url"]) if entry.get("web_url") else None,
            )
        )

    poll = data.get("poll_seconds", DEFAULT_POLL_SECONDS)
    if isinstance(poll, bool) or not isinstance(poll, int | float) or poll < MIN_POLL_SECONDS:
        raise ConfigError(f"{path}: poll_seconds must be a number of at least {MIN_POLL_SECONDS:g}.")

    notify = data.get("notify", [kind.value for kind in EventKind])
    if not isinstance(notify, list):
        raise ConfigError(f"{path}: 'notify' must be a list.")
    kinds = set()
    for name in notify:
        try:
            kinds.add(EventKind(str(name)))
        except ValueError as error:
            choices = ", ".join(kind.value for kind in EventKind)
            raise ConfigError(f"{path}: unknown notify event {name!r}; use {choices}.") from error
    return Settings(printers=tuple(printers), poll_seconds=float(poll), notify=frozenset(kinds))


def save_settings(settings: Settings, path: Path) -> None:
    """Write ``settings`` to ``path``, creating its folder, replacing the file in one step."""
    lines = [
        "# 3dprintmon settings. Edit here or with `3dprintmon add` / `3dprintmon remove`.",
        f"poll_seconds = {settings.poll_seconds:g}",
        "notify = ["
        + ", ".join(_quote(kind.value) for kind in EventKind if kind in settings.notify)
        + "]",
    ]
    for printer in settings.printers:
        lines += ["", "[[printers]]", f"name = {_quote(printer.name)}", f"url = {_quote(printer.url)}"]
        if printer.api_key:
            lines.append(f"api_key = {_quote(printer.api_key)}")
        if printer.web_url:
            lines.append(f"web_url = {_quote(printer.web_url)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)


def _quote(text: str) -> str:
    """Return ``text`` as a TOML basic string."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    escaped = "".join(ch if ch >= " " else f"\\u{ord(ch):04x}" for ch in escaped)
    return f'"{escaped}"'
