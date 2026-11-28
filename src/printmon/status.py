"""Describe a printer's state at one moment, and turn it into words.

A :class:`PrinterStatus` is what one check of a printer found: whether it
answered, Klipper's own state, the current job's state, file, progress and
times, and the temperatures. This module also reads Moonraker's
``/printer/objects/query`` answer into one, and formats statuses for the tray
tooltip and the terminal. It does not contact printers or decide what to
notify about.
"""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import PurePosixPath
from typing import Any

from printmon.fileinfo import FileInfo


class JobState(Enum):
    """The state of the printer's current job, as Klipper's ``print_stats`` reports it."""

    STANDBY = "standby"
    PRINTING = "printing"
    PAUSED = "paused"
    COMPLETE = "complete"
    CANCELLED = "cancelled"
    ERROR = "error"
    UNKNOWN = "unknown"

    @property
    def label(self) -> str:
        """Return the state in words."""
        return {
            JobState.STANDBY: "Idle",
            JobState.PRINTING: "Printing",
            JobState.PAUSED: "Paused",
            JobState.COMPLETE: "Finished",
            JobState.CANCELLED: "Cancelled",
            JobState.ERROR: "Failed",
            JobState.UNKNOWN: "Unknown",
        }[self]


@dataclass(frozen=True, slots=True)
class Temperature:
    """A heater's current and target temperature in °C."""

    current: float
    target: float


@dataclass(frozen=True, slots=True)
class PrinterStatus:
    """What one check of a printer found."""

    printer: str
    """The printer's name, as configured."""

    online: bool
    """Whether the printer answered."""

    job: JobState = JobState.UNKNOWN
    klippy_ready: bool = True
    """Whether Klipper itself is running normally (not shut down or in error)."""

    filename: str | None = None
    progress: float | None = None
    """Fraction printed, 0.0 to 1.0."""

    print_seconds: float | None = None
    """Time spent printing so far (not counting pauses)."""

    remaining_seconds: float | None = None
    message: str = ""
    """Klipper's or the job's message, such as an error's reason."""

    extruder: Temperature | None = None
    bed: Temperature | None = None
    current_layer: int | None = None
    total_layers: int | None = None
    z_height: float | None = None
    """The nozzle's height above the bed, in mm."""

    first_layer_height: float | None = None
    thumbnail: bytes | None = field(default=None, compare=False, repr=False)
    """The job's PNG preview picture, if the file has one."""

    @property
    def is_active(self) -> bool:
        """Return whether a job is running or paused."""
        return self.online and self.job in (JobState.PRINTING, JobState.PAUSED)

    @property
    def short_filename(self) -> str:
        """Return the file's name without folders or the ``.gcode`` suffix."""
        if not self.filename:
            return ""
        name = PurePosixPath(self.filename).name
        return name.removesuffix(".gcode").strip()

    def summary(self) -> str:
        """Return the status as one line, for the tray tooltip and the terminal."""
        if not self.online:
            return f"{self.printer}: offline{f' ({self.message})' if self.message else ''}"
        if not self.klippy_ready:
            return f"{self.printer}: printer error{f' ({self.message})' if self.message else ''}"
        parts = [f"{self.printer}: {self.job.label.lower()}"]
        if self.job is not JobState.STANDBY and self.short_filename:
            parts[0] += f" {self.short_filename}"
        if self.is_active and self.progress is not None:
            parts.append(f"{self.progress * 100:.0f} %")
        if self.is_active and self.remaining_seconds is not None:
            parts.append(f"{format_duration(self.remaining_seconds)} left")
        if self.job is JobState.ERROR and self.message:
            parts.append(self.message)
        return ", ".join(parts)


def parse_status(
    printer: str,
    objects: dict[str, Any],
    info: FileInfo | None = None,
) -> PrinterStatus:
    """Return the status in Moonraker's ``/printer/objects/query`` ``status`` object.

    ``info`` is what the job's file says about itself, if known: remaining time
    is taken from its estimate (or else worked out from progress), and it gives
    the layer count, first layer height and thumbnail.
    """
    info = info or FileInfo()
    stats = _mapping(objects.get("print_stats"))
    webhooks = _mapping(objects.get("webhooks"))
    display = _mapping(objects.get("display_status"))
    sdcard = _mapping(objects.get("virtual_sdcard"))

    try:
        job = JobState(str(stats.get("state", "unknown")))
    except ValueError:
        job = JobState.UNKNOWN
    klippy_ready = str(webhooks.get("state", "ready")) == "ready"
    progress = _number(display.get("progress"))
    if progress is None:
        progress = _number(sdcard.get("progress"))
    print_seconds = _number(stats.get("print_duration"))
    layers = _mapping(stats.get("info"))
    position = _mapping(objects.get("gcode_move")).get("gcode_position")
    z_height = _number(position[2]) if isinstance(position, list) and len(position) > 2 else None
    if z_height is None:
        z_height = _number(stats.get("z_pos"))  # Creality's own field
    total_layers = _integer(layers.get("total_layer")) or info.total_layers
    message = str(stats.get("message") or "")
    if not klippy_ready:
        message = str(webhooks.get("state_message") or message)
    return PrinterStatus(
        printer=printer,
        online=True,
        job=job,
        klippy_ready=klippy_ready,
        filename=str(stats["filename"]) if stats.get("filename") else None,
        progress=progress,
        print_seconds=print_seconds,
        remaining_seconds=_remaining(job, progress, print_seconds, info.estimated_seconds),
        message=message.strip(),
        extruder=_temperature(objects.get("extruder")),
        bed=_temperature(objects.get("heater_bed")),
        current_layer=_integer(layers.get("current_layer")),
        total_layers=total_layers,
        z_height=z_height,
        first_layer_height=info.first_layer_height,
        thumbnail=info.thumbnail,
    )


def format_duration(seconds: float) -> str:
    """Return a duration as ``2h 5m``, ``45m`` or ``30s``."""
    total = max(0, round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m"
    return f"{secs}s"


def _remaining(
    job: JobState,
    progress: float | None,
    print_seconds: float | None,
    estimated_seconds: float | None,
) -> float | None:
    """Return the estimated time left for an active job, or None."""
    if job not in (JobState.PRINTING, JobState.PAUSED) or print_seconds is None:
        return None
    if estimated_seconds is not None and estimated_seconds > print_seconds:
        return estimated_seconds - print_seconds
    if progress is not None and 0.01 <= progress < 1.0:
        return print_seconds / progress - print_seconds
    return None


def _temperature(value: Any) -> Temperature | None:
    """Return a heater's temperatures, or None if missing."""
    data = _mapping(value)
    current = _number(data.get("temperature"))
    if current is None:
        return None
    return Temperature(current, _number(data.get("target")) or 0.0)


def _mapping(value: Any) -> dict[str, Any]:
    """Return ``value`` if it is a dict, else an empty dict."""
    return value if isinstance(value, dict) else {}


def _integer(value: Any) -> int | None:
    """Return ``value`` as an int, or None if it is not a whole number."""
    number = _number(value)
    return int(number) if number is not None and number == int(number) else None


def _number(value: Any) -> float | None:
    """Return ``value`` as a float, or None if it is not a number."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)
