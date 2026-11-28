"""Make the pictures in the README: a demo GIF, the tray menu and the terminal commands.

Run from the repository root with the demo extra installed::

    pip install -e ".[demo]"
    QT_QPA_PLATFORM=offscreen python docs/demo/make_media.py --printer http://PRINTER:7125

The GIF and menu use sample job data drawn by the real window, icon and menu
code. The terminal picture is the real output of ``add``, ``list`` and
``status`` against ``--printer`` (with a temporary settings file); its address
is shown as ``--show-as`` so a home network's address is not published. The
notification in the GIF is an illustration: each desktop draws its own.
"""

import argparse
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, time
from functools import cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from sample_thumbnail import sample_thumbnail  # noqa: E402

from printmon.config import PrinterConfig, Settings  # noqa: E402
from printmon.events import Event, EventKind  # noqa: E402
from printmon.gui.alert import AlertWindow  # noqa: E402
from printmon.gui.icons import draw_pixmap  # noqa: E402
from printmon.gui.settings_dialog import SettingsDialog  # noqa: E402
from printmon.gui.tray import TrayApp  # noqa: E402
from printmon.gui.window import StatusWindow  # noqa: E402
from printmon.monitor import CheckResult, Overall, overall  # noqa: E402
from printmon.policy import QuietHours, SoundMode  # noqa: E402
from printmon.status import JobState, PrinterStatus, Temperature  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "images"
"""docs/images, wherever the script is run from."""
WIDTH, HEIGHT = 840, 420
JOB = "bracket_PETG_2h44m.gcode"
TOTAL = 2 * 3600 + 44 * 60


@cache
def thumbnail() -> bytes:
    """Return the sample part's thumbnail (drawn once, after Qt has started)."""
    return sample_thumbnail()


def k2(progress: float, job: JobState = JobState.PRINTING) -> PrinterStatus:
    """Return a sample K2 Plus status at ``progress``."""
    done = job is JobState.COMPLETE
    return PrinterStatus(
        printer="K2 Plus",
        online=True,
        job=job,
        filename=JOB,
        progress=progress,
        print_seconds=TOTAL * progress,
        remaining_seconds=None if done else TOTAL * (1 - progress),
        extruder=Temperature(40 if done else 249.6, 0 if done else 250),
        bed=Temperature(55 if done else 70.1, 0 if done else 70),
        thumbnail=thumbnail(),
    )


ENDER = PrinterStatus(
    printer="Ender-3 V3 SE",
    online=True,
    job=JobState.STANDBY,
    extruder=Temperature(24, 0),
    bed=Temperature(23, 0),
)


