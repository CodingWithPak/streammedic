"""Service records that are known to be harmless: the one exemption table.

A row is one Windows service (spelled as in the fixed list of Windows
services in ``servicenames``), event 7023 and one Windows error code.
A record that matches a row exactly is not an incident: it is not
counted, not shown and does not change the light. A row is added only
with a real record as its evidence, written in the comment above it;
``tests/test_false_alarms.py`` fails for a row without one, for a
service that is not a Windows service and for any other event. Event
7024 is never exempt: its code belongs to the service's own numbering.
"""

from __future__ import annotations

from typing import NamedTuple

from streammedic.collectors.services import ERROR_STOP_EVENT


class Exemption(NamedTuple):
    """One harmless record: the service, the event and the error code."""

    service: str
    event: int
    code: int


EXEMPTIONS = (
    # Evidence: code 50, "The request is not supported." Eleven records
    # on the owner's PC, two minutes after each of eleven boots, where
    # the Maps app is not installed and the service is delayed automatic
    # start (read 2026-12-03); the same record appears on a clean Windows
    # Sandbox, Windows 11 24H2 build 26100.10075 (read 2026-12-03).
    Exemption("Downloaded Maps Manager", ERROR_STOP_EVENT, 50),
)


def is_exempt(
    service: str | None, event: int | None, code: int | None
) -> bool:
    """True when the listed ``service``, ``event`` and ``code`` are a row.

    ``service`` is the fixed list's spelling, or None for a service not
    on it; None for any value is never exempt.
    """
    if service is None or event is None or code is None:
        return False
    return Exemption(service, event, code) in EXEMPTIONS
