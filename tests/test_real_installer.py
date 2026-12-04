"""One real build and compile, checked from the outside. Opt-in: slow.

Set ``STREAMMEDIC_RUN_INSTALLER_TEST=1`` to run it; it is skipped with a
reason when Inno Setup's compiler is not found. Everything goes into a
temporary folder. The installer is never run: its file properties, its
icon, its manifest and its checksum are read from the file.
"""

import ctypes
import hashlib
import os
import re
import struct
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

import pytest

import build_installer as bi
from test_real_build import file_version
from test_start_route import ROOT, clean_env

pytestmark = [
    pytest.mark.skipif(
        not os.environ.get("STREAMMEDIC_RUN_INSTALLER_TEST"),
        reason="a real build and compile is slow;"
        " set STREAMMEDIC_RUN_INSTALLER_TEST to run it",
    ),
    pytest.mark.skipif(
        bi.find_compiler() is None,
        reason="Inno Setup's compiler (ISCC.exe) is not on this PC",
    ),
]

LIMIT = 1500
LOAD_LIBRARY_AS_DATAFILE = 0x2
RT_ICON = 3
RT_MANIFEST = 24
# Called once per resource name: module, kind, name, extra value.
ENUM_NAMES = ctypes.WINFUNCTYPE(
    wintypes.BOOL,
    wintypes.HMODULE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
)


@pytest.fixture(scope="module")
def installer(tmp_path_factory):
    """Run the one command into a temporary folder; return the installer."""
    base = tmp_path_factory.mktemp("installer")
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "build_installer.py"),
            "--dist",
            str(base / "out"),
            "--work",
            str(base / "work"),
        ],
        cwd=ROOT,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=LIMIT,
    )
    assert done.returncode == 0, done.stdout[-1500:] + done.stderr[-1500:]
    print("\n" + "\n".join(done.stdout.strip().splitlines()[-3:]))
    facts = bi.read_installer_facts(ROOT)
    found = bi.installer_folder(base / "out") / bi.installer_name(
        facts.release
    )
    return found, done.stdout


def string_value(path: Path, name: str) -> str | None:
    """One string from the file's version information, None if absent.

    The string table is named by the file's own first translation
    (language and code page), which differs between tools.
    """
    version = ctypes.WinDLL("version")
    size = version.GetFileVersionInfoSizeW(str(path), None)
    assert size, "the file has no version resource"
    data = ctypes.create_string_buffer(size)
    assert version.GetFileVersionInfoW(str(path), 0, size, data)
    pointer = ctypes.c_void_p()
    length = wintypes.UINT()
    assert version.VerQueryValueW(
        data,
        "\\VarFileInfo\\Translation",
        ctypes.byref(pointer),
        ctypes.byref(length),
    ), "the file has no translation table"
    language, code_page = (wintypes.WORD * 2).from_address(pointer.value)
    key = f"\\StringFileInfo\\{language:04X}{code_page:04X}\\{name}"
    if not version.VerQueryValueW(
        data, key, ctypes.byref(pointer), ctypes.byref(length)
    ):
        return None
    if length.value == 0:
        return ""
    # Inno Setup writes each value into a fixed-width field padded with
    # spaces; Explorer shows it without them.
    return ctypes.wstring_at(pointer.value, length.value).rstrip("\0 ")


