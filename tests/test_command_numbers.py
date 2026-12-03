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

from pchealth import collectors, rules
from pchealth.collectors import crashes, services

ID_LIST = re.compile(r"\bId=([0-9][0-9,]*)")


def collector_modules():
    return [
        importlib.import_module(f"{collectors.__name__}.{info.name}")
        for info in pkgutil.iter_modules(collectors.__path__)
    ]


def numbers_in(command):
    """Every event-number list in ``command``, in order of appearance."""
    return tuple(
        tuple(int(n) for n in found.split(","))
        for found in ID_LIST.findall(command)
    )


def filtering_modules():
    return [m for m in collector_modules() if ID_LIST.search(m.COMMAND)]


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


def test_the_crashes_path_positions_in_the_command_are_the_constants():
    found = re.findall(r"\$i=@\{([^}]*)\}\[\[int\]\$_\.Id\]", crashes.COMMAND)
    assert len(found) == 1
    positions = {
        int(event): int(at)
        for event, at in (pair.split("=") for pair in found[0].split(";"))
    }
    assert positions == crashes.APP_PATH_PROPERTY


def test_the_rules_hold_no_second_copy_of_a_collector_number():
    from pchealth.rules import crashes as crash_rules
    from pchealth.rules import services as service_rules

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
