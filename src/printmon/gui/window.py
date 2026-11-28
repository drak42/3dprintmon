"""The status window: one card per printer with its job, progress, times and temperatures.

Each card also shows the job's thumbnail (from its G-code) and, while
printing, a camera picture when one is available.

The window is small and stays out of the way: closing it only hides it, and
the tray menu shows it again. It shows what it is given; checking printers is
the tray app's job.
"""

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from printmon.gui.icons import draw_pixmap
from printmon.monitor import overall
from printmon.status import JobState, PrinterStatus, Temperature, format_duration

THUMBNAIL_SIZE = 96
CAMERA_WIDTH = 320


class PrinterCard(QFrame):
    """One printer's status."""

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        """Create an empty card for the printer called ``name``."""
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self._badge = QLabel()
        self._title = QLabel(f"<b>{_escape(name)}</b>")
        self._state = QLabel("Checking…")
        self._file = QLabel()
        self._file.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._progress = QProgressBar()
        self._progress.setRange(0, 1000)
        self._progress.setTextVisible(True)
        self._times = QLabel()
        self._temps = QLabel()
        self._message = QLabel()
        self._message.setWordWrap(True)
        self._thumbnail = QLabel()
        self._thumbnail.setFixedSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE)
        self._thumbnail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._thumbnail.hide()
        self._thumbnail_data: bytes | None = None
        self._camera = QLabel()
        self._camera.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._camera.hide()

        header = QHBoxLayout()
        header.addWidget(self._badge)
        header.addWidget(self._title, 1)
        header.addWidget(self._state)
        details = QVBoxLayout()
        for widget in (self._file, self._progress, self._times, self._temps, self._message):
            details.addWidget(widget)
        body = QHBoxLayout()
        body.addWidget(self._thumbnail, 0, Qt.AlignmentFlag.AlignTop)
        body.addLayout(details, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(header)
        layout.addLayout(body)
        layout.addWidget(self._camera)

    def show_status(self, status: PrinterStatus) -> None:
        """Show ``status`` on the card."""
        state, progress = overall([status])
        self._badge.setPixmap(draw_pixmap(state, progress if status.is_active else None, 20))
        if not status.online:
            self._state.setText("Offline")
        elif not status.klippy_ready:
            self._state.setText("Printer error")
        else:
            self._state.setText(status.job.label)

        shows_job = status.online and status.job not in (JobState.STANDBY, JobState.UNKNOWN)
        self._file.setText(status.short_filename if shows_job else "")
        self._file.setVisible(shows_job and bool(status.short_filename))

        has_progress = shows_job and status.progress is not None
        self._progress.setVisible(has_progress)
        if has_progress and status.progress is not None:
            self._progress.setValue(round(status.progress * 1000))
            self._progress.setFormat(f"{status.progress * 100:.1f} %")

        times = []
        if shows_job and status.print_seconds is not None:
            label = "took" if status.job is JobState.COMPLETE else "printing for"
            times.append(f"{label} {format_duration(status.print_seconds)}")
        if status.is_active and status.remaining_seconds is not None:
            times.append(f"about {format_duration(status.remaining_seconds)} left")
        self._times.setText(" · ".join(times).capitalize())
        self._times.setVisible(bool(times))

        temps = []
        if status.online and status.extruder:
            temps.append(f"Nozzle {_temperature(status.extruder)}")
        if status.online and status.bed:
            temps.append(f"Bed {_temperature(status.bed)}")
        self._temps.setText(" · ".join(temps))
        self._temps.setVisible(bool(temps))

        self._message.setText(status.message)
        self._message.setVisible(bool(status.message))
        self._show_thumbnail(status.thumbnail if shows_job else None)
        if not status.is_active:
            self.show_camera(None)

    def show_camera(self, picture: bytes | None) -> None:
        """Show a camera picture under the job, or hide it (None)."""
        pixmap = QPixmap()
        if picture is None or not pixmap.loadFromData(picture):
            self._camera.hide()
            return
        self._camera.setPixmap(
            pixmap.scaledToWidth(CAMERA_WIDTH, Qt.TransformationMode.SmoothTransformation)
        )
        self._camera.show()

    def _show_thumbnail(self, picture: bytes | None) -> None:
        """Show the job's thumbnail, loading it only when it changes."""
        if picture == self._thumbnail_data:
            return
        self._thumbnail_data = picture
        pixmap = QPixmap()
        if picture is None or not pixmap.loadFromData(picture):
            self._thumbnail.hide()
            return
        self._thumbnail.setPixmap(
            pixmap.scaled(
                THUMBNAIL_SIZE,
                THUMBNAIL_SIZE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self._thumbnail.show()


class StatusWindow(QWidget):
    """A small window listing every printer's status."""

    def __init__(self, names: Sequence[str]) -> None:
        """Create the window with a card for each printer name."""
        super().__init__()
        self.setWindowTitle("3dprintmon")
        self.setMinimumWidth(340)
        layout = QVBoxLayout(self)
        self._cards: dict[str, PrinterCard] = {}
        for name in names:
            card = PrinterCard(name)
            self._cards[name] = card
            layout.addWidget(card)
        if not names:
            layout.addWidget(
                QLabel("No printers yet. Add one with:\n3dprintmon add NAME http://printer:7125")
            )
        layout.addStretch(1)

    def show_statuses(self, statuses: Sequence[PrinterStatus]) -> None:
        """Show the latest status of each printer."""
        for status in statuses:
            card = self._cards.get(status.printer)
            if card is not None:
                card.show_status(status)

    def show_camera(self, printer: str, picture: bytes | None) -> None:
        """Show (or hide, with None) a printer's camera picture."""
        card = self._cards.get(printer)
        if card is not None:
            card.show_camera(picture)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt's name)
        """Hide instead of closing, so the tray keeps running."""
        event.ignore()
        self.hide()


def _temperature(value: Temperature) -> str:
    """Return a heater's temperature, with its target when heating."""
    if value.target > 0:
        return f"{value.current:.0f} / {value.target:.0f} °C"
    return f"{value.current:.0f} °C"


def _escape(text: str) -> str:
    """Return ``text`` safe to show as rich text."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
