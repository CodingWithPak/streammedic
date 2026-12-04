"""What both views list, in which order, and which rows stay open.

Pure: shown results go in, the same results in the order to list them
come out. The window and text mode both list checks with this, so they
always show the same findings in the same order.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from streammedic.model import Severity, ShownResult, Status

# Worst news first; a check that could not run sits above the quiet ones.
_RANK = {
    Status.BAD: 0,
    Status.WARN: 1,
    Status.COULD_NOT_CHECK: 2,
    Status.OK: 3,
}
_STATUS_OF_SHOWN = {Severity.BAD: Status.BAD, Severity.WARN: Status.WARN}


def _shown_rank(result: ShownResult) -> int:
    """Where a check sorts, by the worst finding it actually shows.

    A check whose findings were all left out as older sorts with the
    quiet checks; one that could not run keeps its place. With nothing
    left out this is the rank of the check's own status.
    """
    if result.status is Status.COULD_NOT_CHECK:
        return _RANK[Status.COULD_NOT_CHECK]
    worst = max(
        (item.severity for item in result.findings),
        key=lambda severity: severity.value,
        default=Severity.OK,
    )
    return _RANK[_STATUS_OF_SHOWN.get(worst, Status.OK)]


def ordered(results: Sequence[ShownResult]) -> list[ShownResult]:
    """The checks in the order both views list them.

    Checks with the worst shown news come first; the given order breaks
    ties. Inside a check the findings keep the order the model gave
    them (``model.sort_findings``, a group's named findings in place),
    so each result is returned as it is.
    """
    return sorted(results, key=_shown_rank)


def holds(
    opened: Iterable[tuple[str, tuple[int, ...]]],
    check: str,
    key: tuple[int, ...],
) -> bool:
    """True when the row of ``check`` with ``key`` shows an open finding.

    ``opened`` holds the (check name, finding key) of each row that was
    open before a redraw. A row shows a finding when their keys are
    equal, or when the row is the group that hiding made of it (its key
    starts the finding's); see ``Finding.key``. A finding that was a
    group and is now several rows has no row.
    """
    return bool(key) and any(
        name == check and found[: len(key)] == key for name, found in opened
    )
