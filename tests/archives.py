"""Make a small program file with PyInstaller's own archive writers.

The file is not a program that runs: it holds only the archive a real
build appends to its program file, with a packed Python archive inside
that holds the given modules. Enough for the scan and the notices to
read it the way they read a real build.
"""

from pathlib import Path


def make_program_file(path: Path, modules: dict[str, str]) -> Path:
    """Write ``path`` with ``modules`` (name to source) packed inside."""
    from PyInstaller.archive.writers import CArchiveWriter, ZlibArchiveWriter

    packed = path.with_name(path.stem + ".pyz")
    code = {
        name: compile(source, f"{name}.py", "exec")
        for name, source in modules.items()
    }
    entries = [(name, f"{name}.py", "PYMODULE") for name in modules]
    ZlibArchiveWriter(str(packed), entries, code)
    # "z" is the archive's own mark for a packed Python archive.
    CArchiveWriter(str(path), [("PYZ.pyz", str(packed), False, "z")], "py.dll")
    packed.unlink()
    return path
