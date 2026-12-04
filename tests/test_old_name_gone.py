"""The program's former names do not return to any text file.

The old spellings are built from pieces here so that this file does not
contain them itself.
"""

import re

from test_release_facts import ROOT, repository_files, text_of

_P = "p" + "c"
_H = "heal" + "th"
_C = "che" + "ck"
# The second earlier name ends in the last word of the owner's handle, so
# it is matched only when no letter comes before it: the handle itself
# stays allowed.
_K = "pa" + "k"
OLD_SPELLINGS = re.compile(
    rf"{_P}[ _-]?{_H}[ _-]?{_C}|{_P}{_H}" rf"|(?<![A-Za-z]){_K}[ _-]?{_C}",
    re.IGNORECASE,
)
# Files that may name the old form, each with its reason.
MAY_NAME_IT = {
    "tests/test_documentation_paths.py": "lists a file that was deleted",
}
# Pictures taken in Windows Sandbox are binary and show the old name
# until they are retaken; they are not read as text.


def test_no_text_file_spells_the_old_name():
    found = []
    for path in repository_files():
        relative = path.relative_to(ROOT).as_posix()
        if relative in MAY_NAME_IT:
            continue
        text = text_of(path)
        if text is None:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if OLD_SPELLINGS.search(line):
                found.append(f"{relative}:{number}")
    assert not found, found


def test_the_old_name_is_not_in_a_file_name():
    for path in repository_files():
        relative = path.relative_to(ROOT).as_posix()
        assert not OLD_SPELLINGS.search(relative), relative
