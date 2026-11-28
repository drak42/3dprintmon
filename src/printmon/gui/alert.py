"""Make problems hard to miss: an alert window that stays until dismissed, and a sound.

A failed print or a lost printer raises a small window on top of the others,
listing each problem with the time it happened; it stays until **Dismiss**.
The sound is a short two-tone chime made at start-up (no sound files to ship),
played with Qt Multimedia, or the system beep if that is not available.
"""

import io
import math
import struct
import tempfile
import wave
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from printmon.events import Event

SAMPLE_RATE = 22050


class AlertWindow(QDialog):
    """A window listing problems until the user dismisses it."""

    def __init__(self) -> None:
        """Create the (hidden) alert window."""
        super().__init__()
        self.setWindowTitle("3dprintmon: printer problem")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(380)
        self._list = QLabel()
        self._list.setWordWrap(True)
        self._list.setTextFormat(Qt.TextFormat.RichText)
        dismiss = QPushButton("Dismiss")
        dismiss.clicked.connect(self.dismiss)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(dismiss)
        layout = QVBoxLayout(self)
        layout.addWidget(self._list)
        layout.addLayout(buttons)
        self.problems: list[tuple[datetime, Event]] = []

    def add(self, event: Event, when: datetime) -> None:
        """Add a problem and show the window on top."""
        self.problems.append((when, event))
        rows = [
            f"<p><b>{_escape(item.title)}</b> <span style='color:#777'>{at:%H:%M}</span>"
            f"<br>{_escape(item.message)}</p>"
            for at, item in self.problems
        ]
        self._list.setText("".join(rows))
        self.adjustSize()
        self.show()
        self.raise_()
        self.activateWindow()

    def dismiss(self) -> None:
        """Clear the problems and hide the window."""
        self.problems.clear()
        self.hide()


class Chime:
    """A short alert sound."""

    def __init__(self) -> None:
        """Prepare the sound (Qt Multimedia if available, else the system beep)."""
        self._effect = None
        try:
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:  # some packagers leave Qt Multimedia out
            return
        path = Path(tempfile.gettempdir()) / "3dprintmon-chime.wav"
        if not path.exists():
            path.write_bytes(chime_wav())
        effect = QSoundEffect()
        effect.setSource(QUrl.fromLocalFile(str(path)))
        effect.setVolume(0.6)
        self._effect = effect

    def play(self) -> None:
        """Play the sound."""
        if self._effect is not None:
            self._effect.play()
        else:
            QApplication.beep()


def chime_wav() -> bytes:
    """Return a two-tone chime as WAV bytes."""
    frames = bytearray()
    for frequency, seconds in ((880.0, 0.18), (660.0, 0.32)):
        count = int(SAMPLE_RATE * seconds)
        for index in range(count):
            fade = min(1.0, index / 400, (count - index) / 1500)
            value = 0.5 * fade * math.sin(2 * math.pi * frequency * index / SAMPLE_RATE)
            frames += struct.pack("<h", int(value * 32767))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        output.writeframes(bytes(frames))
    return buffer.getvalue()


def _escape(text: str) -> str:
    """Return ``text`` safe to show as rich text."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
