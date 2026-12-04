"""The logo: one icon file with six sizes, rebuilt the same every time."""

import struct

import pytest
from streammedic.assets import logo
from streammedic.window import theme
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

SIZES = (16, 24, 32, 48, 64, 256)


def entries(data):
    """Return (width, height, bytes) for every image in an ICO file."""
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert (reserved, kind) == (0, 1)
    found = []
    for index in range(count):
        width, height, _c, _r, _p, _b, length, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + 16 * index
        )
        found.append(
            (width or 256, height or 256, data[offset : offset + length])
        )
    return found


def same_pixels(first, second):
    return first.size() == second.size() and first == second


def test_the_icon_file_is_committed_and_holds_the_six_sizes():
    found = entries(logo.ICON_PATH.read_bytes())
    assert tuple(width for width, _h, _d in found) == SIZES
    for width, height, data in found:
        assert width == height
        assert not QImage.fromData(data).isNull()


def test_each_size_is_drawn_not_scaled_so_images_differ_in_detail():
    small = logo.render(16)
    big_scaled = logo.render(256).scaled(16, 16)
    assert not same_pixels(small, big_scaled)


@pytest.mark.parametrize("size", SIZES)
def test_a_render_is_the_same_every_time(size):
    assert same_pixels(logo.render(size), logo.render(size))


@pytest.mark.parametrize("size", SIZES)
def test_a_render_has_the_right_size(size):
    image = logo.render(size)
    assert (image.width(), image.height()) == (size, size)


@pytest.mark.parametrize("size", (16, 24))
def test_the_small_sizes_use_only_the_three_colours(size):
    image = logo.render(size)
    allowed = {
        QColor(theme.PAPER).rgb(),
        QColor(theme.INK).rgb(),
        QColor(theme.ORANGE).rgb(),
        QColor(Qt.transparent).rgba(),
    }
    seen = {image.pixel(x, y) for x in range(size) for y in range(size)}
    assert seen <= allowed


def test_the_orange_line_is_in_every_size():
    orange = QColor(theme.ORANGE).rgb()
    for size in SIZES:
        image = logo.render(size)
        assert any(
            image.pixel(x, y) == orange
            for x in range(size)
            for y in range(size)
        )


def test_rerunning_the_script_gives_the_same_pixels(tmp_path):
    logo.write_all(tmp_path)
    again = entries((tmp_path / logo.ICON_PATH.name).read_bytes())
    committed = entries(logo.ICON_PATH.read_bytes())
    assert [w for w, _h, _d in again] == [w for w, _h, _d in committed]
    for (_w, _h, new), (_w2, _h2, old) in zip(again, committed):
        assert same_pixels(QImage.fromData(new), QImage.fromData(old))


def test_the_previews_are_committed_and_match_the_drawing():
    big = QImage(str(logo.PREVIEW_PATH))
    assert same_pixels(
        big.convertToFormat(QImage.Format_ARGB32), logo.render(256)
    )
    zoom = QImage(str(logo.ZOOM_PATH))
    expected = logo.enlarge(logo.render(16), logo.ZOOM_FACTOR)
    assert same_pixels(zoom.convertToFormat(QImage.Format_ARGB32), expected)
