"""Events of a longitudinal export merged into one record."""

from __future__ import annotations

from linkml_redcap.record import group_flat_records, ungroup_records

ROWS = [
    {
        "record_id": "1",
        "redcap_event_name": "baseline_arm_1",
        "redcap_repeat_instrument": "",
        "redcap_repeat_instance": "",
        "sex": "f",
        "weight": "",
    },
    {
        "record_id": "1",
        "redcap_event_name": "baseline_arm_1",
        "redcap_repeat_instrument": "visit",
        "redcap_repeat_instance": 1,
        "sex": "",
        "weight": "60",
    },
    {
        "record_id": "1",
        "redcap_event_name": "year_1_arm_1",
        "redcap_repeat_instrument": "visit",
        "redcap_repeat_instance": 1,
        "sex": "",
        "weight": "62",
    },
]


def test_merged_events_stay_on_their_repeated_elements():
    (record,) = group_flat_records(ROWS, drop_empty=True)
    assert "redcap_event_name" not in record
    assert [(e["redcap_event_name"], e["weight"]) for e in record["repeated_elements"]] == [
        ("baseline_arm_1", "60"),
        ("year_1_arm_1", "62"),
    ]


def test_each_repeated_element_returns_to_its_event():
    rows = ungroup_records(group_flat_records(ROWS, drop_empty=True))
    assert [row.get("redcap_event_name") for row in rows[1:]] == ["baseline_arm_1", "year_1_arm_1"]


def test_event_aware_grouping_is_unchanged():
    records = group_flat_records(ROWS, event_aware=True, drop_empty=True)
    assert [record["redcap_event_name"] for record in records] == ["baseline_arm_1", "year_1_arm_1"]
    assert all("redcap_event_name" not in e for r in records for e in r["repeated_elements"])