def _kernel32():
    """kernel32 with the argument types the resource readers need."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LoadLibraryExW.restype = wintypes.HMODULE
    kernel32.LoadLibraryExW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.HANDLE,
        wintypes.DWORD,
    ]
    kernel32.FindResourceW.restype = wintypes.HANDLE
    kernel32.FindResourceW.argtypes = [
        wintypes.HMODULE,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    kernel32.EnumResourceNamesW.argtypes = [
        wintypes.HMODULE,
        ctypes.c_void_p,
        ENUM_NAMES,
        ctypes.c_void_p,
    ]
    kernel32.LoadResource.restype = wintypes.HANDLE
    kernel32.LoadResource.argtypes = [wintypes.HMODULE, wintypes.HANDLE]
    kernel32.LockResource.restype = ctypes.c_void_p
    kernel32.LockResource.argtypes = [wintypes.HANDLE]
    kernel32.SizeofResource.restype = wintypes.DWORD
    kernel32.SizeofResource.argtypes = [wintypes.HMODULE, wintypes.HANDLE]
    kernel32.FreeLibrary.argtypes = [wintypes.HMODULE]
    return kernel32


def resources(path: Path, kind: int) -> list[bytes]:
    """Every resource of one kind in the file, read without running it."""
    kernel32 = _kernel32()
    module = kernel32.LoadLibraryExW(str(path), None, LOAD_LIBRARY_AS_DATAFILE)
    assert module, ctypes.get_last_error()
    found: list[bytes] = []

    def each(handle, _kind, name, _param):
        located = kernel32.FindResourceW(handle, name, kind)
        size = kernel32.SizeofResource(handle, located)
        data = kernel32.LockResource(kernel32.LoadResource(handle, located))
        found.append(ctypes.string_at(data, size))
        return True

    try:
        kernel32.EnumResourceNamesW(module, kind, ENUM_NAMES(each), None)
    finally:
        kernel32.FreeLibrary(module)
    return found


def manifest(path: Path) -> str:
    """The file's embedded application manifest."""
    (only,) = resources(path, RT_MANIFEST)
    return only.decode("utf-8")


def ico_images(path: Path) -> list[bytes]:
    """The images inside an .ico file, as Windows stores them in a program.

    An .ico file is a six-byte header, a 16-byte entry per image (its
    size in bytes at offset 8, its start at offset 12), then the images.
    """
    data = path.read_bytes()
    _reserved, _kind, count = struct.unpack_from("<HHH", data, 0)
    images = []
    for index in range(count):
        size, start = struct.unpack_from("<II", data, 6 + 16 * index + 8)
        images.append(data[start : start + size])
    return images


def test_the_installer_is_made_with_its_checksum(installer):
    path, printed = installer
    assert path.is_file()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    checksum = path.with_name(path.name + ".sha256")
    assert checksum.read_text(encoding="ascii") == f"{digest}  {path.name}\n"
    assert f"SHA-256: {digest}" in printed
    names = sorted(p.name for p in path.parent.iterdir())
    assert names == [path.name, checksum.name]


def test_the_file_properties_carry_version_and_name_only(installer):
    path, _printed = installer
    facts = bi.read_installer_facts(ROOT).release
    assert file_version(path) == facts.windows_version
    assert string_value(path, "ProductName") == facts.display_name
    assert string_value(path, "ProductVersion") == facts.version
    for name in ("CompanyName", "LegalCopyright", "LegalTrademarks"):
        assert string_value(path, name) in ("", None), name


def test_the_setup_file_carries_the_programs_icon(installer):
    """Each image of the program's .ico is an icon image in the file.

    Inno Setup replaces its own icon with the given one, so finding every
    image of the program's icon, byte for byte, shows which icon Explorer
    and the downloaded file display.
    """
    path, _printed = installer
    wanted = ico_images(ROOT / bi.SETUP_ICON)
    stored = resources(path, RT_ICON)
    assert wanted
    for index, image in enumerate(wanted):
        assert image in stored, f"icon image {index} is not in the file"


def test_the_compiled_manifest_is_as_invoker(installer):
    """The setup file's manifest asks Windows for no elevation.

    This is all it proves. Inno Setup 6's loader is "asInvoker" even with
    ``PrivilegesRequired=admin`` and then elevates by starting itself
    again, so the promise "no administrator rights" is guarded by the
    script's ``PrivilegesRequired=lowest`` line
    (``test_installer_script.py``) and by the run in Sandbox.
    """
    path, _printed = installer
    levels = re.findall(
        r'requestedExecutionLevel\s+level="(\w+)"', manifest(path)
    )
    assert levels == ["asInvoker"]
