"""One real build and compile, checked from the outside. Opt-in: slow.

Set ``PCHEALTH_RUN_INSTALLER_TEST=1`` to run it; it is skipped with a
reason when Inno Setup's compiler is not found. Everything goes into a
temporary folder. The installer is never run: its file properties, its
manifest and its checksum are read from the file.
"""

import ctypes
import hashlib
import os
import re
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
        not os.environ.get("PCHEALTH_RUN_INSTALLER_TEST"),
        reason="a real build and compile is slow;"
        " set PCHEALTH_RUN_INSTALLER_TEST to run it",
    ),
    pytest.mark.skipif(
        bi.find_compiler() is None,
        reason="Inno Setup's compiler (ISCC.exe) is not on this PC",
    ),
]

LIMIT = 1500
LOAD_LIBRARY_AS_DATAFILE = 0x2
RT_MANIFEST = 24
FIRST_RESOURCE = 1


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


def manifest(path: Path) -> str:
    """The file's embedded application manifest, read without running it."""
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
    kernel32.LoadResource.restype = wintypes.HANDLE
    kernel32.LoadResource.argtypes = [wintypes.HMODULE, wintypes.HANDLE]
    kernel32.LockResource.restype = ctypes.c_void_p
    kernel32.LockResource.argtypes = [wintypes.HANDLE]
    kernel32.SizeofResource.restype = wintypes.DWORD
    kernel32.SizeofResource.argtypes = [wintypes.HMODULE, wintypes.HANDLE]
    kernel32.FreeLibrary.argtypes = [wintypes.HMODULE]
    module = kernel32.LoadLibraryExW(str(path), None, LOAD_LIBRARY_AS_DATAFILE)
    assert module, ctypes.get_last_error()
    try:
        found = kernel32.FindResourceW(module, FIRST_RESOURCE, RT_MANIFEST)
        assert found, "the file has no manifest"
        size = kernel32.SizeofResource(module, found)
        data = kernel32.LockResource(kernel32.LoadResource(module, found))
        return ctypes.string_at(data, size).decode("utf-8")
    finally:
        kernel32.FreeLibrary(module)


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


def test_the_installer_asks_for_no_elevation(installer):
    """Windows prompts for no password before the installer starts.

    This does not prove the install stays unelevated: Inno Setup 6's
    loader is "asInvoker" even with ``PrivilegesRequired=admin`` and
    elevates by starting itself again. The script's line is held by
    ``test_installer_script.py``; the run itself is checked in Sandbox.
    """
    path, _printed = installer
    levels = re.findall(
        r'requestedExecutionLevel\s+level="(\w+)"', manifest(path)
    )
    assert levels == ["asInvoker"]
