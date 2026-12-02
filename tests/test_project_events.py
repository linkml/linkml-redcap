"""Longitudinal projects: events merge into one record and return to their rows."""

from __future__ import annotations

import pytest

from linkml_redcap.project import Instrument, event_rows, merge_events

INSTRUMENTS = (
    Instrument("baseline", "Baseline", "baseline", False, ("sex",), ("sex",)),
    Instrument("visit", "Visit", "visit", True, ("weight",), ("weight",)),
    Instrument("status", "Status", "status", False, ("alive",), ("alive",)),
)
TEMPLATE = {
    "record_id": "",
    "redcap_repeat_instrument": "",
    "redcap_repeat_instance": "",
    "sex": "",
    "weight": "",
    "alive": "",
}


def _row(event, **fields):
    return {**TEMPLATE, "record_id": "1", "redcap_event_name": event, **fields}


def test_a_classic_export_is_left_alone():
    rows = [{**TEMPLATE, "record_id": "1", "sex": "f"}]
    assert merge_events(rows, INSTRUMENTS) == rows


def test_a_repeating_instrument_becomes_one_element_per_event():
    rows = [_row("baseline_arm_1", sex="f", weight="60"), _row("year_1_arm_1", weight="62")]
    merged = merge_events(rows, INSTRUMENTS)
    base, *elements = merged
    assert base["sex"] == "f" and "redcap_event_name" not in base
    assert [
        (e["redcap_event_name"], e["redcap_repeat_instrument"], e["redcap_repeat_instance"])
        for e in elements
    ] == [("baseline_arm_1", "visit", 1), ("year_1_arm_1", "visit", 2)]


def test_an_instrument_of_several_events_that_is_not_repeating_is_reported():
    rows = [_row("baseline_arm_1", alive="yes"), _row("year_1_arm_1", alive="no")]
    with pytest.warns(UserWarning, match="status"):
        base, earlier = merge_events(rows, INSTRUMENTS)
    assert base["alive"] == "no"
    assert (earlier["redcap_event_name"], earlier["alive"]) == ("baseline_arm_1", "yes")


def test_every_entry_returns_to_the_row_of_its_event():
    record = {
        "record_id": "1",
        "baseline": {"sex": "f"},
        "repeated_elements": [
            {
                "redcap_repeat_instrument": "visit",
                "redcap_repeat_instance": 1,
                "redcap_event_name": "baseline_arm_1",
                "visit": {"weight": "60"},
            },
            {
                "redcap_repeat_instrument": "visit",
                "redcap_repeat_instance": 2,
                "redcap_event_name": "year_1_arm_1",
                "visit": {"weight": "62"},
            },
        ],
    }
    schedule = {
        "baseline_arm_1": {"baseline": False, "visit": False},
        "year_1_arm_1": {"visit": False},
    }
    rows = event_rows(record, INSTRUMENTS, TEMPLATE, schedule)
    assert [(r["redcap_event_name"], r["sex"], r["weight"]) for r in rows] == [
        ("baseline_arm_1", "f", "60"),
        ("year_1_arm_1", "", "62"),
    ]
    assert all(r["redcap_repeat_instrument"] == "" for r in rows)


def test_an_unscheduled_non_repeating_instrument_cannot_be_placed():
    record = {
        "record_id": "1",
        "status": {"alive": "yes"},
        "repeated_elements": [
            {
                "redcap_repeat_instrument": "visit",
                "redcap_repeat_instance": 1,
                "redcap_event_name": "a",
                "visit": {"weight": "60"},
            }
        ],
    }
    with pytest.raises(ValueError, match="status is scheduled in 2 events"):
        event_rows(record, INSTRUMENTS, TEMPLATE, {"a": {"status": False}, "b": {"status": False}})
