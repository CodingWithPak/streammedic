"""Write ``THIRD-PARTY-NOTICES.txt`` and the licence texts it points to.

The list is made from what is actually in the built folder, not from
what is installed: a distribution is named when at least one of the
files it installed (a library, an extension module, or a Python module
packed into the program) is in the folder. So test and build tools,
which are installed but never bundled, are not named.

For each distribution the notices give its name, version and licence,
and its licence files are copied into ``licenses\\<name>``. A bundled
distribution without any licence file stops the build, naming it.

Beside the packages the notices cover three things that are not Python
distributions: Qt with PySide6 and Shiboken (the full LGPL 3 and GPL 3
texts, where the source is found, and that the Qt libraries are
separate files a user may replace), CPython itself (its own licence
file, which also carries the terms of the libraries it bundles), and
the PyInstaller bootloader inside the program file.
"""

from __future__ import annotations

import platform
import re
import shutil
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

NOTICES_NAME = "THIRD-PARTY-NOTICES.txt"
LICENSES_FOLDER = "licenses"
# The project's own licence, copied from the repository root into the
# program folder beside the notices: the MIT licence asks that its
# notice go with every copy.
PROJECT_LICENSE = "LICENSE"
LICENSE_MISSING = (
    "the project's LICENSE file is missing from the repository, so the"
    " program would ship without its own licence."
)
SUPPORT_FOLDER = "_internal"
# The licence texts kept in the repository, for Qt, PySide6 and Shiboken.
QT_LICENSE_TEXTS = (
    Path("packaging") / "licenses" / "LGPL-3.0.txt",
    Path("packaging") / "licenses" / "GPL-3.0.txt",
)
# Distributions whose files are Qt, PySide6 or Shiboken.
QT_FAMILY = re.compile(r"^(pyside6|shiboken6)", re.IGNORECASE)
QT_SOURCE = "https://download.qt.io/official_releases/qt/"
PYSIDE_SOURCE = "https://code.qt.io/cgit/pyside/pyside-setup.git/"
# The project's own distribution is not third-party.
OWN_DISTRIBUTION = "streammedic"
# The bootloader comes from this distribution.
BOOTLOADER_DISTRIBUTION = "pyinstaller"
PYTHON_LICENSE = "LICENSE.txt"
LICENSE_FILE = re.compile(r"^(licen[cs]e|copying|notice)", re.IGNORECASE)


class NoticeError(Exception):
    """The notices cannot be complete; the message says which part."""


@dataclass(frozen=True)
class Component:
    """One bundled distribution and its licence files."""

    name: str
    version: str
    licence: str
    files: tuple[Path, ...]


def normal_name(name: str) -> str:
    """A distribution name in the form packaging tools compare."""
    return re.sub(r"[-_.]+", "-", name).lower()


# --- what is in the folder ---------------------------------------------


def bundled_files(program_folder: Path) -> set[str]:
    """Every file under the support folder, as a lower-case posix path."""
    support = program_folder / SUPPORT_FOLDER
    return {
        path.relative_to(support).as_posix().lower()
        for path in support.rglob("*")
        if path.is_file()
    }


def packed_modules(program_file: Path) -> set[str]:
    """The Python modules packed into the program file, in lower case."""
    from PyInstaller.archive.readers import PKG_ITEM_PYZ, CArchiveReader

    package = CArchiveReader(str(program_file))
    names: set[str] = set()
    for name, entry in package.toc.items():
        if entry[-1] == PKG_ITEM_PYZ:
            toc = package.open_embedded_archive(name).toc
            names.update(module.lower() for module in toc)
    return names


def _module_of(record_path: str) -> str | None:
    """The module a recorded ``.py`` file defines, or None."""
    if not record_path.endswith(".py"):
        return None
    parts = record_path[: -len(".py")].split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _recorded(distribution: metadata.Distribution) -> set[str]:
    """The files a distribution installed, as lower-case posix paths."""
    return {f.as_posix().lower() for f in distribution.files or ()}


def _in_folder(path: str, files: set[str], modules: set[str]) -> bool:
    """True when an installed file is in the built folder."""
    module = _module_of(path)
    if module is not None:
        return module in modules
    return path in files


