"""The class check for the event numbers and field positions in commands.

Each collector writes its PowerShell command as one literal string, and
defines the event numbers and field positions the command uses as named
constants beside it. The rules import those constants. Nothing joins the
literal text to the constants but this test: it reads the numbers out of
the command text and fails when they differ.

The collectors are found by walking the package, so a new collector that
filters by event number is held to the rule without anyone listing it.
"""

import importlib
import pkgutil
import re
import tokenize
from pathlib import Path

import pytest

from streammedic import collectors, rules
from streammedic.collectors import crashes, services

# An ``Id`` key with a list of event numbers, as in a filter hash table.
# PowerShell ignores case in the key and allows white space around the
# equals sign and the commas, so this does too: a filter is found however
# it is spaced or cased. The key may also be quoted, with single or double
# quotes that match (``'Id'=2005``, ``"Id"=2005``). (``Id=[int]$_.Id`` in
# an output object is not a filter and is not matched.)
ID_KEY = re.compile(
    r"""(?:(['"])Id\1|\bId)\s*=\s*(?P<numbers>[0-9][0-9,\s]*)""",
    re.IGNORECASE,
)


def collector_modules():
    return [
        importlib.import_module(f"{collectors.__name__}.{info.name}")
        for info in pkgutil.iter_modules(collectors.__path__)
    ]


def numbers_in(command):
    """Every event-number list in ``command``, in order of appearance."""
    return tuple(
        tuple(int(n) for n in found["numbers"].split(","))
        for found in ID_KEY.finditer(command)
    )


def filtering_modules():
    return [m for m in collector_modules() if ID_KEY.search(m.COMMAND)]


@pytest.mark.parametrize(
    "spelling,numbers",
    [
        ("Id=2004", ((2004,),)),
        ("Id = 2004", ((2004,),)),
        ("Id =2004", ((2004,),)),
        ("id=41, 1001,6008", ((41, 1001, 6008),)),
        ("ID = 7000 ,7009", ((7000, 7009),)),
        ("'Id'=2005", ((2005,),)),
        ('"Id"=2005', ((2005,),)),
        ("'id' = 41,1001", ((41, 1001),)),
        ('"ID" =7000', ((7000,),)),
    ],
)
def test_a_filter_is_found_however_it_is_spaced_or_cased(spelling, numbers):
    # PowerShell reads all of these as the same hash table key and value.
    command = "Read-Log @{LogName='System';" + spelling + ";StartTime=$s} 5"
    assert numbers_in(command) == numbers


def test_a_command_spelled_with_spaces_is_still_compared():
    # A scratch copy of a real command with the filter written
    # ``Id = 2004``: it is still found, and a wrong number still fails.
    from streammedic.collectors import disk_memory

    spaced = disk_memory.COMMAND.replace("Id=2004", "Id = 2004")
    assert spaced != disk_memory.COMMAND
    assert ID_KEY.search(spaced)
    assert numbers_in(spaced) == tuple(disk_memory.EVENT_QUERIES)
    assert numbers_in(spaced.replace("2004", "2005")) != tuple(
        disk_memory.EVENT_QUERIES
    )


@pytest.mark.parametrize("quote", ["'", '"'])
def test_a_quoted_key_with_a_wrong_number_is_still_caught(quote):
    # A scratch copy of a real command with the key quoted and the
    # number changed: it is still found, and the mismatch is seen.
    from streammedic.collectors import disk_memory

    quoted = disk_memory.COMMAND.replace("Id=2004", f"{quote}Id{quote}=2005")
    assert quoted != disk_memory.COMMAND
    assert ID_KEY.search(quoted)
    assert numbers_in(quoted) == ((2005,),)
    assert numbers_in(quoted) != tuple(disk_memory.EVENT_QUERIES)


@pytest.mark.parametrize(
    "text", ["'Id\"=2004", "$_.Id=[int]5", "Ids=2004", "'Idx'=2004"]
)
def test_what_is_not_an_id_key_is_not_matched(text):
    assert numbers_in(f"@{{{text}}}") == ()


def test_the_walk_finds_every_collector_that_filters_by_event_number():
    names = {m.__name__.rsplit(".", 1)[-1] for m in filtering_modules()}
    assert {"crashes", "services", "disk_memory"} <= names


@pytest.mark.parametrize(
    "module", filtering_modules(), ids=lambda m: m.__name__.rsplit(".", 1)[-1]
)
def test_the_event_numbers_in_the_command_are_the_named_constants(module):
    assert hasattr(module, "EVENT_QUERIES"), (
        f"{module.__name__} filters by event number but names no "
        "EVENT_QUERIES for the test to compare with"
    )
    assert numbers_in(module.COMMAND) == tuple(module.EVENT_QUERIES)


def test_the_services_property_count_in_the_command_is_the_constant():
    found = re.findall(r"Select-Object -First (\d+)", services.COMMAND)
    assert found == [str(services.PROPERTY_COUNT)]


def test_every_services_name_position_is_inside_the_returned_properties():
    assert set(services.NAME_POSITION) == set(services.EVENT_IDS)
    assert all(
        0 <= position < services.PROPERTY_COUNT
        for position in services.NAME_POSITION.values()
    )


def test_the_crashes_command_reads_each_path_from_its_known_position():
    # Written out as literals: Application Error (1000) keeps the path in
    # property 10 and Application Hang (1002) in property 5.
    assert "$i=@{1000=10;1002=5}[[int]$_.Id]" in crashes.COMMAND
    assert crashes.APP_PATH_PROPERTY == {1000: 10, 1002: 5}


def test_the_rules_hold_no_second_copy_of_a_collector_number():
    from streammedic.rules import crashes as crash_rules
    from streammedic.rules import services as service_rules

    assert service_rules.NAME_POSITION is services.NAME_POSITION
    assert service_rules.START_TIMEOUT_EVENT == services.START_TIMEOUT_EVENT
    assert crash_rules.BLUE_SCREEN_EVENT == crashes.BLUE_SCREEN_EVENT
    assert crash_rules.APP_CRASH_EVENT == crashes.APP_CRASH_EVENT
    assert set(crash_rules.SHUTDOWN_PROVIDERS) == {
        crashes.KERNEL_POWER_EVENT,
        crashes.DIRTY_SHUTDOWN_EVENT,
    }


def test_no_rules_file_writes_an_event_number_as_a_bare_number():
    known = set()
    for module in filtering_modules():
        for query in module.EVENT_QUERIES:
            known.update(query)
    rules_folder = Path(rules.__path__[0])
    for path in sorted(rules_folder.glob("*.py")):
        with path.open("rb") as handle:
            for token in tokenize.tokenize(handle.readline):
                if token.type == tokenize.NUMBER and token.string.isdigit():
                    assert int(token.string) not in known, (
                        f"{path.name} line {token.start[0]} writes the "
                        f"event number {token.string}; import the "
                        "collector's constant"
                    )
