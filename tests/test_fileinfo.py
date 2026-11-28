"""Tests for reading what a G-code file says about itself."""

import base64

from conftest import PNG, make_png
from printmon.fileinfo import FileInfo, best_thumbnail, parse_duration, parse_gcode_ends


def thumbnail_block(png: bytes, size: str) -> str:
    """Return a slicer-style thumbnail block for ``png``."""
    data = base64.b64encode(png).decode()
    lines = [f"; {data[i:i + 76]}" for i in range(0, len(data), 76)]
    return "\n".join([f"; thumbnail begin {size} {len(data)}", *lines, "; thumbnail end"])


HEAD = "\n".join(
    [
        "; HEADER_BLOCK_START",
        "; total layer number: 66",
        thumbnail_block(make_png(1, 1), "96x96"),
        thumbnail_block(PNG, "300x300"),
        thumbnail_block(make_png(3, 3), "600x600"),
        "G28",
    ]
)
TAIL = "\n".join(
    [
        "; filament used [g] = 23.92",
        "; estimated printing time (normal mode) = 1h 25m 38s",
        "; initial_layer_print_height = 0.3",
    ]
)


def test_a_k2_style_file_gives_its_estimate_layers_and_thumbnail() -> None:
    """The header's layers and thumbnails and the footer's estimate are read."""
    info = parse_gcode_ends(HEAD, TAIL)

    assert info.estimated_seconds == 5138.0
    assert info.total_layers == 66
    assert info.first_layer_height == 0.3
    assert info.thumbnail == PNG  # the largest up to 400 px, not the 600 px one


def test_files_without_details_give_nothing() -> None:
    """A plain file gives an empty FileInfo, not an error."""
    assert parse_gcode_ends("G28\nG1 X10", "M84") == FileInfo()


def test_broken_thumbnails_are_skipped() -> None:
    """Thumbnail blocks that are not valid base64 PNG are ignored."""
    broken = "; thumbnail begin 300x300 10\n; not-base64!!\n; thumbnail end"

    assert best_thumbnail(broken) is None


def test_durations_in_slicer_formats() -> None:
    """Slicers' duration styles are all understood."""
    assert parse_duration("1h 25m 38s") == 5138
    assert parse_duration("1d 2h 3m") == 93780
    assert parse_duration("4500") == 4500
    assert parse_duration("soon") is None


def test_merged_fills_only_the_gaps() -> None:
    """Merging keeps known values and fills unknown ones."""
    known = FileInfo(estimated_seconds=100)

    assert known.merged(FileInfo(estimated_seconds=5, total_layers=9)) == FileInfo(100, 9)
