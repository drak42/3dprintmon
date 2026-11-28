"""Draw the tray icon for a state: a coloured disc, a progress ring while printing.

Icons are drawn at run time, so there are no image files to ship and the
progress ring can show the actual percentage. This module only draws.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from printmon.monitor import Overall

COLOURS = {
    Overall.PROBLEM: "#d0312d",
    Overall.PAUSED: "#e6a700",
    Overall.PRINTING: "#2e8b57",
    Overall.FINISHED: "#1a5fb4",
    Overall.IDLE: "#7a8a99",
    Overall.OFFLINE: "#9a9a9a",
}
"""The colour of each state."""

SIZE = 64


def draw_pixmap(state: Overall, progress: float | None = None, size: int = SIZE) -> QPixmap:
    """Return the icon for ``state`` as a pixmap; ``progress`` (0–1) draws a ring."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    colour = QColor(COLOURS[state])
    margin = size * 0.06
    ring = size * 0.12
    outer = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)

    if progress is not None:
        track = QPen(QColor(colour.red(), colour.green(), colour.blue(), 70), ring)
        painter.setPen(track)
        painter.drawEllipse(outer.adjusted(ring / 2, ring / 2, -ring / 2, -ring / 2))
        arc = QPen(colour, ring)
        arc.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(arc)
        span = -int(max(0.0, min(1.0, progress)) * 360 * 16)
        painter.drawArc(outer.adjusted(ring / 2, ring / 2, -ring / 2, -ring / 2), 90 * 16, span)
        inner = outer.adjusted(ring * 1.6, ring * 1.6, -ring * 1.6, -ring * 1.6)
    else:
        inner = outer

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour)
    painter.drawEllipse(inner)
    _draw_mark(painter, state, inner)
    painter.end()
    return pixmap


def draw_icon(state: Overall, progress: float | None = None) -> QIcon:
    """Return the tray icon for ``state``."""
    icon = QIcon()
    for size in (16, 22, 24, 32, 48, 64):
        icon.addPixmap(draw_pixmap(state, progress, size))
    return icon


def _draw_mark(painter: QPainter, state: Overall, area: QRectF) -> None:
    """Draw a white mark in the disc: a tick, pause bars, an exclamation mark or a dash."""
    pen = QPen(QColor("white"), max(1.5, area.width() * 0.14))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    x, y, w, h = area.x(), area.y(), area.width(), area.height()
    if state is Overall.FINISHED:
        painter.drawPolyline(
            [
                area.topLeft() + _point(w * 0.28, h * 0.52),
                area.topLeft() + _point(w * 0.44, h * 0.68),
                area.topLeft() + _point(w * 0.72, h * 0.36),
            ]
        )
    elif state is Overall.PAUSED:
        painter.drawLine(_point(x + w * 0.38, y + h * 0.3), _point(x + w * 0.38, y + h * 0.7))
        painter.drawLine(_point(x + w * 0.62, y + h * 0.3), _point(x + w * 0.62, y + h * 0.7))
    elif state is Overall.PROBLEM:
        painter.drawLine(_point(x + w / 2, y + h * 0.25), _point(x + w / 2, y + h * 0.56))
        painter.drawPoint(_point(x + w / 2, y + h * 0.74))
    elif state is Overall.OFFLINE:
        painter.drawLine(_point(x + w * 0.3, y + h / 2), _point(x + w * 0.7, y + h / 2))


def _point(x: float, y: float) -> QPointF:
    """Return a point."""
    return QPointF(x, y)
