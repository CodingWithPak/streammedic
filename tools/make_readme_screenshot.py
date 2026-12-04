r"""Make the README pictures of the window from invented records.

The records below belong to a made-up home PC. They go through the
program's real rules and its real window, and the window is grabbed
twice into ``docs/images``: once with "Hide personal details" on (how
the window opens) and once with it off. Nothing is scanned: no
PowerShell is started and nothing is read from this PC.

Run it again whenever the window changes:

    .venv\Scripts\python tools\make_readme_screenshot.py
"""

from __future__ import annotations

import hashlib
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from streammedic import scan
from streammedic.powershell import PsResult

IMAGES = Path(__file__).resolve().parent.parent / "docs" / "images"
# File name, whether "Hide personal details" is on in that picture, and
# part of the title of the one finding that is open in it.
PICTURES = (
    ("window-hidden.png", True, "Drive C: is almost full"),
    ("window-names-shown.png", False, "Northwind Sync Service"),
)
PICTURE_SIZE = (900, 1100)
SETTLE_SECONDS = 5.0

CRASHING_PROGRAM = "garage-racer.exe"
FREEZING_PROGRAM = "pixel-forge.exe"
SERVICE = "Northwind Sync Service"
WEBCAM = "Contoso HD Webcam"
DRIVE_GIB = 1024**3
# When the invented scan was taken. The default view leaves out findings
# from more than seven days before it, so every invented event that a
# finding's date comes from lies inside that week.
SCAN_TIME = datetime(2026, 11, 20, 21, 0, tzinfo=timezone.utc)


def _stamp(day: int, hour: int, minute: int = 0) -> str:
    return f"2026-11-{day:02d}T{hour:02d}:{minute:02d}:00.0000000+00:00"


def _digest(text: str) -> str:
    """The digest the collectors make of a whole name, A to Z folded."""
    folded = "".join(c.lower() if "A" <= c <= "Z" else c for c in text)
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()


def _program_event(event_id: int, provider: str, name: str, day, hour):
    return {
        "time": _stamp(day, hour),
        "log": "Application",
        "id": event_id,
        "provider": provider,
        "message": "",
        "app": name,
        "app_len": len(name),
        "app_id": _digest(name),
    }


def _shutdown_event(day: int, hour: int) -> dict:
    return {
        "time": _stamp(day, hour),
        "log": "System",
        "id": 41,
        "provider": "Microsoft-Windows-Kernel-Power",
        "message": "",
    }


def _service_failure(day: int, hour: int) -> dict:
    props = [SERVICE, "2"]
    return {
        "time": _stamp(day, hour),
        "id": 7031,
        "props": props,
        "lens": [len(p) for p in props],
        "ids": [_digest(p) for p in props],
        "message": f"The {SERVICE} service terminated unexpectedly.",
    }


def crash_records() -> list[dict]:
    crashes = [
        _program_event(1000, "Application Error", CRASHING_PROGRAM, d, 20)
        for d in (3, 5, 8, 12, 15, 19)
    ]
    hangs = [
        _program_event(1002, "Application Hang", FREEZING_PROGRAM, d, 14)
        for d in (6, 9, 13, 16, 20)
    ]
    return crashes + hangs + [_shutdown_event(17, 23)]


def service_records() -> list[dict]:
    # Nine failures from Nov 10 to Nov 18: the latest is inside the week
    # before the scan, so the default view shows the finding.
    return [_service_failure(day, 9) for day in range(10, 19)]


def device_records() -> list[dict]:
    return [
        {
            "class": "Camera",
            "name": WEBCAM,
            "status": "Error",
            "problem": None,
            "bus": "USB",
            "code": 43,
        }
    ]


def disk_memory_records() -> list[dict]:
    return [
        {
            "kind": "disk",
            "name": "Fabrikam 1TB SSD",
            "health": "Healthy",
            "operational": "OK",
        },
        {
            "kind": "volume",
            "letter": "C",
            "size": 500 * DRIVE_GIB,
            "free": 18 * DRIVE_GIB,
        },
        {"kind": "memory", "total_kb": 16_000_000, "free_kb": 7_000_000},
    ]


def invented_answers() -> tuple[PsResult, ...]:
    """One answer per check, in the program's order."""
    records = (
        crash_records(),
        service_records(),
        device_records(),
        disk_memory_records(),
    )
    return tuple(PsResult(ok=True, records=part) for part in records)


def invented_scan() -> scan.Scan:
    """A finished scan of the invented PC, built without asking Windows.

    It carries ``SCAN_TIME``, so the window leaves out older findings
    exactly as it does after a real scan.
    """
    return scan.Scan(tuple(scan.CHECKS), invented_answers(), SCAN_TIME)


def _use_windows_fonts() -> None:
    """Point Qt at the Windows fonts so the offscreen picture has letters."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    windir = os.environ.get("WINDIR")
    if windir:
        os.environ["QT_QPA_FONTDIR"] = str(Path(windir) / "Fonts")


def _open_finding(window, title_part: str) -> None:
    for row in window.checks.rows():
        if title_part in row.finding.title:
            row.set_open(True)


def _shown_window(finished: scan.Scan, hidden: bool, open_title: str):
    from streammedic.window import app

    qapp = app.make_application(["make_readme_screenshot"])
    window = app.MainWindow(lambda cancel: finished)
    window.resize(*PICTURE_SIZE)
    window.show()
    window.start_scan()
    _wait(qapp, lambda: not window.is_scanning())
    window.switch.setChecked(hidden)
    _open_finding(window, open_title)
    _wait(qapp, lambda: False, seconds=0.5)
    return qapp, window


def _wait(qapp, condition, seconds: float = SETTLE_SECONDS) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end and not condition():
        qapp.processEvents()
        time.sleep(0.005)


def _grab(hidden: bool, open_title: str, target: Path) -> bool:
    qapp, window = _shown_window(invented_scan(), hidden, open_title)
    saved = window.grab().save(str(target), "PNG")
    window.close()
    qapp.processEvents()
    return saved


def main() -> int:
    _use_windows_fonts()
    IMAGES.mkdir(parents=True, exist_ok=True)
    failed = False
    for name, hidden, open_title in PICTURES:
        saved = _grab(hidden, open_title, IMAGES / name)
        print(f"Wrote {IMAGES / name}" if saved else f"Could not write {name}")
        failed = failed or not saved
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
