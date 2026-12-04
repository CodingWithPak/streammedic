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


def test_the_installer_picture_is_committed_and_matches_the_drawing():
    committed = QImage(str(logo.WIZARD_PATH))
    assert same_pixels(
        committed.convertToFormat(QImage.Format_RGB32),
        logo.wizard_picture(),
    )


def test_the_installer_picture_has_the_areas_shape_and_the_papers_colour():
    image = logo.wizard_picture()
    width, height = image.width(), image.height()
    # Inno Setup shows it in a 164:314 area; another shape is stretched.
    assert (width, height) == (534, 1022)
    assert abs(width / height - 164 / 314) < 0.001
    paper = QColor(theme.PAPER).rgb()
    corners = (
        (0, 0),
        (width - 1, 0),
        (0, height - 1),
        (width - 1, height - 1),
    )
    assert {image.pixel(x, y) for x, y in corners} == {paper}


def test_the_installer_picture_is_the_logo_centred_with_room_around_it():
    image = logo.wizard_picture()
    paper = QColor(theme.PAPER).rgb()
    marked = [
        (x, y)
        for y in range(image.height())
        for x in range(image.width())
        if image.pixel(x, y) != paper
    ]
    xs = [x for x, _y in marked]
    ys = [y for _x, y in marked]
    assert min(xs) > 40 and image.width() - 1 - max(xs) > 40
    assert min(ys) > 200 and image.height() - 1 - max(ys) > 200
    assert abs((min(xs) + max(xs)) / 2 - image.width() / 2) < 3
    assert abs((min(ys) + max(ys)) / 2 - image.height() / 2) < 8
