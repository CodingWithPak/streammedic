"""The logo, drawn by code so it can be rebuilt exactly.

Motif: an orange heartbeat line crossing a plain ink-outlined screen,
in the tool's Cutout look (paper, ink, one orange, square corners, no
gradient, no shadow, no glow). Nothing is downloaded or licensed.

Each size has its own small grid (``GRIDS``) instead of being a shrunk
copy of the largest one, so the 16 pixel image keeps a clear frame and
a thick line. The two smallest sizes drop the stand and are drawn
without smoothing, so every pixel is one of the three colours.

The installer's large picture is the 256 pixel logo, drawn larger,
centred on the paper colour (``wizard_picture``).

Run ``python -m streammedic.assets`` to write the icon, the two previews
and the installer picture again.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

from streammedic.window import theme

ASSET_DIR = Path(__file__).resolve().parent
ICON_PATH = ASSET_DIR / "streammedic.ico"
PREVIEW_PATH = ASSET_DIR / "logo-256.png"
ZOOM_PATH = ASSET_DIR / "logo-16-x8.png"
WIZARD_PATH = ASSET_DIR / "wizard-image.png"
SIZES = (16, 24, 32, 48, 64, 256)
ZOOM_FACTOR = 8
# Inno Setup 6.7 shows the large picture in a 164:314 area and advises at
# least 534x1022 pixels for the largest (250%) screens; it shrinks the
# file to fit smaller ones. The logo takes 1.5 times its 256 pixel grid.
WIZARD_SIZE = (534, 1022)
WIZARD_LOGO_SCALE = 1.5

# The heartbeat as (share of the frame width, share of the frame height
# above or below the middle). It starts and ends on the frame's edges,
# so the line crosses the screen from side to side.
BEAT = (
    (0.0, 0.0),
    (0.30, 0.0),
    (0.40, -0.25),
    (0.54, 0.25),
    (0.62, 0.0),
    (1.0, 0.0),
)


@dataclass(frozen=True)
class Grid:
    """One size's own measures, in whole pixels."""

    frame: tuple[int, int, int, int]  # left, top, width, height (outer)
    stroke: int  # the ink outline
    line: int  # the orange line
    stand: tuple[int, int, int, int] | None  # neck width/height, base w/h
    smooth: bool


GRIDS = {
    16: Grid((0, 1, 16, 14), 1, 2, None, False),
    24: Grid((0, 2, 24, 20), 2, 3, None, False),
    32: Grid((1, 3, 30, 20), 2, 3, (4, 4, 14, 2), True),
    48: Grid((2, 4, 44, 30), 3, 4, (5, 5, 20, 3), True),
    64: Grid((3, 5, 58, 40), 4, 6, (6, 7, 26, 4), True),
    256: Grid((12, 27, 232, 160), 14, 22, (24, 28, 104, 14), True),
}


def _beat_points(grid: Grid) -> QPolygonF:
    left, top, width, height = grid.frame
    # An odd line is centred on a pixel row, so its edges stay sharp.
    middle = top + height // 2 + (grid.line % 2) / 2
    return QPolygonF(
        [QPointF(left + width * x, middle + height * y) for x, y in BEAT]
    )


def _draw_stand(painter: QPainter, grid: Grid, size: int) -> None:
    left, top, width, height = grid.frame
    neck_w, neck_h, base_w, base_h = grid.stand
    centre = left + width // 2
    bottom = top + height
    ink = QColor(theme.INK)
    painter.fillRect(QRect(centre - neck_w // 2, bottom, neck_w, neck_h), ink)
    painter.fillRect(
        QRect(centre - base_w // 2, bottom + neck_h, base_w, base_h), ink
    )


def _paint(painter: QPainter, size: int) -> None:
    """Paint the logo of ``size``'s grid at the painter's origin."""
    grid = GRIDS[size]
    painter.setRenderHint(QPainter.Antialiasing, grid.smooth)
    left, top, width, height = grid.frame
    ink = QColor(theme.INK)
    painter.fillRect(QRect(left, top, width, height), ink)
    inner = QRect(
        left + grid.stroke,
        top + grid.stroke,
        width - 2 * grid.stroke,
        height - 2 * grid.stroke,
    )
    painter.fillRect(inner, QColor(theme.PAPER))
    if grid.stand is not None:
        _draw_stand(painter, grid, size)
    pen = QPen(QColor(theme.ORANGE), grid.line)
    pen.setJoinStyle(Qt.MiterJoin)
    pen.setCapStyle(Qt.FlatCap)
    pen.setMiterLimit(1.5)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawPolyline(_beat_points(grid))


def render(size: int) -> QImage:
    """Draw the logo at ``size`` pixels on that size's own grid."""
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    _paint(painter, size)
    painter.end()
    return image


def wizard_picture() -> QImage:
    """The installer's large picture: the logo, centred, on the paper."""
    width, height = WIZARD_SIZE
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(QColor(theme.PAPER))
    painter = QPainter(image)
    side = 256 * WIZARD_LOGO_SCALE
    painter.translate((width - side) / 2, (height - side) / 2)
    painter.scale(WIZARD_LOGO_SCALE, WIZARD_LOGO_SCALE)
    _paint(painter, 256)
    painter.end()
    return image


def enlarge(image: QImage, factor: int) -> QImage:
    """Return ``image`` scaled up with nearest neighbour, to judge pixels."""
    return image.scaled(
        image.width() * factor,
        image.height() * factor,
        Qt.IgnoreAspectRatio,
        Qt.FastTransformation,
    )


def _png(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def icon_bytes(sizes: tuple[int, ...] = SIZES) -> bytes:
    """Build the ``.ico`` file: one PNG image per size."""
    images = [_png(render(size)) for size in sizes]
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    table = b""
    for size, data in zip(sizes, images):
        table += struct.pack(
            "<BBBBHHII",
            size % 256,  # 0 means 256
            size % 256,
            0,
            0,
            1,
            32,
            len(data),
            offset,
        )
        offset += len(data)
    return head + table + b"".join(images)


def write_all(folder: Path) -> list[Path]:
    """Write the icon, both previews and the installer picture."""
    folder.mkdir(parents=True, exist_ok=True)
    icon = folder / ICON_PATH.name
    icon.write_bytes(icon_bytes())
    big = folder / PREVIEW_PATH.name
    render(256).save(str(big), "PNG")
    zoom = folder / ZOOM_PATH.name
    enlarge(render(16), ZOOM_FACTOR).save(str(zoom), "PNG")
    wizard = folder / WIZARD_PATH.name
    wizard_picture().save(str(wizard), "PNG")
    return [icon, big, zoom, wizard]
