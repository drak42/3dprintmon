"""Read what a G-code file says about itself: its thumbnail, layers and time estimate.

Slicers write preview pictures (``; thumbnail begin 300x300 8376`` blocks of
base64 PNG) and the layer count at the top of a G-code file, and the time
estimate and settings at the bottom. Some printers' Moonraker (such as the
Creality K2's) does not index these, so 3dprintmon reads the file's first and
last few kilobytes itself. This module only parses text; fetching it is
:mod:`printmon.moonraker`'s job.
"""

import base64
import binascii
import re
from dataclasses import dataclass

HEAD_BYTES = 192 * 1024
"""How much of the start of a file is read for thumbnails and the layer count."""

TAIL_BYTES = 64 * 1024
"""How much of the end of a file is read for the time estimate and settings."""

MAX_THUMBNAIL_SIDE = 400
"""Thumbnails larger than this are not used (a smaller one is picked if there is one)."""

_THUMBNAIL = re.compile(
    r"^; thumbnail(?:_PNG)? begin (\d+)x(\d+) \d+\s*$(.*?)^; thumbnail(?:_PNG)? end",
    re.MULTILINE | re.DOTALL,
)
_LAYERS = re.compile(
    r"^;\s*(?:total layer number|total layers count|LAYER_COUNT|layer_count)\s*[:=]\s*(\d+)",
    re.MULTILINE | re.IGNORECASE,
)
_ESTIMATE = re.compile(
    r"^;\s*(?:estimated printing time \(normal mode\)|total estimated time|"
    r"estimated printing time|TIME)\s*[:=]\s*([^\r\n;]+)",
    re.MULTILINE | re.IGNORECASE,
)
_FIRST_LAYER = re.compile(
    r"^;\s*(?:initial_layer_print_height|first_layer_height)\s*=\s*([\d.]+)",
    re.MULTILINE,
)
_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)\s*([dhms])")


@dataclass(frozen=True, slots=True)
class FileInfo:
    """What a G-code file says about itself; every field may be unknown."""

    estimated_seconds: float | None = None
    total_layers: int | None = None
    first_layer_height: float | None = None
    thumbnail: bytes | None = None
    """A PNG preview picture."""

    def merged(self, other: "FileInfo") -> "FileInfo":
        """Return this info with the gaps filled from ``other``."""
        return FileInfo(
            estimated_seconds=self.estimated_seconds or other.estimated_seconds,
            total_layers=self.total_layers or other.total_layers,
            first_layer_height=self.first_layer_height or other.first_layer_height,
            thumbnail=self.thumbnail or other.thumbnail,
        )


def parse_gcode_ends(head: str, tail: str) -> FileInfo:
    """Return what the start (``head``) and end (``tail``) of a G-code file say."""
    text = head + "\n" + tail
    layers = _LAYERS.search(text)
    first_layer = _FIRST_LAYER.search(tail) or _FIRST_LAYER.search(head)
    return FileInfo(
        estimated_seconds=_estimate(tail) or _estimate(head),
        total_layers=int(layers.group(1)) if layers else None,
        first_layer_height=float(first_layer.group(1)) if first_layer else None,
        thumbnail=best_thumbnail(head),
    )


def best_thumbnail(text: str) -> bytes | None:
    """Return the largest PNG thumbnail up to ``MAX_THUMBNAIL_SIDE``, or None."""
    best: tuple[int, bytes] | None = None
    for match in _THUMBNAIL.finditer(text):
        width, height = int(match.group(1)), int(match.group(2))
        if max(width, height) > MAX_THUMBNAIL_SIDE:
            continue
        data = "".join(line.lstrip("; ").strip() for line in match.group(3).splitlines())
        try:
            png = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            continue
        if not png.startswith(b"\x89PNG"):
            continue
        if best is None or width * height > best[0]:
            best = (width * height, png)
    return best[1] if best else None


def parse_duration(text: str) -> float | None:
    """Return seconds for a slicer's duration (``1h 25m 38s``, ``1d 2h``, or plain seconds)."""
    text = text.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text)
    parts = _DURATION_PART.findall(text)
    if not parts:
        return None
    scale = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return float(sum(float(value) * scale[unit] for value, unit in parts))


def _estimate(text: str) -> float | None:
    """Return the slicer's time estimate in ``text``, if any."""
    match = _ESTIMATE.search(text)
    return parse_duration(match.group(1)) if match else None
