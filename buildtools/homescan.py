"""Refuse a built folder that names the building user's home folder.

Build tools can copy the path they ran from into the files they write.
On a developer's PC that path holds the user's name, which must never
reach a published program. This module reads every file of a built
folder, and every member of the archives inside it (``base_library.zip``
and any other zip file, the program file's packed archive and the
Python archive packed inside that), and reports each place that holds:

- the home folder's path, with either kind of slash, and
- ``Users`` followed by a slash and the user's name, with either slash,

each as plain text (UTF-8) and as UTF-16, ignoring the case of A to Z.
A bare user name is not searched for: a short name would match by
accident. A finding names the file and the member, never the text that
matched, so the report itself does not repeat what it guards.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

# A PyInstaller program file ends with its own archive, found by this
# mark; files without it are only read as they are.
PROGRAM_SUFFIX = ".exe"
ZIP_SUFFIXES = (".zip",)
SLASHES = ("\\", "/")
ENCODINGS = ("utf-8", "utf-16-le")


@dataclass(frozen=True)
class Finding:
    """One place that holds a marker: a file, and a member inside it."""

    file: str
    member: str | None = None

    def describe(self) -> str:
        """The place in words, without the matched text."""
        if self.member is None:
            return self.file
        return f"{self.file} (member {self.member})"


def markers(home: str, user: str) -> list[bytes]:
    """The byte patterns to look for, already in lower case.

    ``home`` is the home folder's path and ``user`` the user's name.
    """
    texts = set()
    for slash in SLASHES:
        texts.add(home.replace("\\", slash).replace("/", slash))
        texts.add(f"Users{slash}{user}")
    found = set()
    for text in texts:
        for encoding in ENCODINGS:
            found.add(text.encode(encoding).lower())
    return sorted(found)


def holds_marker(data: bytes, patterns: list[bytes]) -> bool:
    """True when any pattern occurs in ``data``, A to Z in any case."""
    lowered = data.lower()
    return any(pattern in lowered for pattern in patterns)


def _zip_members(path: Path):
    """Yield (member name, bytes) for each file in a zip archive."""
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if not info.is_dir():
                yield info.filename, archive.read(info)


def _program_members(path: Path):
    """Yield (member name, bytes) for a PyInstaller program's archives.

    That is each entry of the archive appended to the program file and,
    for the packed Python archive among them, each module inside it.
    A program file without such an archive yields nothing.
    """
    from PyInstaller.archive.readers import (
        PKG_ITEM_PYZ,
        ArchiveReadError,
        CArchiveReader,
    )

    try:
        package = CArchiveReader(str(path))
    except ArchiveReadError:
        return
    for name, entry in package.toc.items():
        yield name, package.extract(name)
        if entry[-1] == PKG_ITEM_PYZ:
            modules = package.open_embedded_archive(name)
            for module in modules.toc:
                data = modules.extract(module, raw=True)
                yield f"{name}/{module}", data or b""


def _members(path: Path):
    """The packed members of ``path`` that the scan reads, if any."""
    suffix = path.suffix.lower()
    if suffix in ZIP_SUFFIXES:
        return _zip_members(path)
    if suffix == PROGRAM_SUFFIX:
        return _program_members(path)
    return iter(())


def scan_folder(folder: Path, home: str, user: str) -> list[Finding]:
    """Every file and member under ``folder`` that holds a marker.

    ``home`` and ``user`` describe the building user (see ``markers``).
    Files are reported by their path relative to ``folder``, sorted.
    """
    patterns = markers(home, user)
    findings = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        relative = path.relative_to(folder).as_posix()
        if holds_marker(path.read_bytes(), patterns):
            findings.append(Finding(relative))
        for member, data in _members(path):
            if holds_marker(data, patterns):
                findings.append(Finding(relative, member))
    return findings


def refusal(findings: list[Finding]) -> str:
    """The sentence the build prints when the scan found anything."""
    places = "\n".join(f"  {finding.describe()}" for finding in findings)
    return (
        "The built program is refused: these files hold the building"
        " user's home-folder path, which must not be shipped (the text"
        f" itself is not shown):\n{places}"
    )
