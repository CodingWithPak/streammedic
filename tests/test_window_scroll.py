"""The scroll page is as tall as its content needs and no taller.

At the default size, content that fits shows no usable scrollbar (its
maximum is 0); content that does not fit scrolls to its end and stops
there.
"""

import pytest
import windowhelpers as h

from streammedic.window import app, theme


@pytest.fixture
def make(qapp):
    """Build shown (offscreen) windows and close every one at the end."""
    windows = []

    def build(finished, size=theme.WINDOW_SIZE):
        window = app.MainWindow(h.Scanner(finished))
        windows.append(window)
        window.resize(*size)
        window.show()
        window.start_scan()
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        h.pump(qapp, 0.1)
        return window

    yield build
    for window in windows:
        window.close()
        h.pump(qapp)


def _bar(window):
    return window.scroll.verticalScrollBar()


def _content_bottom(window):
    """The lowest pixel any band reaches, in the scroll page's coordinates."""
    page = window.scroll.widget()
    last = window.checks.bands[-1]
    return last.mapTo(page, last.rect().bottomLeft()).y()


@pytest.mark.parametrize("scan_of", [h.healthy, h.two_problems])
def test_content_that_fits_has_no_scroll_range(qapp, make, scan_of):
    window = make(scan_of())
    assert _content_bottom(window) < window.scroll.viewport().height()
    assert _bar(window).maximum() == 0


def test_an_open_row_that_fits_has_no_scroll_range(qapp, make):
    window = make(h.two_problems())
    window.checks.rows()[0].set_open(True)
    h.pump(qapp, 0.1)
    assert _content_bottom(window) < window.scroll.viewport().height()
    assert _bar(window).maximum() == 0


def _long_scan():
    findings = [
        h.finding(f"Example Part {n} has a problem", n=4) for n in range(12)
    ]
    return h.scan_of(
        [h.result(h.NAMES[0], *findings)]
        + [h.result(name) for name in h.NAMES[1:]]
    )


def test_long_content_scrolls_to_its_end_and_no_further(qapp, make):
    window = make(_long_scan())
    h.open_all(window)
    h.pump(qapp, 0.1)
    bar = _bar(window)
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    h.pump(qapp, 0.05)
    page = window.scroll.widget()
    viewport = window.scroll.viewport().height()
    # The page ends where its content ends: the bottom margin under the
    # last band, nothing more.
    assert page.height() == bar.maximum() + viewport
    bottom = _content_bottom(window)
    assert 0 <= page.height() - 1 - bottom <= theme.PAGE_BOTTOM
    # At the end of the range the last band's bottom is on screen.
    assert bottom - bar.value() < viewport
