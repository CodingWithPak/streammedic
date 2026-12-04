"""Devices rules: present devices with a problem status."""

import pytest
from builders import all_texts, device, ok

from streammedic.model import Severity, Status
from streammedic.powershell import could_not_check
from streammedic.rules import devices


def shown(collected):
    """The devices result as a view shows it with hiding off."""
    return devices.evaluate(collected).shown(hidden=False)


def test_review_u4_a_finding_own_text_is_table_made_even_from_raw_records():
    # Review round 4 (U4): the finding's own fields never hold the name;
    # the text that names the device is kept apart, in ``named``.
    record = device("Robin's Headphones", "Bluetooth", "Error", 43, "BTHLE")
    (item,) = devices.evaluate(ok([record])).findings
    assert item.title == "A Bluetooth device has a driver problem"
    assert "Robin" not in " ".join([item.title, item.found, *item.do])
    (named,) = item.named
    assert named.title == "A device has a driver problem: Robin's Headphones"
    (hidden,) = devices.evaluate(ok([record])).shown(hidden=True).findings
    assert hidden.named == ()


def test_empty_records_is_ok_with_the_all_good_line():
    result = shown(ok([]))
    assert result.status is Status.OK
    assert result.ok_line == "No device driver problems found."


def test_could_not_check_carries_the_reason():
    result = devices.evaluate(could_not_check("No access"))
    assert result.status is Status.COULD_NOT_CHECK
    assert result.reason == "No access"
    assert result.findings == ()


def test_a_device_with_a_problem_is_a_warning_naming_the_device():
    record = device("Example Wifi Card", "Net", "Error", "CM_PROB_FAILED_ADD")
    result = shown(ok([record]))
    assert result.status is Status.WARN
    (item,) = result.findings
    assert item.severity is Severity.WARN
    assert "Example Wifi Card" in item.title
    assert "Example Wifi Card" in item.found


def test_one_finding_per_device():
    records = [
        device("Example Wifi Card", problem="CM_PROB_FAILED_ADD"),
        device("Example Sound Chip", problem="CM_PROB_FAILED_START"),
        device("Example Pen Tablet", problem="CM_PROB_NONE", status="Unknown"),
    ]
    result = shown(ok(records))
    assert len(result.findings) == 3


@pytest.mark.parametrize(
    ("problem", "code", "phrase"),
    [
        ("CM_PROB_FAILED_START", 10, "could not start"),
        ("CM_PROB_FAILED_INSTALL", 28, "no driver"),
        ("CM_PROB_FAILED_ADD", 31, "could not load"),
        ("CM_PROB_FAILED_POST_START", 43, "stopped it"),
    ],
)
def test_common_problem_codes_get_their_own_plain_meaning(
    problem, code, phrase
):
    by_name = shown(ok([device(problem=problem)]))
    by_number = shown(ok([device(problem=code)]))
    by_text = shown(ok([device(problem=str(code))]))
    for result in (by_name, by_number, by_text):
        (item,) = result.findings
        assert phrase in item.means
        assert f"problem code {code}" in item.found


def test_other_codes_get_the_general_meaning():
    (known,) = shown(ok([device(problem=31)])).findings
    (other,) = shown(ok([device(problem=19)])).findings
    assert other.means != known.means
    assert "problem code 19" in other.found


def test_named_problem_without_a_number_gets_the_general_meaning():
    record = device(problem="CM_PROB_DRIVER_FAILED_LOAD")
    (item,) = shown(ok([record])).findings
    assert item.means == devices.GENERAL_MEANING
    assert "problem code" not in item.found
    assert "CM_PROB" not in " ".join(all_texts(shown(ok([record]))))


def test_degraded_device_with_no_problem_code_is_still_reported():
    record = device(status="Degraded", problem="CM_PROB_NONE")
    assert shown(ok([record])).status is Status.WARN


@pytest.mark.parametrize("disabled", ["CM_PROB_DISABLED", 22, "22"])
def test_a_device_the_user_disabled_is_not_a_problem(disabled):
    result = shown(ok([device(problem=disabled)]))
    assert result.status is Status.OK
    assert result.findings == ()


