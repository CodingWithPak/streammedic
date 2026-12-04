"""The working mark: a pencil loop that draws itself while a scan runs.

One stroke is drawn round into a loop, holds a moment, fades and is
drawn again. The line is a little uneven, as a pencil's is. The loop
never turns or moves; it is only drawn. The mark moves only between
``start()`` and ``stop()``. If Windows is set to show no animations, the
finished loop is shown, still. The look follows Cutout's working mark;
this code is this project's own.
"""

from __future__ import annotations

import ctypes
import math
import sys
import time

from PySide6.QtCore import QPointF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from streammedic.window import theme

DRAWING = (120, 90)  # the drawing's own box, scaled to the widget
FRAME_MS = 40  # twenty-five pictures a second
SAMPLES = 96  # pieces of the stroke
PEN_PX = 4.0
SWELL, RIPPLE = 0.2, 0.08  # how the width wanders along the line
TAPER = 0.08  # the share at each end that narrows, as a pencil's does
TIP = 0.6  # the tip's width, as a share of the full width
DRAW_SECONDS, HOLD_SECONDS, FADE_SECONDS = 0.85, 0.3, 0.25
CYCLE_SECONDS = DRAW_SECONDS + HOLD_SECONDS + FADE_SECONDS
START_AT_SECONDS = 0.8  # begin near the end of a drawing: in view at once
SPI_GETCLIENTAREAANIMATION = 0x1042


def _loop_path() -> QPainterPath:
    """The loop: it goes round once and a little more, ends apart."""
    path = QPainterPath(QPointF(48, 14))
    path.cubicTo(80, 8, 106, 24, 104, 46)
    path.cubicTo(102, 68, 76, 80, 52, 77)
    path.cubicTo(26, 74, 12, 56, 17, 38)
    path.cubicTo(22, 22, 44, 19, 74, 23)
    return path


def _points() -> tuple[QPointF, ...]:
    path = _loop_path()
    return tuple(path.pointAtPercent(k / SAMPLES) for k in range(SAMPLES + 1))


def _widths() -> tuple[float, ...]:
    widths = []
    for k in range(SAMPLES + 1):
        along = k / SAMPLES
        sway = 1 + SWELL * math.sin(2 * math.pi * 1.7 * along + 0.6)
        sway += RIPPLE * math.sin(2 * math.pi * 5.3 * along)
        lift = min(1.0, along / TAPER, (1 - along) / TAPER)
        widths.append(PEN_PX * sway * (TIP + (1 - TIP) * lift))
    return tuple(widths)


POINTS = _points()
WIDTHS = _widths()


def stroke_at(elapsed: float | None):
    """Return (points, widths, opacity) ``elapsed`` seconds after start.

    ``None`` is the still mark: the whole loop at full strength.
    """
    if elapsed is None:
        return POINTS, WIDTHS, 1.0
    phase = (elapsed + START_AT_SECONDS) % CYCLE_SECONDS
    if phase < DRAW_SECONDS:
        share = 1 - (1 - phase / DRAW_SECONDS) ** 2  # quick, then slower
        count = max(2, round(share * len(POINTS)))
        return POINTS[:count], WIDTHS[:count], 1.0
    faded = (phase - DRAW_SECONDS - HOLD_SECONDS) / FADE_SECONDS
    return POINTS, WIDTHS, 1.0 - max(0.0, faded)


def paint_mark(painter: QPainter, width: int, height: int, elapsed):
    """Draw the mark ``elapsed`` seconds after start into the painter.

    The stroke is drawn whole on a layer first, then laid down at its
    opacity, so where its pieces join it is no darker as it fades.
    """
    points, widths, opacity = stroke_at(elapsed)
    if opacity <= 0 or len(points) < 2:
        return
    ratio = painter.device().devicePixelRatioF()
    layer = QImage(
        round(width * ratio),
        round(height * ratio),
        QImage.Format_ARGB32_Premultiplied,
    )
    layer.setDevicePixelRatio(ratio)
    layer.fill(Qt.transparent)
    pencil = QPainter(layer)
    pencil.setRenderHint(QPainter.Antialiasing)
    pencil.scale(width / DRAWING[0], height / DRAWING[1])
    colour = QColor(theme.ORANGE)
    for k in range(1, len(points)):
        pen = QPen(colour, (widths[k - 1] + widths[k]) / 2)
        pen.setCapStyle(Qt.RoundCap)
        pencil.setPen(pen)
        pencil.drawLine(points[k - 1], points[k])
    pencil.end()
    painter.save()
    painter.setOpacity(opacity)
    painter.drawImage(0, 0, layer)
    painter.restore()


def motion_allowed() -> bool:
    """Return False when Windows is set to show no animations."""
    if sys.platform != "win32":
        return True
    allowed = ctypes.c_bool(True)
    try:
        ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(allowed), 0
        )
    except OSError:
        return True
    return bool(allowed.value)


class WorkingMark(QWidget):
    """Draws the pencil loop while a scan runs, and nothing otherwise."""

    def __init__(self, parent=None):
        """Start stopped and hidden; ``start()`` shows it."""
        super().__init__(parent)
        self._timer = QTimer(self, interval=FRAME_MS)
        self._timer.timeout.connect(self.update)
        self._started: float | None = None
        self._still = False
        self.setFixedSize(self.sizeHint())
        self.setAccessibleName("Working")
        self.hide()

    def sizeHint(self) -> QSize:
        """A small mark, 60 percent of the drawing's size."""
        return QSize(round(DRAWING[0] * 0.6), round(DRAWING[1] * 0.6))

    def start(self) -> None:
        """Show the mark and set it moving (still, if motion is off)."""
        if self._started is not None:
            return
        self._started = time.monotonic()
        self._still = not motion_allowed()
        if not self._still:
            self._timer.start()
        self.show()
        self.update()

    def stop(self) -> None:
        """Stop the timer and hide the mark."""
        self._timer.stop()
        self._started = None
        self.hide()

    def is_moving(self) -> bool:
        """True while the mark's timer runs."""
        return self._timer.isActive()

    def is_still(self) -> bool:
        """True while the mark is shown but drawn still."""
        return self._started is not None and self._still

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Draw the stroke as it stands now (the whole loop, if still)."""
        if self._started is None:
            return
        elapsed = None if self._still else time.monotonic() - self._started
        painter = QPainter(self)
        paint_mark(painter, self.width(), self.height(), elapsed)
        painter.end()
