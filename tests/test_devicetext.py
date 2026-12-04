"""The words for a device shown by maker and kind."""

import pytest

from streammedic import devicekind, devicemaker, devicetext

NET = devicekind.CLASS_KINDS["net"]
USB = devicekind.CLASS_KINDS["usb"]
AUDIO = devicekind.CLASS_KINDS["audioendpoint"]


@pytest.mark.parametrize(
    ("kind", "maker", "count", "text"),
    [
        (
            devicekind.BLUETOOTH_ADAPTER,
            "MediaTek",
            1,
            "MediaTek Bluetooth adapter",
        ),
        (
            devicekind.BLUETOOTH_ADAPTER,
            "MediaTek",
            2,
            "MediaTek Bluetooth adapters",
        ),
        (NET, None, 1, "network adapter"),
        (devicekind.OTHER, None, 1, "unidentified device"),
        (devicekind.OTHER, None, 3, "unidentified devices"),
        (devicekind.OTHER, "Intel", 1, "Intel device"),
    ],
)
def test_label(kind, maker, count, text):
    assert devicetext.label(kind, maker, count) == text


@pytest.mark.parametrize(
    ("kind", "maker", "count", "text"),
    [
        (
            devicekind.BLUETOOTH_ADAPTER,
            "MediaTek",
            1,
            "a MediaTek Bluetooth adapter",
        ),
        (NET, "Intel", 1, "an Intel network adapter"),
        (NET, "AMD", 1, "an AMD network adapter"),
        (NET, "HP", 1, "an HP network adapter"),
        (NET, "NVIDIA", 1, "an NVIDIA network adapter"),
        (USB, None, 1, "a USB device"),
        (AUDIO, None, 1, "an audio device"),
        (devicekind.OTHER, None, 1, "an unidentified device"),
        (USB, None, 2, "2 USB devices"),
        (devicekind.OTHER, "Realtek", 2, "2 Realtek devices"),
    ],
)
def test_phrase(kind, maker, count, text):
    assert devicetext.phrase(kind, maker, count) == text


def test_every_text_holds_every_label_and_nothing_else():
    makers = (*devicemaker.MAKER_NAMES, None)
    expected = {
        devicetext.label(kind, maker, count)
        for kind in devicekind.ALL_KINDS
        for maker in makers
        for count in (1, 2)
    }
    assert devicetext.every_text() == frozenset(expected)