def test_a_working_device_is_not_a_problem():
    record = device(status="OK", problem="CM_PROB_NONE")
    assert shown(ok([record])).status is Status.OK


def test_disabled_device_does_not_hide_a_failed_one():
    records = [
        device("Example Old Card", problem=22),
        device("Example Wifi Card", problem=31),
    ]
    (item,) = shown(ok(records)).findings
    assert "Example Wifi Card" in item.title


def test_missing_driver_starts_with_installing_one():
    (item,) = shown(ok([device(problem=28)])).findings
    assert item.do[0].startswith("Download the newest driver")
    (other,) = shown(ok([device(problem=10)])).findings
    assert other.do[0].startswith("Restart the PC")


def test_bluetooth_devices_get_a_bluetooth_step():
    (item,) = shown(
        ok([device("Example Adapter", "Bluetooth", problem=31)])
    ).findings
    assert any("Bluetooth is switched on" in step for step in item.do)


@pytest.mark.parametrize(
    "bad_record",
    [
        {},
        {"name": "Example Adapter"},
        {"name": "Example Adapter", "status": None, "problem": None},
        {"name": "Example Adapter", "status": ["x"], "problem": 0},
        "not a record",
        None,
    ],
)
def test_records_with_no_status_and_no_code_are_skipped(bad_record):
    assert shown(ok([bad_record])).status is Status.OK


@pytest.mark.parametrize(
    "record",
    [
        {"status": "Error"},
        {"name": "", "status": "Error", "problem": 31},
        {"name": None, "status": "Error", "problem": 31},
        {"name": 5, "status": "Error", "problem": 31},
    ],
)
def test_a_failing_record_without_a_name_is_an_unidentified_device(record):
    (item,) = shown(ok([record])).findings
    assert item.title.startswith("An unidentified device")


@pytest.mark.parametrize(
    "record",
    [
        {"name": "Example Adapter", "status": None, "problem": 31},
        {"name": "Example Adapter", "status": ["x"], "problem": 31},
    ],
)
def test_a_problem_code_without_a_status_is_still_reported(record):
    (item,) = shown(ok([record])).findings
    assert "Example Adapter" in item.title


def test_texts_are_plain_english():
    records = [
        device("Example Wifi Card", problem=p)
        for p in (10, 28, 31, 43, 19, "CM_PROB_FAILED_ADD")
    ]
    for text in all_texts(shown(ok(records))):
        assert "CM_PROB" not in text
        assert "0x" not in text


def test_devices_with_the_same_name_and_problem_become_one_finding():
    records = [
        device("Bluetooth device", "Bluetooth", "Error", 31),
        device("Bluetooth device", "Bluetooth", "Error", 31),
        device("Bluetooth device", "Bluetooth", "Error", 31),
    ]
    result = shown(ok(records))
    (item,) = result.findings
    assert "3 devices of type Bluetooth, each called Bluetooth device" in (
        item.found
    )
    assert item.title == "A device has a driver problem: Bluetooth device"


def test_devices_with_different_problems_stay_separate():
    records = [
        device("Example Adapter", "Net", "Error", 31),
        device("Example Adapter", "Net", "Error", 10),
        device("Other Adapter", "Net", "Error", 31),
    ]
    assert len(shown(ok(records)).findings) == 3


def test_one_device_names_its_problem_type_and_name_in_that_order():
    # The name comes last (review round 3, T6): words after a name could
    # set off a label in the hiding.
    (item,) = shown(
        ok([device("Example Adapter", "Net", "Error", 31)])
    ).findings
    assert item.found == (
        "Windows reports a problem (problem code 31) with a device of type "
        "Net, called Example Adapter."
    )


def test_a_device_shown_by_kind_only_reads_as_unidentified():
    (item,) = shown(ok([device("Device", "Unknown", "Error", 28)])).findings
    assert item.title == "An unidentified device has no driver installed"
    assert "an unidentified device" in item.found
    assert "problem code 28" in item.found
    assert "Device has" not in item.title
    assert any("this device" in step for step in item.do)
    assert not any("for Device" in step for step in item.do)