def to_image(pixmap: QPixmap) -> Image.Image:
    """Return a Qt pixmap as a Pillow image."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    from io import BytesIO

    return Image.open(BytesIO(bytes(buffer.data().data()))).convert("RGB")


def frame(tray: TrayApp, statuses: Sequence[PrinterStatus], notice: Event | None) -> QPixmap:
    """Draw one frame: a top bar with the tray icon and tooltip, the window, and a notification."""
    tray.show_result(CheckResult(tuple(statuses), ()))
    canvas = QPixmap(WIDTH, HEIGHT)
    canvas.fill(QColor("#e9edf1"))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # A desktop's top bar with the tray icon and its tooltip.
    painter.fillRect(0, 0, WIDTH, 34, QColor("#2b2f36"))
    state, progress = overall(statuses)
    painter.drawPixmap(WIDTH - 44, 4, draw_pixmap(state, progress, 26))
    small = QFont()
    small.setPointSize(9)
    painter.setFont(small)
    painter.setPen(QColor("#d8dde3"))
    painter.drawText(QRect(12, 0, 200, 34), Qt.AlignmentFlag.AlignVCenter, "3dprintmon in the tray")
    tip = tray.tray.toolTip().split("\n")
    metrics = QFontMetrics(small)
    tip_width = max(metrics.horizontalAdvance(line) for line in tip) + 20
    tip_rect = QRect(WIDTH - tip_width - 8, 40, tip_width, 18 * len(tip) + 12)
    painter.setPen(QColor("#9aa3ad"))
    painter.setBrush(QColor("#fffbe6"))
    painter.drawRoundedRect(tip_rect, 4, 4)
    painter.setPen(QColor("#222"))
    for number, line in enumerate(tip):
        painter.drawText(tip_rect.x() + 10, tip_rect.y() + 20 + 18 * number, line)

    # The status window.
    window = tray.window
    window.resize(400, window.sizeHint().height())
    QApplication.processEvents()
    shot = window.grab()
    painter.fillRect(QRect(26, 54, shot.width() + 8, shot.height() + 34), QColor("#b9c0c8"))
    painter.fillRect(QRect(30, 58, shot.width(), 26), QColor("#d6dbe1"))
    painter.setPen(QColor("#333"))
    painter.drawText(QRect(30, 58, shot.width(), 26), Qt.AlignmentFlag.AlignCenter, "3dprintmon")
    painter.drawPixmap(30, 84, shot)

    # The notification (an illustration: each desktop draws its own).
    if notice is not None:
        box = QRect(WIDTH - 340, HEIGHT - 120, 320, 96)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#30343b"))
        painter.drawRoundedRect(box, 10, 10)
        painter.drawPixmap(box.x() + 14, box.y() + 16, draw_pixmap(state, None, 34))
        bold = QFont()
        bold.setPointSize(10)
        bold.setBold(True)
        painter.setFont(bold)
        painter.setPen(QColor("white"))
        painter.drawText(box.x() + 60, box.y() + 30, notice.title)
        painter.setFont(small)
        painter.setPen(QColor("#d8dde3"))
        painter.drawText(
            QRect(box.x() + 60, box.y() + 40, box.width() - 72, 48),
            Qt.TextFlag.TextWordWrap,
            notice.message,
        )
    painter.end()
    return canvas


def make_gif(app: QApplication) -> None:
    """Write ``demo.gif``: a print counting down to finished, then the notification."""
    settings = Settings(
        printers=(PrinterConfig("K2 Plus", "http://k2:7125"), PrinterConfig("Ender-3 V3 SE", "http://e3:7125"))
    )
    tray = TrayApp(app, settings, autostart=NoAutostart())  # type: ignore[arg-type]
    finished = Event(EventKind.FINISHED, "K2 Plus: print finished", "bracket_PETG_2h44m in 2h 44m.")
    frames: list[tuple[QPixmap, int]] = []
    for progress in (0.86, 0.9, 0.94, 0.97, 0.99):
        frames.append((frame(tray, [k2(progress), ENDER], None), 700))
    done = [k2(1.0, JobState.COMPLETE), ENDER]
    frames.append((frame(tray, done, None), 500))
    frames.append((frame(tray, done, finished), 3500))
    images = [to_image(pixmap) for pixmap, _ in frames]
    images[0].save(
        OUT / "demo.gif",
        save_all=True,
        append_images=images[1:],
        duration=[ms for _, ms in frames],
        loop=0,
        optimize=True,
    )


def make_window(app: QApplication) -> None:
    """Write ``status-window.png``: the window with a print running and one finished."""
    window = StatusWindow(["K2 Plus", "Ender-3 V3 SE"])
    finished = replace(
        ENDER, job=JobState.COMPLETE, filename="clip_PLA_45m.gcode", progress=1.0,
        print_seconds=2700, extruder=Temperature(41, 0), bed=Temperature(38, 0),
    )
    window.show_statuses([k2(0.62), finished])
    window.resize(400, window.sizeHint().height())
    window.show()
    QApplication.processEvents()
    window.grab().save(str(OUT / "status-window.png"))
    window.hide()


def make_icons(app: QApplication) -> None:
    """Write ``tray-icons.png``: every state's icon with its name."""
    states = [
        (Overall.PRINTING, 0.62, "Printing"),
        (Overall.PAUSED, 0.4, "Paused"),
        (Overall.FINISHED, None, "Finished"),
        (Overall.PROBLEM, None, "Problem"),
        (Overall.IDLE, None, "Idle"),
        (Overall.OFFLINE, None, "Offline"),
    ]
    strip = QPixmap(len(states) * 110, 120)
    strip.fill(QColor("white"))
    painter = QPainter(strip)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont()
    font.setPointSize(11)
    painter.setFont(font)
    for number, (state, progress, label) in enumerate(states):
        painter.drawPixmap(number * 110 + 23, 12, draw_pixmap(state, progress, 64))
        painter.setPen(QColor("#222"))
        painter.drawText(QRect(number * 110, 82, 110, 30), Qt.AlignmentFlag.AlignCenter, label)
    painter.end()
    strip.save(str(OUT / "tray-icons.png"))


