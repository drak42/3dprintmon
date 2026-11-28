"""Draw a sample part thumbnail for the README pictures (a neutral bracket, not a real model)."""

from PySide6.QtCore import QBuffer, QIODevice, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap, QPolygonF


def sample_thumbnail(size: int = 300) -> bytes:
    """Return a PNG of a simple L-shaped bracket, drawn like a slicer preview."""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor("#2b2f36"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 300

    def face(points: list[tuple[float, float]], colour: str) -> None:
        painter.setBrush(QColor(colour))
        painter.setPen(QColor("#1d2025"))
        painter.drawPolygon(QPolygonF([QPointF(x * s, y * s) for x, y in points]))

    # base plate
    face([(50, 190), (150, 240), (260, 185), (160, 135)], "#f0a35e")
    face([(50, 190), (150, 240), (150, 262), (50, 212)], "#c4732f")
    face([(150, 240), (260, 185), (260, 207), (150, 262)], "#a95f24")
    # upright
    face([(50, 190), (50, 80), (80, 65), (80, 175)], "#c4732f")
    face([(80, 65), (190, 120), (190, 230)], "#00000000")
    face([(80, 175), (80, 65), (190, 120), (190, 200)], "#f0a35e")
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#2b2f36"))
    painter.drawEllipse(QPointF(135 * s, 140 * s), 13 * s, 16 * s)  # a screw hole
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(buffer.data().data())
