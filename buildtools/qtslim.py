"""Leave out the parts of Qt the program does not use.

PyInstaller collects Qt's plugins for every Qt module the program
imports, and the libraries those plugins need. Many of them pull in
large Qt modules this program never touches (Quick, QML, PDF, Network,
SVG, OpenGL, the virtual keyboard). The program draws plain widgets,
loads its icon from an ``.ico`` file, and runs on the Windows platform
plugin (or the offscreen one, which the tests use).

Each entry below is one part left out, with the files that make it up,
relative to the program's ``PySide6`` folder. Patterns that match
nothing are ignored, so a newer PySide6 that drops a file does not stop
the build. The opt-in build test starts the slim program and sees the
four checks run, which shows nothing it needs was removed.
"""

from __future__ import annotations

import shutil
from pathlib import Path

# Where PyInstaller puts the program's support files, and PySide6 in it.
SUPPORT_FOLDER = "_internal"
PYSIDE_FOLDER = "PySide6"

LEFT_OUT: dict[str, tuple[str, ...]] = {
    "Qt Quick": ("Qt6Quick*.dll",),
    "Qt QML": ("Qt6Qml*.dll",),
    "Qt PDF": ("Qt6Pdf*.dll", "plugins/imageformats/qpdf.dll"),
    "Qt Network": (
        "Qt6Network.dll",
        "QtNetwork.pyd",
        "plugins/tls",
        "plugins/networkinformation",
        # The touch-input plugin reads TUIO over the network.
        "plugins/generic",
    ),
    "Qt SVG": (
        "Qt6Svg*.dll",
        "plugins/iconengines",
        "plugins/imageformats/qsvg.dll",
    ),
    "Qt OpenGL and its software renderer": (
        "Qt6OpenGL*.dll",
        "opengl32sw.dll",
    ),
    "Qt Virtual Keyboard": (
        "Qt6VirtualKeyboard*.dll",
        "plugins/platforminputcontexts",
    ),
    "Image formats other than ICO and PNG": tuple(
        f"plugins/imageformats/q{name}.dll"
        for name in ("gif", "icns", "jpeg", "tga", "tiff", "wbmp", "webp")
    ),
    "Platform plugins other than Windows and offscreen": (
        "plugins/platforms/qdirect2d.dll",
        "plugins/platforms/qminimal.dll",
    ),
    # The window sets the Fusion style, which is built into Qt Widgets.
    "The Windows 11 style plugin": ("plugins/styles",),
    # The program is in English and shows no Qt dialog.
    "Qt's translations": ("translations",),
}


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def slim(program_folder: Path) -> list[str]:
    """Remove the parts in ``LEFT_OUT`` from a built program folder.

    Returns the removed paths, relative to the ``PySide6`` folder and
    sorted, so the build can report what it left out.
    """
    pyside = program_folder / SUPPORT_FOLDER / PYSIDE_FOLDER
    removed = []
    for patterns in LEFT_OUT.values():
        for pattern in patterns:
            for path in sorted(pyside.glob(pattern)):
                removed.append(path.relative_to(pyside).as_posix())
                _remove(path)
    return sorted(removed)


def folder_size(folder: Path) -> int:
    """The total size of the files under ``folder``, in bytes."""
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
