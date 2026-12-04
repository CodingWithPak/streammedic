"""A device's maker: matched against a fixed list, printed in its spelling."""

import pytest

from streammedic import devicemaker


@pytest.mark.parametrize(
    "manufacturer",
    [
        "MediaTek, Inc.",
        "mediatek, inc.",
        "MEDIATEK INC",
        "MediaTek",
        "  MediaTek Inc. (Robin's lab)  ",
        "Robin's MediaTek dongle",
        "Generic/MediaTek",
    ],
)
def test_mediatek_in_any_case_and_any_surrounding_text(manufacturer):
    assert devicemaker.maker_of(manufacturer) == "MediaTek"


def test_a_maker_next_to_other_text_gives_the_maker_and_nothing_else():
    assert devicemaker.maker_of("Intel Corporation - John's lab") == "Intel"


@pytest.mark.parametrize(
    ("manufacturer", "maker"),
    [
        ("Advanced Micro Devices, Inc.", "AMD"),
        ("NVIDIA", "NVIDIA"),
        ("Realtek Semiconductor Corp.", "Realtek"),
        ("Qualcomm Atheros Communications Inc.", "Qualcomm"),
        ("ASUSTeK Computer Inc.", "ASUS"),
        ("Hewlett-Packard", "HP"),
        ("Micro-Star International", "MSI"),
        ("SK hynix", "SK hynix"),
        ("Logitech", "Logitech"),
    ],
)
def test_other_spellings_give_the_table_spelling(manufacturer, maker):
    assert devicemaker.maker_of(manufacturer) == maker


@pytest.mark.parametrize(
    "manufacturer",
    [
        "Intellectual Ventures",
        "intelrobin",
        "AMDX",
        "Mediatekish",
    ],
)
def test_a_maker_must_be_a_whole_word(manufacturer):
    assert devicemaker.maker_of(manufacturer) is None


@pytest.mark.parametrize(
    "manufacturer",
    [
        "Microsoft",
        "Microsoft Corporation",
        "(Standard system devices)",
        "(Standard USB Host Controller)",
        "Generic",
        "Generic USB Hub",
        "",
        "   ",
        "Robin's Lab",
        None,
        5,
        ["Intel"],
    ],
)
def test_generic_unknown_or_missing_values_give_no_maker(manufacturer):
    assert devicemaker.maker_of(manufacturer) is None


def test_an_underscore_separates_words():
    assert devicemaker.maker_of("NVIDIA_robin") == "NVIDIA"


def test_common_words_need_their_company_word_too():
    assert devicemaker.maker_of("connected via USB") is None
    assert devicemaker.maker_of("VIA Technologies, Inc.") == "VIA"
    assert devicemaker.maker_of("a creative setup") is None
    assert devicemaker.maker_of("Creative Technology Ltd") == "Creative"


def test_the_first_maker_in_the_text_wins():
    assert devicemaker.maker_of("Realtek on Intel") == "Realtek"
    assert devicemaker.maker_of("Intel on Realtek") == "Intel"


def test_ten_thousand_characters_are_handled():
    assert devicemaker.maker_of("x" * 10_000 + " Intel") == "Intel"
    assert devicemaker.maker_of("x" * 10_000) is None


def test_microsoft_is_not_a_known_maker():
    # On a device it almost always means a generic Windows driver.
    assert "Microsoft" not in devicemaker.MAKER_NAMES


def test_the_spellings_are_unique_and_plain():
    names = devicemaker.MAKER_NAMES
    assert len(names) == len(set(names))
    for name in names:
        assert name == name.strip() and name.isprintable()
        assert all(char.isalnum() or char == " " for char in name), name
