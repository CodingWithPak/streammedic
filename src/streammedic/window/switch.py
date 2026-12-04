"""The stream-safe switch: a square box and a plain label."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

from streammedic.window import theme

BOX_PX = 16
GAP_PX = 10
PAD_PX = 5


class Switch(QAbstractButton):
    """A checkable control: ink square with a tick when it is on."""

    def __init__(self, text: str, parent=None):
        """Make a switch with this label."""
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt's name
        """Room for the box, the gap and the label."""
        text = QFontMetrics(self.font()).horizontalAdvance(self.text())
        return QSize(
            2 * PAD_PX + BOX_PX + GAP_PX + text + 2,
            BOX_PX + 2 * PAD_PX + 6,
        )

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Draw the box, its tick, the label and the focus ring."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        middle = self.height() / 2
        box = QRectF(PAD_PX, middle - BOX_PX / 2, BOX_PX, BOX_PX)
        ink = QColor(theme.INK)
        if self.isChecked():
            painter.fillRect(box, ink)
            tick = QPen(QColor(theme.PAPER), 2)
            tick.setCapStyle(Qt.SquareCap)
            painter.setPen(tick)
            painter.drawPolyline(
                [
                    QPointF(box.left() + 3.5, middle + 0.5),
                    QPointF(box.left() + 6.8, middle + 3.6),
                    QPointF(box.right() - 3.2, middle - 3.4),
                ]
            )
        else:
            painter.setPen(QPen(ink, 1.5))
            painter.drawRect(box.adjusted(0.75, 0.75, -0.75, -0.75))
        font = self.font()
        font.setUnderline(self.underMouse())
        painter.setFont(font)
        painter.setPen(ink)
        left = PAD_PX + BOX_PX + GAP_PX
        painter.drawText(
            QRectF(left, 0, self.width() - left, self.height()),
            int(Qt.AlignVCenter | Qt.AlignLeft),
            self.text(),
        )
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.ORANGE), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(QRectF(1, 1, self.width() - 2, self.height() - 2))
        painter.end()
