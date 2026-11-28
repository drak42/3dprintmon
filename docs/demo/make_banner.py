"""Draw the README banner (docs/images/banner.png) with the app's own icon and window code.

Run from the repository root: ``QT_QPA_PLATFORM=offscreen python docs/demo/make_banner.py``.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from sample_thumbnail import sample_thumbnail  # noqa: E402

from printmon.gui.icons import draw_pixmap  # noqa: E402
from printmon.gui.window import StatusWindow  # noqa: E402
from printmon.monitor import Overall  # noqa: E402
from printmon.status import JobState, PrinterStatus, Temperature  # noqa: E402

WIDTH, HEIGHT = 1280, 420


def main() -> None:
    """Draw and save the banner."""
    app = QApplication.instance() or QApplication([])
    banner = QPixmap(WIDTH, HEIGHT)
    painter = QPainter(banner)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, WIDTH, HEIGHT)
    gradient.setColorAt(0, QColor("#1b1f26"))
    gradient.setColorAt(1, QColor("#26303b"))
    painter.fillRect(0, 0, WIDTH, HEIGHT, gradient)

    painter.drawPixmap(60, 70, draw_pixmap(Overall.PRINTING, 0.7, 96))
    title = QFont()
    title.setPointSize(44)
    title.setBold(True)
    painter.setFont(title)
    painter.setPen(QColor("white"))
    painter.drawText(QRectF(176, 66, 600, 100), Qt.AlignmentFlag.AlignVCenter, "3dprintmon")
    text = QFont()
    text.setPointSize(17)
    painter.setFont(text)
    painter.setPen(QColor("#cfd6de"))
    painter.drawText(
        QRectF(60, 190, 640, 90),
        Qt.TextFlag.TextWordWrap,
        "Your Klipper 3D printers in the system tray. Know the moment a print "
        "finishes, fails or needs you.",
    )
    small = QFont()
    small.setPointSize(12)
    painter.setFont(small)
    x = 60
    for state, label in (
        (Overall.FINISHED, "Finished"),
        (Overall.PAUSED, "Paused"),
        (Overall.PROBLEM, "Failed"),
        (Overall.OFFLINE, "Offline"),
    ):
        painter.drawPixmap(x, 312, draw_pixmap(state, None, 34))
        painter.setPen(QColor("#cfd6de"))
        painter.drawText(QRectF(x + 42, 312, 120, 34), Qt.AlignmentFlag.AlignVCenter, label)
        x += 150
    painter.setPen(QColor("#8b95a1"))
    painter.drawText(QRectF(60, 362, 640, 30), Qt.AlignmentFlag.AlignVCenter,
                     "Linux · macOS · Windows   ·   Moonraker / Klipper   ·   free and open source")

    window = StatusWindow(["K2 Plus"])
    window.show_statuses([
        PrinterStatus(
            "K2 Plus", True, JobState.PRINTING, filename="bracket_PETG_2h44m.gcode", progress=0.62,
            print_seconds=6100, remaining_seconds=3700, extruder=Temperature(249.6, 250),
            bed=Temperature(70.1, 70), thumbnail=sample_thumbnail(),
        )
    ])
    window.resize(440, window.sizeHint().height())
    window.show()
    app.processEvents()
    shot = window.grab()
    left = WIDTH - shot.width() - 60
    top = (HEIGHT - shot.height()) // 2
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 90))
    painter.drawRoundedRect(QRectF(left - 6, top - 2, shot.width() + 16, shot.height() + 16), 10, 10)
    painter.drawPixmap(left, top, shot)
    painter.end()
    out = Path(__file__).resolve().parent.parent / "images" / "banner.png"
    banner.save(str(out))
    print("Wrote", out)


if __name__ == "__main__":
    main()
