"""The window carries the logo, and the taskbar identity cannot block it."""

from streammedic import release_facts
from streammedic.window import app

from windowhelpers import pump


def test_the_window_has_the_logo_as_its_icon(qapp):
    window = app.MainWindow(lambda cancel: None)
    icon = window.windowIcon()
    assert not icon.isNull()
    sizes = {size.width() for size in icon.availableSizes()}
    assert {16, 32, 256} <= sizes
    window.close()
    pump(qapp)


def test_the_application_has_the_same_icon(qapp):
    assert not qapp.windowIcon().isNull()


def test_the_icon_file_is_found_next_to_the_package():
    assert app.ICON_PATH.is_file()


def test_the_app_id_is_set_through_the_given_call():
    seen = []
    assert app.set_app_id(seen.append) is True
    assert seen == [release_facts.TASKBAR_ID]


def test_a_failing_app_id_call_does_not_stop_the_start():
    def refuse(_name):
        raise OSError("refused")

    assert app.set_app_id(refuse) is False


def test_an_app_id_that_windows_rejects_does_not_stop_the_start():
    assert app.set_app_id(lambda _name: 1) is False
