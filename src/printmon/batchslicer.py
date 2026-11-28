"""Use the printers set up in BatchSlicer, so each printer is set up once.

BatchSlicer (https://github.com/drak42/batch_slicer) lists its configured
printers with ``batchslicer printers --json --with-keys``. This module runs
that command and turns its Moonraker printers into 3dprintmon printers;
OctoPrint printers are skipped (3dprintmon watches Moonraker printers). An API
key BatchSlicer reads from an environment variable comes across as that
variable's name. Neither program reads the other's files: the command's
small, versioned JSON is the only contract. This module does not change
BatchSlicer's settings or contact printers.
"""

import json
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from printmon.config import PrinterConfig, Settings
from printmon.moonraker import normalise_url

FORMAT_VERSION = 1
"""The version of ``batchslicer printers --json`` this module reads."""

TIMEOUT_SECONDS = 30


class BatchSlicerError(Exception):
    """Raised when BatchSlicer's printers cannot be read; the message says what to do."""


@dataclass(frozen=True, slots=True)
class SharedPrinters:
    """The printers read from BatchSlicer."""

    printers: tuple[PrinterConfig, ...]
    skipped: tuple[str, ...] = ()
    """Printers that could not be used, each with the reason."""


def find_batchslicer() -> list[str] | None:
    """Return the command that runs BatchSlicer, or None if it is not installed."""
    program = shutil.which("batchslicer")
    return [program] if program else None


def read_printers(command: Sequence[str] | None = None) -> SharedPrinters:
    """Return BatchSlicer's Moonraker printers; raises :class:`BatchSlicerError` if it cannot."""
    command = list(command) if command else find_batchslicer()
    if not command:
        raise BatchSlicerError(
            "BatchSlicer is not installed (no batchslicer program on the PATH). "
            "Install it with: pipx install batchslicer"
        )
    try:
        done = subprocess.run(
            [*command, "printers", "--json", "--with-keys"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BatchSlicerError(f"Could not run BatchSlicer: {error}") from error
    try:
        data = json.loads(done.stdout)
    except json.JSONDecodeError as error:
        if "printers" in done.stderr and ("invalid choice" in done.stderr or "unrecognized" in done.stderr):
            raise BatchSlicerError(
                "This BatchSlicer is too old to share its printers. "
                "Upgrade it with: pipx upgrade batchslicer"
            ) from error
        reason = (done.stderr or done.stdout).strip().splitlines()
        raise BatchSlicerError(
            f"BatchSlicer did not list its printers: {reason[-1] if reason else 'no output'}"
        ) from error
    return parse_printers(data)


def parse_printers(data: Any) -> SharedPrinters:
    """Return the printers in ``batchslicer printers --json`` output."""
    if not isinstance(data, dict) or data.get("format") != FORMAT_VERSION:
        raise BatchSlicerError(
            "BatchSlicer listed its printers in a format this 3dprintmon does not know. "
            "Upgrade 3dprintmon with: pipx upgrade 3dprintmon"
        )
    if data.get("error"):
        raise BatchSlicerError(f"BatchSlicer's configuration has a problem: {data['error']}")
    printers: list[PrinterConfig] = []
    skipped: list[str] = []
    entries = data.get("printers")
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not entry.get("name") or not entry.get("url"):
            continue
        name = str(entry["name"])
        if entry.get("type", "moonraker") != "moonraker":
            skipped.append(f"{name}: {entry.get('type')} printers are not supported yet")
            continue
        try:
            url = normalise_url(str(entry["url"]), default_port=False)
        except ValueError as error:
            skipped.append(f"{name}: {error}")
            continue
        printers.append(
            PrinterConfig(
                name=name,
                url=url,
                api_key=str(entry["api_key"]) if entry.get("api_key") else None,
                api_key_env=str(entry["api_key_env"]) if entry.get("api_key_env") else None,
            )
        )
    return SharedPrinters(tuple(printers), tuple(skipped))


def merge_printers(
    own: Sequence[PrinterConfig], shared: Sequence[PrinterConfig]
) -> tuple[PrinterConfig, ...]:
    """Return ``own`` printers plus the shared ones not already there (by name or address)."""
    names = {printer.name.casefold() for printer in own}
    urls = {printer.url.rstrip("/") for printer in own}
    added = [
        printer
        for printer in shared
        if printer.name.casefold() not in names and printer.url.rstrip("/") not in urls
    ]
    return (*own, *added)


def with_shared_printers(settings: Settings, command: Sequence[str] | None = None) -> Settings:
    """Return ``settings`` with BatchSlicer's printers added, if ``batchslicer_printers`` is on.

    Raises :class:`BatchSlicerError` if they cannot be read; the caller decides
    whether to carry on without them.
    """
    if not settings.batchslicer_printers:
        return settings
    shared = read_printers(command)
    return settings.with_printers(merge_printers(settings.printers, shared.printers))
