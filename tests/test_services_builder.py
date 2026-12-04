"""Holds the services test builder to the real services command.

``builders.service_failure`` writes the records the rule tests use. The
real command, run through real PowerShell on stub events laid out as
Windows writes them (``builders.SERVICE_PROPS``), must return the same
props, lengths and digests, so the rule tests cannot drift from what
the command returns.
"""

import pytest
from builders import SERVICE_PROPS, service_failure
from test_command_boundary import _events, ps_text, pytestmark  # noqa: F401
from test_command_boundary import run_with

from streammedic.collectors import services as collector
from streammedic.textlimit import MAX_TEXT_CHARS

NAMES = [
    "Example Service",
    "  Padded Name\t ",
    "UPPER and lower",
    "x" * (MAX_TEXT_CHARS + 25),
    "Odd\u00a0Name\u00a0",
    "",
]


def stub_event(event_id, name):
    values = SERVICE_PROPS[event_id](name)
    properties = ",".join(
        "[pscustomobject]@{Value=" + ps_text(value) + "}" for value in values
    )
    return (
        "[pscustomobject]@{TimeCreated=[datetime]'2026-11-10';"
        f"Id={event_id};Properties=@({properties})}}"
    )


@pytest.mark.parametrize("event_id", sorted(SERVICE_PROPS))
@pytest.mark.parametrize("name", NAMES, ids=range(len(NAMES)))
def test_the_builder_returns_what_the_command_returns(event_id, name):
    stub = _events("@(" + stub_event(event_id, name) + ")")
    result = collector.collect(runner=run_with(stub))
    assert result.ok, result.reason
    (record,) = result.records
    built = service_failure(name, event_id=event_id)
    for key in ("id", "props", "lens", "ids"):
        assert record[key] == built[key], key


def test_the_builder_covers_every_event_the_command_asks_for():
    assert tuple(sorted(SERVICE_PROPS)) == tuple(sorted(collector.EVENT_IDS))
