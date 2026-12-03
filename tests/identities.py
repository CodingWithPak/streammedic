"""Invented values and path builders for the tests.

Windows paths are built from pieces at run time, so no file holds a
literal home-folder path.
"""

BACK = "\\"


def win(*parts):
    """A Windows path with back slashes: win("C:", "Users", "sam")."""
    return BACK.join(parts)


def fwd(*parts):
    """The same path with forward slashes."""
    return "/".join(parts)


def unc(*parts):
    """A network path: two back slashes, then the parts joined by one."""
    return BACK * 2 + win(*parts)


# An invented home folder, for user "sam" on PC "EXAMPLE-PC".
HOME = win("C:", "Users", "samsm")

# Every invented value that must never be shown with hiding on.
SAM_VALUES = ("sam", "samsm", "SAMSM~1", "EXAMPLE-PC")
