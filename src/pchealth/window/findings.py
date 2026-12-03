"""The list of checks and their findings: flat, ruled, worst first.

Each check is a band with its name in the left column. A check with
nothing wrong, or one that could not run, is one quiet line. A check
with findings lists them as ruled rows; selecting a row (click, Enter
or Space) opens what it means and the numbered steps in place.

Everything shown from Windows is a plain-text label. Nothing here
formats rich text or HTML, and nothing here judges a result: the report
says what each row holds.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pchealth import verdict
from pchealth.model import (
    Finding,
    NotSafeError,
    Report,
    Severity,
    ShownResult,
    Status,
)
from pchealth.window import theme

SEVERITY_WORDS = {Severity.BAD: "Problem", Severity.WARN: "Warning"}
SEVERITY_LEVELS = {Severity.BAD: "bad", Severity.WARN: "warn"}
COULD_NOT = "Could not check."
_RANK = {
    Status.BAD: 0,
    Status.WARN: 1,
    Status.COULD_NOT_CHECK: 2,
    Status.OK: 3,
}


def plain_label(text: str, name: str, wrap: bool = True) -> QLabel:
    """A label that shows ``text`` exactly as it is, never as markup."""
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setText(text)
    label.setObjectName(name)
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(Qt.NoTextInteraction)
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
    return label


def _rule(widget: QWidget, colour: str) -> None:
    painter = QPainter(widget)
    painter.setPen(QPen(QColor(colour), 1))
    painter.drawLine(0, 0, widget.width(), 0)
    painter.end()


class _Header(QWidget):
    """The part of a row you select: title, severity and what was found."""

    activated = Signal()
    focused = Signal()

    def __init__(self, finding: Finding, parent=None):
        """Build the title line and the found line."""
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        top = QHBoxLayout()
        top.setSpacing(16)
        title = plain_label(finding.title, "title")
        title.setProperty("level", SEVERITY_LEVELS.get(finding.severity))
        top.addWidget(title, 1)
        word = SEVERITY_WORDS.get(finding.severity, "")
        severity = plain_label(word, "severity", wrap=False)
        severity.setProperty("level", SEVERITY_LEVELS.get(finding.severity))
        severity.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Minimum)
        top.addWidget(severity, 0, Qt.AlignTop)
        found = plain_label(finding.found, "found")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            theme.INSET, theme.ROW_PAD, 2 * theme.INSET, theme.ROW_PAD
        )
        layout.setSpacing(3)
        layout.addLayout(top)
        layout.addWidget(found)
        for label in (title, severity, found):
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        # What a screen reader says when the row gets focus. The finding
        # comes from the report as shown, so in stream-safe mode its
        # title is already the hidden text.
        self.setAccessibleName(
            f"{finding.title}, {word}" if word else finding.title
        )
        self._hover = False

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """A click selects the row."""
        if event.button() == Qt.LeftButton:
            self.setFocus(Qt.MouseFocusReason)
            self.activated.emit()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Enter or Space selects the row."""
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.activated.emit()
            event.accept()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Tell the list to scroll this row into view."""
        super().focusInEvent(event)
        self.focused.emit()
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Redraw without the focus ring."""
        super().focusOutEvent(event)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Mark the row under the pointer."""
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Clear the mark."""
        self._hover = False
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Draw the hover tint and the focus ring."""
        painter = QPainter(self)
        if self._hover:
            painter.fillRect(self.rect(), QColor(theme.PAPER_HOVER))
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.ORANGE), 2))
            painter.drawRect(QRectF(1, 1, self.width() - 2, self.height() - 2))
        painter.end()


class FindingRow(QWidget):
    """One finding: a header you select and a body that opens in place."""

    toggled = Signal()

    def __init__(self, finding: Finding, first: bool, parent=None):
        """Build a closed row; the body is made when it first opens."""
        super().__init__(parent)
        self.finding = finding
        self._first = first
        self._body: QWidget | None = None
        self.header = _Header(finding)
        self.header.activated.connect(self.toggle)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.addWidget(self.header)
        self.setAccessibleName(finding.title)

    def is_open(self) -> bool:
        """True while the body is shown."""
        return self._body is not None and not self._body.isHidden()

    def toggle(self) -> None:
        """Open or close the body."""
        self.set_open(not self.is_open())

    def set_open(self, opened: bool) -> None:
        """Show or hide what it means and the steps."""
        if opened and self._body is None:
            self._body = self._make_body()
            self._layout.addWidget(self._body)
        if self._body is not None:
            self._body.setVisible(opened)
        self.setAccessibleDescription("expanded" if opened else "collapsed")
        self.toggled.emit()

    def _make_body(self) -> QWidget:
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(
            theme.INSET, 2, 2 * theme.INSET, theme.ROW_PAD + 4
        )
        layout.setSpacing(8)
        layout.addWidget(plain_label(self.finding.means, "means"))
        if self.finding.do:
            layout.addWidget(plain_label("What to do", "stephead"))
            steps = QGridLayout()
            steps.setHorizontalSpacing(10)
            steps.setVerticalSpacing(6)
            steps.setColumnMinimumWidth(0, 22)
            steps.setColumnStretch(1, 1)
            for number, text in enumerate(self.finding.do, start=1):
                label = plain_label(f"{number}.", "stepnumber", wrap=False)
                label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
                steps.addWidget(label, number, 0, Qt.AlignTop)
                steps.addWidget(plain_label(text, "step"), number, 1)
            layout.addLayout(steps)
        return body

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Draw the hairline above every row but the first."""
        if not self._first:
            _rule(self, theme.RULE_SOFT)


