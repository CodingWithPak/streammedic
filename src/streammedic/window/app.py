"""The window: shows the verdict and the findings, and calls ``scan``.

This module only displays. It starts a scan on a worker thread, keeps
the finished scan, and builds the report to show from it with
``scan.report_of``; the hiding switch re-renders the same scan
without asking Windows again. Closing the window at any moment cancels
the scan, waits for the worker and every child process it started, and
then ends the program.
"""

from __future__ import annotations

import ctypes
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from streammedic import children, scan, verdict
from streammedic.model import require_raw_report
from streammedic.release_facts import DISPLAY_NAME, TASKBAR_ID
from streammedic.window import theme
from streammedic.window.findings import CheckList, plain_label
from streammedic.window.switch import Switch
from streammedic.window.verdictlight import VerdictLight
from streammedic.window.worker import ScanFunction, ScanWorker
from streammedic.window.workingmark import WorkingMark

SWITCH_TEXT = "Hide personal details"
SHOW_ALL_TEXT = "Show all results"
AGAIN_TEXT = "Scan again"
# How long closing waits for the scan's thread to finish.
CLOSE_WAIT_SECONDS = 2.0
# How long closing then waits for a child that is still being created;
# every child already running is ended at once.
CHILD_END_SECONDS = 10.0
# The logo, drawn by ``streammedic.assets.logo`` and shipped with the package.
ICON_PATH = (
    Path(__file__).resolve().parent.parent / "assets" / "streammedic.ico"
)


def _windows_set_app_id(name: str) -> int:
    """Ask Windows to use ``name`` as this process's taskbar identity."""
    return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(name)


def set_app_id(setter: Callable[[str], int] | None = None) -> bool:
    """Give the process its own taskbar identity; never raises.

    Without one, Windows uses the interpreter's own identity and icon.
    The identity only decides which icon the taskbar shows. If the call
    fails or is refused, the tool starts anyway and says so by returning
    False.
    """
    try:
        call = setter or _windows_set_app_id
        result = call(TASKBAR_ID)
    except Exception:  # noqa: BLE001 - a missing icon must not stop the tool
        return False
    return result in (None, 0)


def scan_this_pc(cancel: threading.Event) -> scan.Scan:
    """The window's own scan: every real check, ended by ``cancel``."""
    return scan.scan_pc(cancel=cancel)


class _Footer(QWidget):
    """The bar with the controls, under a thin rule."""

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Draw the rule above the controls."""
        painter = QPainter(self)
        painter.setPen(QPen(QColor(theme.RULE), 1))
        painter.drawLine(0, 0, self.width(), 0)
        painter.end()


class _ScrollPage(QWidget):
    """The page inside the scroll area: as tall as its content, no taller.

    Its wrapped labels report a minimum height measured at the narrowest
    width the layout allows, where every line wraps the most. The scroll
    area takes that as a floor whatever the real width is, so the page
    was taller than its content and scrolled into blank space. Only the
    minimum width is kept here; the scroll area then sizes the page by
    its height at the width it really has.
    """

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt's name
        """The layout's minimum width, and no minimum height."""
        return QSize(super().minimumSizeHint().width(), 0)


