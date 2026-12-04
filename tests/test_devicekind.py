"""Stream-safe device kinds and the record that carries only table values."""

import dataclasses

import pytest
from builders import device, ok

from streammedic import devicekind
from streammedic.powershell import could_not_check

PERSONAL = "Robin's Headphones"
BACKSLASH = chr(92)

BLUETOOTH_BUSES = ("BTHENUM", "BTHLE", "BTH", "BTHLEDEVICE", "BTHHFENUM")
UNKNOWN_BUSES = (None, "", "   ", "SOMETHINGNEW", "SWD", 7)


def kind(cls, bus=None):
    return devicekind.kind_of(device(PERSONAL, cls, bus=bus))


@pytest.mark.parametrize(
    ("cls", "one"),
    [
        ("Net", "network adapter"),
        ("Display", "graphics adapter"),
        ("MEDIA", "sound device"),
        ("USB", "USB device"),
        ("Printer", "printer"),
        ("WPD", "phone or portable device"),
        ("AudioEndpoint", "audio device"),
    ],
)
def test_the_class_gives_the_kind(cls, one):
    assert kind(cls, "PCI").one == one
    assert kind(cls.lower(), " pci ").one == one


def test_an_unknown_or_missing_class_gives_device():
    for cls in ("SomethingNew", None, "", 5, PERSONAL):
        assert kind(cls, "PCI") is devicekind.OTHER


def test_the_pc_own_radio_is_a_bluetooth_adapter():
    for bus in ("USB", "PCI", "usb", " PCI ", "ACPI", "SD"):
        assert kind("Bluetooth", bus) is devicekind.BLUETOOTH_ADAPTER, bus


def test_bluetooth_on_a_bluetooth_unknown_or_missing_bus_is_a_device():
    for bus in BLUETOOTH_BUSES + UNKNOWN_BUSES + ("BTHPORT", "bthenum"):
        assert kind("Bluetooth", bus) is devicekind.BLUETOOTH_DEVICE, bus


@pytest.mark.parametrize("bus", BLUETOOTH_BUSES)
def test_review_2_any_class_on_a_bluetooth_bus_is_a_bluetooth_device(bus):
    for cls in ("MEDIA", "HIDClass", "Net", "USB", "SomethingNew", None):
        assert kind(cls, bus) is devicekind.BLUETOOTH_DEVICE, cls


def test_the_bus_is_checked_up_to_the_first_backslash_only():
    nasty = BACKSLASH.join(["BTHENUM", "USB"])
    assert kind("Bluetooth", nasty) is devicekind.BLUETOOTH_DEVICE


def test_generalize_keeps_only_table_values_and_the_problem_fields():
    record = {
        **device(PERSONAL, "Bluetooth", "Error", 31, "USB"),
        "manufacturer": "MediaTek, Inc.",
    }
    (safe,) = devicekind.generalize(ok([record])).records
    assert isinstance(safe, devicekind.SafeDevice)
    assert safe.kind is devicekind.BLUETOOTH_ADAPTER
    assert safe.maker == "MediaTek"
    assert safe.status == "Error" and safe.problem == 31
    fields = {field.name for field in dataclasses.fields(safe)}
    assert fields == {"kind", "maker", "status", "problem", "code"}
    assert PERSONAL not in repr(safe)


def test_generalize_never_changes_the_original():
    original = ok([device(PERSONAL, "Bluetooth", "Error", "CM_PROB_X")])
    devicekind.generalize(original)
    assert original.records[0]["name"] == PERSONAL


def test_a_failed_collection_passes_through():
    failed = could_not_check("no access")
    assert devicekind.generalize(failed) is failed


def test_a_record_that_is_not_a_dict_is_dropped_safely():
    result = devicekind.generalize(ok(["junk", device(PERSONAL, "WPD")]))
    (safe,) = result.records
    assert safe.kind.one == "phone or portable device"


def test_every_kind_reads_as_plain_words():
    for each in devicekind.ALL_KINDS:
        for text in (each.one, each.many):
            assert text == text.strip() and text.isprintable()
            assert all(c.isalnum() or c == " " for c in text), text
    assert devicekind.OTHER in devicekind.ALL_KINDS
    assert devicekind.BLUETOOTH_ADAPTER in devicekind.ALL_KINDS
