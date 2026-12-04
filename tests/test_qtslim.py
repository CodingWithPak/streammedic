"""Leaving out unused Qt parts, on a staged folder of stand-in files."""

from buildtools import qtslim

KEPT = (
    "Qt6Core.dll",
    "Qt6Gui.dll",
    "Qt6Widgets.dll",
    "QtCore.pyd",
    "QtGui.pyd",
    "QtWidgets.pyd",
    "pyside6.abi3.dll",
    "plugins/platforms/qwindows.dll",
    "plugins/platforms/qoffscreen.dll",
    "plugins/imageformats/qico.dll",
)
LEFT_OUT = (
    "Qt6Quick.dll",
    "Qt6QmlModels.dll",
    "Qt6Pdf.dll",
    "Qt6Network.dll",
    "QtNetwork.pyd",
    "Qt6Svg.dll",
    "opengl32sw.dll",
    "Qt6VirtualKeyboard.dll",
    "plugins/tls/qschannelbackend.dll",
    "plugins/imageformats/qjpeg.dll",
    "plugins/imageformats/qpdf.dll",
    "plugins/platforms/qminimal.dll",
    "plugins/styles/qmodernwindowsstyle.dll",
    "translations/qtbase_de.qm",
)


def stage(tmp_path):
    folder = tmp_path / "PC Health Check"
    pyside = folder / qtslim.SUPPORT_FOLDER / qtslim.PYSIDE_FOLDER
    for name in KEPT + LEFT_OUT:
        path = pyside / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 10)
    return folder, pyside


def test_the_unused_parts_go_and_the_needed_ones_stay(tmp_path):
    folder, pyside = stage(tmp_path)
    removed = qtslim.slim(folder)
    for name in KEPT:
        assert (pyside / name).is_file(), name
    for name in LEFT_OUT:
        assert not (pyside / name).exists(), name
    assert "translations" in removed
    assert "Qt6Quick.dll" in removed


def test_a_part_that_is_not_there_is_no_error(tmp_path):
    folder, _pyside = stage(tmp_path)
    qtslim.slim(folder)
    assert qtslim.slim(folder) == []


def test_the_size_counts_every_file(tmp_path):
    folder, _pyside = stage(tmp_path)
    assert qtslim.folder_size(folder) == 10 * (len(KEPT) + len(LEFT_OUT))
