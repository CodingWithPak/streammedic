"""The program's names and fixed identifiers, defined once.

The window, the build and (later) the installer read these values here;
no other file spells them out. The version is not here: it is typed
only in ``pyproject.toml``, and the build reads it there.
"""

# The name a person sees: window title, program file, Start menu entry.
DISPLAY_NAME = "PC Health Check"

# Windows groups taskbar buttons and picks their icon by this name. The
# window sets it for its own process; the installer's shortcuts carry the
# same value so a pinned shortcut and the running window are one button.
TASKBAR_ID = "PCHealthCheck.Window"

# The installer's fixed identifier (Inno Setup's AppId). Generated once
# and never changed: an installer with the same identifier upgrades the
# installed copy instead of adding a second one.
INSTALLER_ID = "{C65790B0-71C1-419D-BC64-4D500A83F234}"

# Held by the program from start to exit. The installer and uninstaller
# look for it to tell that the program is running. Letters, digits and
# dots only: Inno Setup separates mutex names with commas.
MUTEX_NAME = "PCHealthCheck.Running.C65790B0"
