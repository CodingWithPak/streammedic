"""The scan for the building user's home folder, on a staged folder.

Every test plants its marker after the folder is staged, under an
invented user whose name and home folder are passed to the scan. Paths
are built from pieces so no real home folder is written here.
"""

import zipfile

import pytest

from archives import make_program_file
from buildtools import homescan

BACK = chr(92)
USER = "Robin"
HOME = "C:" + BACK + "Users" + BACK + USER
OTHER_DRIVE_HOME = "D:" + BACK + "Profiles" + BACK + USER


@pytest.fixture
def staged(tmp_path):
    """A small clean folder shaped like a build: loose files, a packed
    library and a program file with a packed Python archive."""
    folder = tmp_path / "PC Health Check"
    support = folder / "_internal"
    support.mkdir(parents=True)
    (support / "python313.dll").write_bytes(b"MZ\0clean binary\0")
    with zipfile.ZipFile(support / "base_library.zip", "w") as library:
        library.writestr("os.py", "SEP = '/'\n")
    make_program_file(folder / "PC Health Check.exe", {"app": "X = 1\n"})
    return folder


def scan(folder, home=HOME):
    return homescan.scan_folder(folder, home, USER)


def test_a_clean_folder_has_no_findings(staged):
    assert scan(staged) == []


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16-le"])
@pytest.mark.parametrize("slash", [BACK, "/"])
def test_a_loose_file_with_the_home_path_is_named(staged, encoding, slash):
    text = f"built from {HOME.replace(BACK, slash)}{slash}project"
    (staged / "_internal" / "planted.txt").write_bytes(text.encode(encoding))
    assert scan(staged) == [homescan.Finding("_internal/planted.txt")]


def test_case_does_not_hide_the_path(staged):
    (staged / "notes.txt").write_text(HOME.upper())
    assert scan(staged) == [homescan.Finding("notes.txt")]


def test_users_and_the_name_is_found_on_any_drive(staged):
    # The home folder itself is elsewhere; "Users\<name>" still counts.
    (staged / "notes.txt").write_text("E:" + BACK + "Users" + BACK + USER)
    assert scan(staged, home=OTHER_DRIVE_HOME) == [
        homescan.Finding("notes.txt")
    ]


def test_a_bare_user_name_is_not_a_finding(staged):
    (staged / "notes.txt").write_text(f"Made by {USER} with care.")
    assert scan(staged) == []


def test_a_member_of_the_packed_library_is_named(staged):
    library = staged / "_internal" / "base_library.zip"
    # Compressed, as in a real build, so only the member holds the text.
    with zipfile.ZipFile(library, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("planted.txt", "built in " + HOME)
    assert scan(staged) == [
        homescan.Finding("_internal/base_library.zip", "planted.txt")
    ]


def test_a_module_in_the_packed_python_archive_is_named(staged):
    program = staged / "PC Health Check.exe"
    make_program_file(program, {"app": "X = 1\n", "planted": f"P = {HOME!r}"})
    assert scan(staged) == [
        homescan.Finding("PC Health Check.exe", "PYZ.pyz/planted")
    ]


def test_the_refusal_names_the_places_and_not_the_text(staged):
    (staged / "notes.txt").write_text(HOME)
    message = homescan.refusal(scan(staged))
    assert "notes.txt" in message
    assert "refused" in message
    assert USER not in message
    assert HOME not in message
