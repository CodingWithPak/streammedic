"""Group crash records into incidents.

Windows can describe one incident with records of several kinds: a
Kernel-Power 41, an EventLog 6008 and a blue-screen record, often a few
minutes apart. Those count once. Two records of the same kind are two
incidents, however close together: a PC that resets again and again
during start-up logs one Kernel-Power 41 for each reset.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable
from datetime import datetime, timedelta

Record = tuple[Hashable, datetime]


def incidents(
    records: Iterable[Record], window_minutes: int
) -> list[list[Record]]:
    """Records of different kinds within the window, grouped in time order.

    A record joins the latest incident when it comes within the window
    of that incident's last record and the incident has no record of
    its kind yet. Otherwise it starts a new incident.
    """
    window = timedelta(minutes=window_minutes)
    groups: list[list[Record]] = []
    for kind, moment in sorted(records, key=lambda record: record[1]):
        if groups:
            latest = groups[-1]
            close = moment - latest[-1][1] <= window
            if close and all(kind != seen for seen, _ in latest):
                latest.append((kind, moment))
                continue
        groups.append([(kind, moment)])
    return groups