class MainWindow(QMainWindow):
    """The one window of the program."""

    def __init__(self, scan_function: ScanFunction | None = None):
        """Build the screen; ``start_scan`` begins the first scan."""
        super().__init__()
        self._closing = False
        self._running = False
        self._number = 0
        self._finished: scan.Scan | None = None
        self.worker = ScanWorker(scan_function or scan_this_pc, self)
        self.worker.finished.connect(self._on_finished)
        self._build()
        self.setWindowTitle(DISPLAY_NAME)
        self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(*theme.WINDOW_SIZE)
        self.setMinimumSize(*theme.WINDOW_MIN)

    # --- building ----------------------------------------------------

    def _build(self) -> None:
        page = QWidget()
        page.setObjectName("page")
        self.setCentralWidget(page)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        content = QWidget()
        content.setObjectName("content")
        content.setMaximumWidth(
            theme.CONTENT_MAX_WIDTH + 2 * theme.PAGE_MARGIN
        )
        column = QVBoxLayout(content)
        column.setContentsMargins(
            theme.PAGE_MARGIN,
            theme.PAGE_TOP,
            theme.PAGE_MARGIN,
            theme.PAGE_BOTTOM,
        )
        column.setSpacing(30)
        column.addLayout(self._build_top())
        self.checks = CheckList()
        self.checks.row_focused.connect(self._reveal)
        column.addWidget(self.checks)
        column.addStretch(1)

        wrapper = _ScrollPage()
        wrapper.setObjectName("content")
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(content, 1)
        row.addStretch(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(wrapper)
        self.scroll.setFocusPolicy(Qt.NoFocus)
        outer.addWidget(self.scroll, 1)
        outer.addWidget(self._build_footer())
        page.setFocusPolicy(Qt.ClickFocus)  # no ring until Tab is pressed
        page.setFocus()

    def _build_top(self) -> QHBoxLayout:
        top = QHBoxLayout()
        top.setSpacing(theme.GUTTER)
        slot = QWidget()
        self.light = VerdictLight()
        self.mark = WorkingMark()
        # The slot keeps the light's size in every state, so the
        # sentence beside it never moves.
        slot.setFixedSize(theme.SLOT_WIDTH, self.light.height())
        place = QVBoxLayout(slot)
        place.setContentsMargins(0, 0, 0, 0)
        place.addWidget(self.light, 0, Qt.AlignTop | Qt.AlignLeft)
        place.addWidget(self.mark, 0, Qt.AlignVCenter | Qt.AlignLeft)
        top.addWidget(slot)
        words = QVBoxLayout()
        words.setSpacing(6)
        self.sentence = plain_label("", "sentence")
        self.subline = plain_label("", "subline")
        words.addStretch(1)
        words.addWidget(self.sentence)
        words.addWidget(self.subline)
        words.addStretch(1)
        top.addLayout(words, 1)
        return top

    def _build_footer(self) -> QWidget:
        footer = _Footer()
        footer.setObjectName("footer")
        footer.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        row = QHBoxLayout(footer)
        row.setContentsMargins(theme.PAGE_MARGIN, 14, theme.PAGE_MARGIN, 14)
        self.switch = Switch(SWITCH_TEXT)
        self.switch.setChecked(True)  # on at every start
        self.switch.toggled.connect(self._render)
        # Off when the window opens; "Scan again" leaves it as it is.
        self.show_all = Switch(SHOW_ALL_TEXT)
        self.show_all.toggled.connect(self._render)
        self.again = QPushButton(AGAIN_TEXT)
        self.again.setFocusPolicy(Qt.StrongFocus)
        self.again.clicked.connect(self.start_scan)
        row.addWidget(self.switch)
        row.addSpacing(theme.GUTTER)
        row.addWidget(self.show_all)
        row.addStretch(1)
        row.addWidget(self.again)
        self.setTabOrder(self.switch, self.show_all)
        self.setTabOrder(self.show_all, self.again)
        return footer

    # --- the scan ----------------------------------------------------

    def is_scanning(self) -> bool:
        """True from the start of a scan until its result is shown."""
        return self._running

    def start_scan(self) -> None:
        """Begin a scan; ignored while one runs or the window closes."""
        if self._running or self._closing:
            return
        self._number += 1
        self._running = True
        self._show_scanning()
        if not self.worker.start(self._number):
            self._running = False

    def _on_finished(self, number: int, result) -> None:
        if self._closing or number != self._number:
            return
        self._running = False
        self.again.setEnabled(True)
        self.mark.stop()
        if result is None:
            self._finished = None
            self._show_message(verdict.FAILED, verdict.FAILED_LINE)
            return
        self._finished = result
        self._render()

    # --- showing -----------------------------------------------------

    def _show_scanning(self) -> None:
        self.again.setEnabled(False)
        self.checks.clear()
        self.light.hide()
        self.sentence.setText(verdict.SCANNING)
        self.subline.setText(verdict.SCANNING_LINE)
        self.subline.show()
        self.mark.start()

    def _show_message(self, sentence: str, line: str) -> None:
        self.mark.stop()
        self.checks.clear()
        self.light.set_light(None)
        self.light.show()
        self.sentence.setText(sentence)
        self.subline.setText(line)
        self.subline.show()

    def _render(self, *_ignored) -> None:
        """Show the finished scan again with both switches as they are now.

        The report is built again from the saved scan every time, never
        reused, so a change of either switch cannot carry text over;
        only the keys of the open rows are.
        """
        if self._finished is None or self._running or self._closing:
            return
        hidden = self.switch.isChecked()
        show_all = self.show_all.isChecked()
        # Everything on screen is replaced from the report built now,
        # so after hiding is switched on no full name stays shown.
        opened = self.checks.open_keys()
        self.checks.clear()
        try:
            report = scan.report_of(self._finished, hidden, show_all=show_all)
            # The rows build the shown text from the raw report
            # themselves; only a raw report is accepted.
            words = verdict.of_report(require_raw_report(report).shown())
        except Exception:  # noqa: BLE001 - show nothing rather than leak
            self.checks.clear()
            if hidden:
                self._show_message(
                    verdict.HIDE_FAILED, verdict.HIDE_FAILED_LINE
                )
            else:
                self._show_message(verdict.FAILED, verdict.FAILED_LINE)
            return
        self.mark.stop()
        self.light.set_light(words.lamp)
        self.light.show()
        self.sentence.setText(words.sentence)
        self.subline.setText(words.line)
        self.subline.show()
        self.checks.fill(report, opened)
        self._set_tab_order()

    def _set_tab_order(self) -> None:
        chain = [row.header for row in self.checks.rows()]
        chain += [self.switch, self.show_all, self.again]
        for first, second in zip(chain, chain[1:]):
            self.setTabOrder(first, second)

    def _reveal(self, row) -> None:
        self.scroll.ensureWidgetVisible(row, 0, 40)

    # --- closing -----------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """End everything: cancel the scan, stop the mark, quit.

        The flag is set first so a result arriving now is refused. The
        window is hidden at once. Then the scan is cancelled, and every
        child process is ended and confirmed ended before the program is
        allowed to quit; a child that is still being created is waited
        for (up to ``CHILD_END_SECONDS``) and ended as soon as it exists.
        """
        self._closing = True
        self.mark.stop()
        self.hide()
        self.worker.cancel_and_wait(CLOSE_WAIT_SECONDS)
        children.end_every_child(CHILD_END_SECONDS)
        event.accept()
        application = QApplication.instance()
        if application is not None:
            application.quit()


def _light_palette() -> QPalette:
    """The paper palette, so the system's dark mode never shows through."""
    palette = QPalette()
    for role, colour in (
        (QPalette.Window, theme.PAPER),
        (QPalette.Base, theme.PAPER),
        (QPalette.Text, theme.INK),
        (QPalette.WindowText, theme.INK),
        (QPalette.ButtonText, theme.INK),
        (QPalette.Button, theme.PAPER),
        (QPalette.ToolTipBase, theme.PAPER),
        (QPalette.ToolTipText, theme.INK),
    ):
        palette.setColor(role, QColor(colour))
    return palette


def make_application(argv: list[str] | None = None) -> QApplication:
    """Create the application with the light paper look."""
    application = QApplication.instance() or QApplication(
        argv or [DISPLAY_NAME]
    )
    application.setApplicationName(DISPLAY_NAME)
    application.setWindowIcon(QIcon(str(ICON_PATH)))
    application.setStyle("Fusion")
    application.styleHints().setColorScheme(Qt.ColorScheme.Light)
    application.setPalette(_light_palette())
    application.setStyleSheet(theme.STYLE)
    application.setQuitOnLastWindowClosed(True)
    return application


def run_window(scan_function: ScanFunction | None = None) -> int:
    """Open the window, start the first scan, and return the exit code."""
    set_app_id()
    application = make_application(sys.argv[:1])
    window = MainWindow(scan_function)
    window.show()
    QTimer.singleShot(0, window.start_scan)
    code = application.exec()
    # However the event loop ended, no child outlives the program.
    window.worker.cancel_and_wait(CLOSE_WAIT_SECONDS)
    children.end_every_child(CHILD_END_SECONDS)
    return code