def test_an_unidentified_device_with_another_problem_says_driver_problem():
    (item,) = shown(ok([device("Device", "Unknown", "Error", 31)])).findings
    assert item.title == "An unidentified device has a driver problem"


def test_several_unidentified_devices_are_counted():
    records = [device("Device", "Unknown", "Error", 28)] * 2
    (item,) = shown(ok(records)).findings
    assert "2 unidentified devices" in item.found


# --- a failing device with no name (finding 10) ----------------------


@pytest.mark.parametrize("name", ["", None, "   "])
def test_review_10_a_failing_device_with_no_name_is_reported(name):
    record = device(name, "HIDClass", "Error", 28)
    result = shown(ok([record]))
    assert result.status is Status.WARN
    (item,) = result.findings
    assert item.title == "An unidentified device has no driver installed"
    assert "problem code 28" in item.found


def test_a_problem_code_alone_is_enough():
    record = device("Example Part", "Net", None, "CM_PROB_FAILED_ADD")
    assert shown(ok([record])).findings


def test_no_status_and_no_code_says_nothing():
    record = device("Example Part", "Net", None, None)
    assert shown(ok([record])).findings == ()


# --- stream-safe: maker and kind only (ticket 8) ---------------------


def safe(*records):
    from streammedic import devicekind

    return devices.evaluate(devicekind.generalize(ok(list(records))))


def made_by(maker, *args, **kwargs):
    return {**device(*args, **kwargs), "manufacturer": maker}


def test_stream_safe_bluetooth_adapter_reads_as_a_sentence():
    record = made_by(
        "MediaTek, Inc.", "Robin's Radio", "Bluetooth", "Error", 31, "USB"
    )
    (item,) = safe(record).findings
    assert item.title == "A MediaTek Bluetooth adapter has a driver problem"
    assert item.found == (
        "Windows reports a problem (problem code 31) with a MediaTek "
        "Bluetooth adapter."
    )
    assert any("Bluetooth is switched on" in step for step in item.do)


def test_stream_safe_unknown_maker_shows_the_kind_alone():
    record = made_by("Robin's Lab", "Robin's Card", "Net", "Error", 10, "PCI")
    (item,) = safe(record).findings
    assert item.title == "A network adapter has a driver problem"
    assert "Robin" not in item.found and "Lab" not in item.found


def test_stream_safe_device_with_no_driver():
    record = made_by(None, None, "Unknown", "Error", 28, "PCI")
    (item,) = safe(record).findings
    assert item.title == "An unidentified device has no driver installed"
    assert item.found == (
        "Windows reports a problem (problem code 28) with an unidentified "
        "device."
    )


def test_stream_safe_devices_with_the_same_maker_and_kind_are_counted():
    records = [
        made_by("Logitech", f"Robin's Pad {n}", "USB", "Error", 43, "USB")
        for n in range(2)
    ]
    (item,) = safe(*records).findings
    assert item.title == "2 Logitech USB devices have a driver problem"
    assert "with 2 Logitech USB devices." in item.found


def test_stream_safe_different_makers_or_kinds_stay_apart():
    records = [
        made_by("Logitech", "A", "USB", "Error", 43, "USB"),
        made_by("Razer", "B", "USB", "Error", 43, "USB"),
        made_by("Razer", "C", "Net", "Error", 43, "PCI"),
    ]
    assert len(safe(*records).findings) == 3


def test_stream_safe_keeps_the_rules_for_working_and_disabled_devices():
    records = [
        made_by("Intel", "A", "Net", "OK", None, "PCI"),
        made_by("Intel", "B", "Net", "Error", 22, "PCI"),
        made_by("Intel", "C", "Net", None, None, "PCI"),
    ]
    assert safe(*records).status is Status.OK


def test_stream_safe_paired_bluetooth_device_gets_the_bluetooth_step():
    record = made_by(
        "Microsoft", "Robin's Buds", "MEDIA", "Error", 10, "BTHENUM"
    )
    (item,) = safe(record).findings
    assert item.title == "A Bluetooth device has a driver problem"
    assert any("Bluetooth is switched on" in step for step in item.do)


