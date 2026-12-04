"""Command line: the window, or ``python -m streammedic --text``."""

from __future__ import annotations

import argparse
import sys
import threading
from collections.abc import Callable, Sequence
from typing import TextIO

from streammedic import children, containment, running, scan, textview
from streammedic.messages import SCAN_CANCELLED, USAGE

# The exit code when text or usage was asked for but there is nowhere to
# write it: the windowed built program started from a terminal without
# redirection has no standard output (Python sets it to None). Nothing is
# scanned and nothing is written.
NO_OUTPUT_EXIT = 3


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="streammedic", add_help=False)
    parser.add_argument("--help", "-h", action="store_true")
    parser.add_argument("--text", action="store_true")
    parser.add_argument("--show-identifying", action="store_true")
    parser.add_argument("--show-all", action="store_true")
    return parser


def open_window() -> int:
    """Open the window; PySide6 is loaded only here."""
    from streammedic.window.app import run_window

    return run_window()


def main(
    argv: Sequence[str] | None = None,
    out: TextIO | None = None,
    checks: Sequence[scan.Check] | None = None,
    window: Callable[[], int] | None = None,
) -> int:
    """Run the command line; return the exit code.

    With no option the window opens (``window`` stands in for it in
    tests). Text or usage with no output stream returns
    ``NO_OUTPUT_EXIT``.
    """
    if out is None:
        out = sys.stdout
    args = _parser().parse_args(argv)
    text_only = args.show_identifying or args.show_all
    wants_text = args.help or args.text or text_only
    if wants_text and out is None:
        return NO_OUTPUT_EXIT
    if args.help or (text_only and not args.text):
        out.write(USAGE + "\n")
        return 0
    if not args.text:
        return (window or open_window)()
    cancel = threading.Event()
    try:
        return textview.run(
            not args.show_identifying,
            out.write,
            checks=checks,
            cancel=cancel,
            show_all=args.show_all,
        )
    except KeyboardInterrupt:
        cancel.set()
        children.end_every_child(scan.RELEASE_SECONDS)
        out.write(SCAN_CANCELLED + "\n")
        return 130


def start(argv: Sequence[str] | None = None) -> int:
    """Start the program for real: window or text mode.

    First the program ties every child process to its own life (see
    ``containment``), so no PowerShell process can outlive it. If that
    cannot be set up, the program runs anyway and the waits in
    ``children`` remain the guard. Then it marks itself as running for
    the installer (see ``running``).
    """
    containment.tie_children_to_this_process()
    running.mark_running()
    return main(argv)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    sys.exit(start())
