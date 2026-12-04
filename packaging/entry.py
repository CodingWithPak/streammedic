"""Entry point of the built program: the same start as the interpreter.

``python -I -m streammedic`` runs ``streammedic.start``; the built program runs
exactly that, so the window, the job object that ends child processes
and the taskbar identifier are the same. This file is read by
PyInstaller only; it is not part of the installed package.
"""

import sys

from streammedic.__main__ import start

if __name__ == "__main__":
    sys.exit(start())
