"""The light: three lamps in a plain housing, drawn in pencil and ink.

The housing and the lamps are outlines in ink, drawn twice with a
slightly different wobble, as a hand would. The lit lamp is filled with
one flat colour; the others stay empty paper. No gradient, no glow. With
no lamp lit (nothing could be checked) all three are empty.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from streammedic.model import Light
from streammedic.window import theme

SCALE = 1.25  # the light is the star: drawn a quarter larger
HOUSING = (1.5, 2.0, 44.0, 116.0)  # left, top, width, height
LAMP_RADIUS = 14.0
LAMP_X = 23.5
LAMP_Y = (24.0, 60.0, 96.0)  # top to bottom: red, amber, green
LAMPS = (
    (Light.RED, theme.LAMP_RED),
    (Light.YELLOW, theme.LAMP_AMBER),
    (Light.GREEN, theme.LAMP_GREEN),
)
PASSES = ((1.8, 0.0, QColor(theme.INK)), (1.0, 2.1, QColor(theme.QUIET)))


def _wobble(angle: float, phase: float, size: float) -> float:
    return size * (
        math.sin(3 * angle + phase) * 0.55 + 0.45 * math.sin(5 * angle - phase)
    )


def circle_points(cx: float, cy: float, radius: float, phase: float):
    """A slightly uneven circle, as a closed list of points."""
    points = []
    for step in range(49):
        angle = 2 * math.pi * step / 48
        r = radius + _wobble(angle, phase, 0.7)
        points.append(
            QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle))
        )
    return points


def housing_points(phase: float):
    """The housing's outline: four slightly bowed sides, closed."""
    left, top, width, height = HOUSING
    corners = [
        (left, top),
        (left + width, top),
        (left + width, top + height),
        (left, top + height),
        (left, top),
    ]
    points = []
    for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
        for step in range(12):
            t = step / 12
            bow = _wobble(t * 2 * math.pi, phase, 0.8)
            dx, dy = x1 - x0, y1 - y0
            length = math.hypot(dx, dy) or 1.0
            points.append(
                QPointF(
                    x0 + dx * t - dy / length * bow,
                    y0 + dy * t + dx / length * bow,
                )
            )
    points.append(QPointF(left, top))
    return points


class VerdictLight(QWidget):
    """Shows the report's light; ``None`` shows no lamp lit."""

    def __init__(self, parent=None):
        """Start with no lamp lit."""
        super().__init__(parent)
        self._lit: Light | None = None
        self.setFixedSize(QSize(theme.SLOT_WIDTH, round(120 * SCALE)))

    def set_light(self, light: Light | None) -> None:
        """Light one lamp, or none."""
        self._lit = light
        self.update()

    def lit(self) -> Light | None:
        """The lamp that is lit now."""
        return self._lit

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Draw the housing, the lamps and the lit lamp's fill."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(SCALE, SCALE)
        for (light, colour), cy in zip(LAMPS, LAMP_Y):
            if light is self._lit:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(colour))
                painter.drawPolygon(
                    QPolygonF(circle_points(LAMP_X, cy, LAMP_RADIUS, 0.0))
                )
        painter.setBrush(Qt.NoBrush)
        for width, phase, ink in PASSES:
            pen = QPen(ink, width)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.drawPolyline(QPolygonF(housing_points(phase)))
            for cy in LAMP_Y:
                painter.drawPolyline(
                    QPolygonF(circle_points(LAMP_X, cy, LAMP_RADIUS, phase))
                )
        painter.end()
