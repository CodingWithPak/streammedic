"""Qt runs offscreen in every test: no window is ever shown."""

import os

import pytest

# Forced, not defaulted: a test must never open a window on the screen.
os.environ["QT_QPA_PLATFORM"] = "offscreen"


@pytest.fixture(scope="session")
def qapp():
    """The one application every window test shares."""
    from streammedic.window import app

    return app.make_application(["tests"])
