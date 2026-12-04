"""Incident correlation: records of different kinds about one event."""

from datetime import datetime, timedelta

from streammedic.rules.incidents import incidents

START = datetime(2026, 11, 5, 9, 0)


def at(minutes):
    return START + timedelta(minutes=minutes)


def test_no_records_give_no_incidents():
    assert incidents([], window_minutes=10) == []


def test_different_kinds_close_together_are_one_incident():
    groups = incidents([(41, at(0)), (6008, at(2))], window_minutes=10)
    assert len(groups) == 1
    assert {kind for kind, _ in groups[0]} == {41, 6008}


def test_records_of_the_same_kind_are_never_merged():
    records = [(41, at(0)), (41, at(8)), (41, at(16))]
    assert len(incidents(records, window_minutes=10)) == 3


def test_a_repeat_of_one_kind_starts_a_new_incident_for_the_next_kind():
    records = [(41, at(0)), (41, at(3)), (6008, at(4))]
    groups = incidents(records, window_minutes=10)
    assert [[kind for kind, _ in group] for group in groups] == [
        [41],
        [41, 6008],
    ]


def test_different_kinds_far_apart_are_separate():
    groups = incidents([(41, at(0)), (6008, at(30))], window_minutes=10)
    assert len(groups) == 2


def test_records_are_taken_in_time_order():
    groups = incidents([(6008, at(5)), (41, at(0))], window_minutes=10)
    assert [[kind for kind, _ in group] for group in groups] == [[41, 6008]]