def test_hiding_off_ignores_the_manufacturer_and_names_the_device():
    record = made_by(
        "MediaTek, Inc.", "Example Adapter", "Net", "Error", 31, "PCI"
    )
    (item,) = shown(ok([record])).findings
    assert item.title == "A device has a driver problem: Example Adapter"
    assert item.found == (
        "Windows reports a problem (problem code 31) with a device of type "
        "Net, called Example Adapter."
    )


def test_review_u5_an_image_class_scanner_is_an_imaging_device():
    # Review round 4 (U5): Windows' Image class holds scanners as well as
    # cameras, so it is not called a camera.
    record = made_by(
        "Epson", "Epson Perfection V39", "Image", "Error", 28, "USB"
    )
    (item,) = safe(record).findings
    assert item.title == "An Epson imaging device has no driver installed"
    assert "camera" not in item.found


def test_an_image_class_device_with_no_known_maker_reads_an_imaging_device():
    record = made_by(None, "Scanner", "Image", "Error", 10, "USB")
    (item,) = safe(record).findings
    assert item.title == "An imaging device has a driver problem"


@pytest.mark.parametrize("problem", ["472910", 10**12, -5, 100])
def test_stream_safe_shows_no_number_outside_the_windows_codes(problem):
    record = made_by("Intel", "A", "Net", "Error", problem, "PCI")
    (item,) = safe(record).findings
    assert (
        item.found
        == "Windows reports a problem with an Intel network adapter."
    )


def test_review_11_a_disabled_device_is_not_called_working():
    webcam = device("Example Camera", "Camera", "Error", "CM_PROB_DISABLED")
    result = shown(ok([webcam]))
    assert result.status is Status.OK
    assert result.findings == ()
    assert result.ok_line == "No device driver problems found."
    assert "working" not in result.ok_line


def two_adapters(first, second):
    """Two Bluetooth adapters of one maker, with the given numeric codes."""
    return ok(
        [
            {
                **device(
                    f"Example Adapter {n}", "Bluetooth", "Error", bus="USB"
                ),
                "manufacturer": "MediaTek, Inc.",
                "problem": "CM_PROB_OTHER_NAME",
                "code": code,
            }
            for n, code in enumerate((first, second))
        ]
    )


def test_same_maker_and_kind_with_different_codes_are_two_findings():
    result = devices.evaluate(two_adapters(10, 31))
    assert len(result.findings) == 2
    found = [item.found for item in result.findings]
    assert any("problem code 10" in text for text in found)
    assert any("problem code 31" in text for text in found)


def test_same_maker_and_kind_with_the_same_code_are_one_finding():
    (item,) = devices.evaluate(two_adapters(31, 31)).findings
    assert item.title.startswith("2 MediaTek Bluetooth adapters")
    assert "problem code 31" in item.found


@pytest.mark.parametrize(
    "bad_code", [-1, 58, 10**12, 31.0, "31", True, None, ["31"]]
)
def test_a_code_that_is_not_valid_counts_as_no_code(bad_code):
    (item,) = devices.evaluate(two_adapters(bad_code, None)).findings
    assert item.title.startswith("2 MediaTek Bluetooth adapters")
    assert "problem code" not in item.found
    assert not any(char.isdigit() for char in item.found.replace("2", ""))


def test_review_r14_2_a_code_the_collector_rejected_is_shown_in_no_mode():
    # Review round 14 (R14-2): an adapter reported code 58 in both
    # problem fields; the collector rejected the number, and the rules
    # read "58" back from the text field when names were shown.
    failed = device("Example Adapter", "Net", "Error", "58", code=None)
    quiet = device("Example Adapter", "Net", None, "58", code=None)
    result = devices.evaluate(ok([failed]))
    quiet_result = devices.evaluate(ok([quiet]))
    for hidden in (True, False):
        shown_result = result.shown(hidden=hidden)
        (item,) = shown_result.findings
        assert item.severity is Severity.WARN
        assert "driver problem" in item.title
        texts = all_texts(shown_result)
        assert not any("58" in text for text in texts)
        assert not any("problem code" in text for text in texts)
        assert quiet_result.shown(hidden=hidden).findings == ()