def make_menu(app: QApplication) -> None:
    """Write ``tray-menu.png``: the tray menu with two printers."""
    settings = Settings(
        printers=(PrinterConfig("K2 Plus", "http://k2:7125"), PrinterConfig("Ender-3 V3 SE", "http://e3:7125"))
    )
    tray = TrayApp(app, settings, autostart=NoAutostart())  # type: ignore[arg-type]
    tray.show_result(CheckResult((k2(0.62), ENDER), ()))
    menu = tray.tray.contextMenu()
    menu.adjustSize()
    menu.grab().save(str(OUT / "tray-menu.png"))


class NoAutostart:
    """Stands in for starting at login, so making pictures never touches it."""

    def is_enabled(self) -> bool:
        return True

    def enable(self) -> None:
        pass

    def disable(self) -> None:
        pass


def make_settings(app: QApplication) -> None:
    """Write ``settings-window.png``: the settings window with two printers."""
    settings = Settings(
        printers=(
            PrinterConfig("K2 Plus", "http://192.168.1.20:7125", web_url="http://192.168.1.20"),
            PrinterConfig("Voron", "http://voron.local:7125", camera_url="http://voron.local/webcam/?action=snapshot"),
        ),
        quiet_hours=QuietHours(time(22, 0), time(7, 0)),
        sound=SoundMode.PROBLEMS,
    )
    dialog = SettingsDialog(settings, autostart_on=True)
    dialog.resize(760, dialog.sizeHint().height())
    dialog.show()
    QApplication.processEvents()
    dialog.grab().save(str(OUT / "settings-window.png"))
    dialog.hide()


def make_alert(app: QApplication) -> None:
    """Write ``alert-window.png``: a failure held on screen until dismissed."""
    alerts = AlertWindow()
    alerts.add(
        Event(EventKind.FAILED, "K2 Plus: print failed", "bracket_PETG_2h44m: Filament runout detected"),
        datetime(2026, 11, 28, 3, 12),
    )
    QApplication.processEvents()
    alerts.grab().save(str(OUT / "alert-window.png"))
    alerts.dismiss()


def make_terminal(printer: str, show_as: str) -> None:
    """Write ``terminal.png``: the real output of add, list and status for ``printer``."""
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, PRINTMON_CONFIG=str(Path(folder) / "config.toml"))
        commands = [
            ["add", "K2 Plus", printer],
            ["list"],
            ["status"],
        ]
        lines: list[tuple[str, str]] = []
        for args in commands:
            shown = " ".join(f'"{a}"' if " " in a else a for a in args).replace(printer, show_as)
            lines.append(("prompt", f"$ 3dprintmon {shown}"))
            done = subprocess.run(
                [sys.executable, "-m", "printmon", *args],
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            host = printer.split("://", 1)[-1].split(":")[0]
            shown_host = show_as.split("://", 1)[-1].split(":")[0]
            for line in (done.stdout + done.stderr).splitlines():
                lines.append(("out", line.replace(host, shown_host)))
            lines.append(("out", ""))

    font = QFont("DejaVu Sans Mono")
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSize(10)
    metrics = QFontMetrics(font)
    height = 24 + metrics.lineSpacing() * len(lines)
    width = max(metrics.horizontalAdvance(text) for _, text in lines) + 40
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#1e2127"))
    painter = QPainter(image)
    painter.setFont(font)
    for number, (kind, text) in enumerate(lines):
        painter.setPen(QColor("#8ccf7e" if kind == "prompt" else "#d8dde3"))
        painter.drawText(20, 16 + metrics.ascent() + metrics.lineSpacing() * number, text)
    painter.end()
    image.save(str(OUT / "terminal.png"))


def main() -> None:
    """Make every picture."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--printer", required=True, help="a real Moonraker printer for the terminal picture")
    parser.add_argument("--show-as", default="http://192.168.1.20:7125", help="address shown instead")
    args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    OUT.mkdir(parents=True, exist_ok=True)
    make_gif(app)
    make_window(app)
    make_icons(app)
    make_menu(app)
    make_settings(app)
    make_alert(app)
    make_terminal(args.printer, args.show_as)
    print("Wrote demo.gif, status-window.png, tray-icons.png, tray-menu.png, settings-window.png, alert-window.png and terminal.png in", OUT)
    sys.stdout.flush()
    os._exit(0)  # skip Qt's teardown of the offscreen windows, which can crash


if __name__ == "__main__":
    main()