def bundled_distributions(
    distributions: Iterable[metadata.Distribution],
    files: set[str],
    modules: set[str],
) -> list[metadata.Distribution]:
    """The distributions with at least one file of their own in the folder.

    A file that several distributions installed (PySide6's
    ``__init__.py`` belongs to each of its add-on wheels) says nothing
    about which of them is bundled, so only a file with one owner counts.
    """
    unique: dict[str, metadata.Distribution] = {}
    for distribution in distributions:
        key = normal_name(distribution.metadata["Name"] or "")
        if key and key != OWN_DISTRIBUTION and key not in unique:
            unique[key] = distribution
    owners: dict[str, int] = {}
    recorded = {key: _recorded(d) for key, d in unique.items()}
    for paths in recorded.values():
        for path in paths:
            owners[path] = owners.get(path, 0) + 1
    return [
        unique[key]
        for key in sorted(unique)
        if any(
            owners[path] == 1 and _in_folder(path, files, modules)
            for path in recorded[key]
        )
    ]


# --- one distribution ---------------------------------------------------


def licence_of(distribution: metadata.Distribution) -> str:
    """The licence a distribution declares, in its own words."""
    data = distribution.metadata
    expression = data.get("License-Expression")
    if expression:
        return expression
    declared = (data.get("License") or "").strip()
    if declared and "\n" not in declared:
        return declared
    classifiers = [
        value.split("::")[-1].strip()
        for value in data.get_all("Classifier") or ()
        if value.startswith("License ::")
    ]
    return "; ".join(classifiers) or "see the licence files"


def licence_files(distribution: metadata.Distribution) -> tuple[Path, ...]:
    """The licence texts a distribution installed, as real paths."""
    found = []
    for recorded in distribution.files or ():
        parts = recorded.parts
        in_metadata = any(part.endswith(".dist-info") for part in parts)
        named = LICENSE_FILE.match(parts[-1]) is not None
        in_licenses = "licenses" in parts[:-1]
        if in_metadata and (named or in_licenses):
            found.append(Path(distribution.locate_file(recorded)))
    return tuple(sorted(found))


def component_of(distribution: metadata.Distribution) -> Component:
    """The notice entry for one distribution; raises NoticeError when it
    has no licence text."""
    name = distribution.metadata["Name"]
    files = tuple(
        path for path in licence_files(distribution) if path.is_file()
    )
    if not files:
        raise NoticeError(
            f"The bundled package {name} has no licence text, so the"
            " notices cannot be complete. Find its licence before"
            " shipping it."
        )
    return Component(
        name, distribution.version, licence_of(distribution), files
    )


def bundled_components(
    program_folder: Path,
    program_file: Path,
    distributions: Iterable[metadata.Distribution] | None = None,
) -> list[Component]:
    """The third-party distributions in the folder, sorted by name."""
    if distributions is None:
        distributions = metadata.distributions()
    chosen = bundled_distributions(
        distributions,
        bundled_files(program_folder),
        packed_modules(program_file),
    )
    return [component_of(distribution) for distribution in chosen]


# --- writing --------------------------------------------------------------


def _copy_into(folder: Path, sources: Iterable[Path]) -> list[str]:
    """Copy each source into ``folder``; return the names used."""
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    for source in sources:
        target = folder / source.name
        number = 2
        while target.exists():
            target = folder / f"{source.stem}-{number}{source.suffix}"
            number += 1
        shutil.copyfile(source, target)
        names.append(target.name)
    return names


def _python_licence() -> Path:
    path = Path(sys.base_prefix) / PYTHON_LICENSE
    if not path.is_file():
        raise NoticeError(
            "CPython's licence file was not found beside the Python that"
            " runs the build, so the notices cannot be complete."
        )
    return path


def _bootloader_component() -> Component:
    try:
        distribution = metadata.distribution(BOOTLOADER_DISTRIBUTION)
    except metadata.PackageNotFoundError as error:
        raise NoticeError(
            "PyInstaller's licence cannot be read, so the bootloader's"
            " terms are missing from the notices."
        ) from error
    return component_of(distribution)


