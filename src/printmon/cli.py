"""The ``3dprintmon`` command: run the tray, show status once, or manage the printer list.

``3dprintmon`` starts the tray icon. ``3dprintmon status`` checks every printer
once and prints a line each, without starting the tray. ``add``, ``remove`` and
``list`` manage the printers in the settings file, ``config-path`` says
where it is, and ``autostart`` turns starting at login on or off. Qt is only imported when the tray starts, so the other commands
work without a display.
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from printmon.config import (
    ConfigError,
    PrinterConfig,
    Settings,
    config_path,
    load_settings,
    save_settings,
)
from printmon.moonraker import MoonrakerClient, normalise_url
from printmon.version import __version__

EXIT_SUCCESS = 0
EXIT_FAILURE = 1


def build_parser() -> argparse.ArgumentParser:
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="3dprintmon",
        description="Watch your 3D printers' current jobs from the system tray, "
        "with a notification when a print finishes or fails.",
    )
    parser.add_argument("--version", action="version", version=f"3dprintmon {__version__}")
    parser.add_argument(
        "--printer",
        action="append",
        metavar="URL",
        help="watch this printer instead of those in the settings (repeat for several)",
    )
    parser.add_argument("--debug", action="store_true", help="log every check to the terminal")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("run", help="start the tray icon (the default)")
    commands.add_parser("status", help="check every printer once and print its status")
    add = commands.add_parser("add", help="add a printer, or change one with the same name")
    add.add_argument("name", help="a name for the printer, such as 'K2 Plus'")
    add.add_argument("url", help="its Moonraker address, such as http://192.168.1.20:7125")
    add.add_argument("--web-url", help="its web page (Fluidd, Mainsail), opened from the menu")
    add.add_argument("--api-key", help="Moonraker API key, if the printer needs one")
    remove = commands.add_parser("remove", help="stop watching a printer")
    remove.add_argument("name")
    commands.add_parser("list", help="list the printers being watched")
    commands.add_parser("config-path", help="print where the settings file is")
    autostart = commands.add_parser("autostart", help="start 3dprintmon when you log in")
    autostart.add_argument("state", choices=("on", "off", "status"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return an exit status."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    path = config_path()
    try:
        if args.command == "config-path":
            print(path)
            return EXIT_SUCCESS
        if args.command == "autostart":
            return _autostart(args.state)
        settings = load_settings(path)
        if args.printer:
            settings = _settings_for_urls(settings, args.printer)
        if args.command == "add":
            return _add(settings, path, args.name, args.url, args.web_url, args.api_key)
        if args.command == "remove":
            save_settings(settings.without_printer(args.name), path)
            print(f"Stopped watching {args.name}.")
            return EXIT_SUCCESS
        if args.command == "list":
            return _list(settings, path)
        if args.command == "status":
            return _status(settings)
    except (ConfigError, ValueError, OSError) as error:  # AutostartError is an OSError
        print(f"3dprintmon: {error}", file=sys.stderr)
        return EXIT_FAILURE

    from printmon.gui.tray import run_tray  # Qt only when the tray runs

    if not settings.printers:
        print(
            "No printers to watch yet. Add one with:\n"
            "  3dprintmon add 'K2 Plus' http://192.168.1.20:7125",
            file=sys.stderr,
        )
    return run_tray(settings)


def _settings_for_urls(settings: Settings, urls: Sequence[str]) -> Settings:
    """Return ``settings`` watching only the printers at ``urls``."""
    printers = []
    for url in urls:
        address = normalise_url(url)
        printers.append(PrinterConfig(name=address.split("://", 1)[1], url=address))
    return Settings(printers=tuple(printers), poll_seconds=settings.poll_seconds, notify=settings.notify)


def _add(
    settings: Settings,
    path: Path,
    name: str,
    url: str,
    web_url: str | None,
    api_key: str | None,
) -> int:
    """Add or change a printer, check it once, and save."""
    printer = PrinterConfig(name=name, url=normalise_url(url), api_key=api_key, web_url=web_url)
    status = MoonrakerClient(name, printer.url, api_key=api_key).status()
    save_settings(settings.with_printer(printer), path)
    print(f"Watching {name} at {printer.url}.")
    if status.online:
        print(f"  Now: {status.summary()}")
    else:
        print(f"  It did not answer just now ({status.message}); it is saved anyway.")
    print("Restart 3dprintmon (or start it) to include it.")
    return EXIT_SUCCESS


def _list(settings: Settings, path: Path) -> int:
    """Print the printers being watched."""
    if not settings.printers:
        print(f"No printers yet ({path}). Add one with: 3dprintmon add NAME URL")
        return EXIT_SUCCESS
    for printer in settings.printers:
        print(f"{printer.name}: {printer.url}")
    events = ", ".join(sorted(kind.value for kind in settings.notify)) or "none"
    print(f"Checked every {settings.poll_seconds:g} s; notifying about: {events}")
    return EXIT_SUCCESS


def _autostart(state: str) -> int:
    """Turn starting at login on or off, or say whether it is on."""
    from printmon.autostart import Autostart

    autostart = Autostart()
    if state == "on":
        autostart.enable()
        print(f"3dprintmon will start when you log in ({autostart.location}).")
    elif state == "off":
        autostart.disable()
        print("3dprintmon will no longer start when you log in.")
    else:
        enabled = autostart.is_enabled()
        print(f"Starting at login is {'on' if enabled else 'off'} ({autostart.location}).")
    return EXIT_SUCCESS


def _status(settings: Settings) -> int:
    """Check every printer once and print a line each; fails if any is offline."""
    from printmon.monitor import Monitor

    if not settings.printers:
        print("No printers to check. Add one with: 3dprintmon add NAME URL", file=sys.stderr)
        return EXIT_FAILURE
    result = Monitor(settings).check()
    for status in result.statuses:
        print(status.summary())
    return EXIT_SUCCESS if all(status.online for status in result.statuses) else EXIT_FAILURE