class CheckBand(QWidget):
    """One check: its name on the left, its line or findings on the right."""

    def __init__(self, result: ShownResult, parent=None):
        """Build the band for one check result."""
        super().__init__(parent)
        self.result_name = result.name
        self.rows: list[FindingRow] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.GUTTER - theme.INSET)
        name = plain_label(result.name, "checkname")
        name.setFixedWidth(theme.NAME_COLUMN)
        name.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
        # Lines up with the first row's title, which is a little taller.
        lift = 3 if result.findings else 0
        name.setContentsMargins(0, theme.ROW_PAD + lift, 0, 0)
        layout.addWidget(name, 0, Qt.AlignTop)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        # The words about older results come from the verdict; the
        # band only places them, in the OK-line and note styles.
        hidden = verdict.of_check(result)
        if result.status is Status.COULD_NOT_CHECK:
            text = f"{COULD_NOT} {result.reason}".strip()
            column.addWidget(self._line(text, "reason"))
        elif hidden.instead:
            column.addWidget(self._line(hidden.instead, "okline"))
        elif not result.findings:
            column.addWidget(self._line(result.ok_line, "okline"))
        else:
            for index, finding in enumerate(result.findings):
                row = FindingRow(finding, first=index == 0)
                self.rows.append(row)
                column.addWidget(row)
            if hidden.after:
                column.addWidget(self._line(hidden.after, "note"))
        for note in result.notes:
            column.addWidget(self._line(note, "note"))
        layout.addLayout(column, 1)

    @staticmethod
    def _line(text: str, name: str) -> QLabel:
        label = plain_label(text, name)
        label.setContentsMargins(theme.INSET, theme.ROW_PAD, 0, theme.ROW_PAD)
        return label

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Draw the rule above the band."""
        _rule(self, theme.RULE)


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
    """Checks with the worst shown news first; the given order breaks ties."""
    return sorted(results, key=_shown_rank)


def _holds(opened: set, check: str, key: tuple[int, ...]) -> bool:
    """True when a row with this ``key`` shows an open finding.

    A row shows a finding when their keys are equal, or when the row is
    the group that hiding made of it (its key starts the finding's); see
    ``Finding.key``. A finding that was a group and is now several rows
    has no row.
    """
    return bool(key) and any(
        name == check and found[: len(key)] == key for name, found in opened
    )


class CheckList(QWidget):
    """The bands, one under another."""

    row_focused = Signal(object)

    def __init__(self, parent=None):
        """Start empty."""
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self.bands: list[CheckBand] = []

    def rows(self) -> list[FindingRow]:
        """Every finding row, top to bottom."""
        return [row for band in self.bands for row in band.rows]

    def clear(self) -> None:
        """Remove every band."""
        for band in self.bands:
            self._layout.removeWidget(band)
            band.hide()
            band.setParent(None)  # out of the window now
            band.deleteLater()  # deleteLater alone keeps it listed until later
        self.bands = []
        while self._layout.count():
            self._layout.takeAt(0)

    def fill(self, report: Report, opened: set) -> None:
        """Show the raw ``report``; rows that hold an ``opened`` finding open.

        The text shown is built here from the raw report, on every call;
        anything but a raw ``Report`` raises ``NotSafeError`` before a
        row is made.
        """
        if type(report) is not Report:
            raise NotSafeError("only a raw report can be shown")
        results = report.shown().results
        self.clear()
        for result in ordered(results):
            band = CheckBand(result)
            for row in band.rows:
                row.header.focused.connect(
                    lambda row=row: self.row_focused.emit(row)
                )
                if _holds(opened, result.name, row.finding.key):
                    row.set_open(True)
            self.bands.append(band)
            self._layout.addWidget(band)
        self._layout.addStretch(1)

    def open_keys(self) -> set:
        """The (check name, finding key) of every open row."""
        return {
            (band.result_name, row.finding.key)
            for band in self.bands
            for row in band.rows
            if row.is_open()
        }