def _qt_section(program_folder: Path, qt: list[Component]) -> list[str]:
    support = program_folder / SUPPORT_FOLDER
    libraries = sorted(
        path.relative_to(program_folder).as_posix().replace("/", "\\")
        for path in support.rglob("*")
        if path.is_file()
        and path.suffix.lower() in (".dll", ".pyd")
        and path.parent.name in ("PySide6", "shiboken6")
    )
    return [
        "Qt, PySide6 and Shiboken",
        "------------------------",
        "This program uses these packages and the Qt libraries they ship:",
        *(f"  {c.name} {c.version}" for c in qt),
        "under the GNU Lesser General Public License, version 3",
        f"({LICENSES_FOLDER}\\Qt\\LGPL-3.0.txt), which adds to the GNU",
        "General Public License, version 3",
        f"({LICENSES_FOLDER}\\Qt\\GPL-3.0.txt).",
        "",
        "The Qt, PySide6 and Shiboken libraries are separate files, listed",
        "below. You may replace them with your own builds of the same",
        "version; the program loads whatever files are in their place.",
        "",
        f"Source code of Qt: {QT_SOURCE}",
        f"Source code of PySide6 and Shiboken: {PYSIDE_SOURCE}",
        "",
        "The library files:",
        *(f"  {name}" for name in libraries),
        "",
    ]


def write_notices(
    root: Path,
    program_folder: Path,
    program_file: Path,
    display_name: str,
    version: str,
    distributions: Iterable[metadata.Distribution] | None = None,
) -> list[Component]:
    """Write the notices and licence texts into the program folder.

    ``root`` is the repository (for the Qt licence texts). Returns the
    bundled components; raises NoticeError when a text is missing.
    """
    project_licence = root / PROJECT_LICENSE
    if not project_licence.is_file():
        raise NoticeError(LICENSE_MISSING)
    components = bundled_components(
        program_folder, program_file, distributions
    )
    bootloader = _bootloader_component()
    python_licence = _python_licence()
    licences = program_folder / LICENSES_FOLDER
    qt = [c for c in components if QT_FAMILY.match(c.name)]

    lines = [
        f"{display_name} {version}: third-party software",
        "=" * 40,
        "",
        f"{display_name} is released under the MIT licence ({PROJECT_LICENSE}",
        "beside this file). It includes the software below, each under its",
        "own licence. The licence texts are in the",
        f"{LICENSES_FOLDER} folder beside this file.",
        "",
        "Packages",
        "--------",
    ]
    for component in components:
        names = _copy_into(licences / component.name, component.files)
        lines.append(
            f"{component.name} {component.version}"
            f" - licence: {component.licence}"
        )
        lines += [f"  {LICENSES_FOLDER}\\{component.name}\\{n}" for n in names]
    lines.append("")

    if qt:
        _copy_into(licences / "Qt", [root / text for text in QT_LICENSE_TEXTS])
        lines += _qt_section(program_folder, qt)

    _copy_into(licences / "Python", [python_licence])
    lines += [
        "Python",
        "------",
        f"Python {platform.python_version()} (CPython), under the Python",
        "Software Foundation License. Its licence file also gives the terms",
        "of the libraries CPython ships with (such as OpenSSL, libffi,",
        f"zlib and others): {LICENSES_FOLDER}\\Python\\{PYTHON_LICENSE}",
        "",
    ]

    names = _copy_into(licences / "PyInstaller", bootloader.files)
    lines += [
        "PyInstaller bootloader",
        "----------------------",
        f"The program file {display_name}.exe starts with the bootloader of",
        f"PyInstaller {bootloader.version}, distributed under the GNU General",
        "Public License, version 2, with an exception that allows its use in",
        "programs under any licence:",
        *(f"  {LICENSES_FOLDER}\\PyInstaller\\{name}" for name in names),
        "",
    ]
    shutil.copyfile(project_licence, program_folder / PROJECT_LICENSE)
    (program_folder / NOTICES_NAME).write_text(
        "\n".join(lines), encoding="utf-8"
    )
    return components
