from datetime import datetime, timedelta

import polars as pl
import pytest

from src_strategy.configs.pulmonarydysfunction import (
    PulmonaryDysfunctionConfig,
    PulmonaryTerminationCriterionName,
)
from src_strategy.events.pulmonarydysfunction import (
    build_pulmonary_state_segments,
    build_pulmonary_state_timeline,
)


START = datetime(2026, 1, 1)


def _events(
    rows: list[tuple[int, float, str, str | None]],
) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "EncounterEpicCsn": [row[0] for row in rows],
            "Event_DateTime": [
                START + timedelta(hours=row[1]) for row in rows
            ],
            "Event_ID": list(range(100, 100 + len(rows))),
            "Type": ["Flowsheet"] * len(rows),
            "Event_Grouper": [row[2] for row in rows],
            "Value": [row[3] for row in rows],
        },
        schema_overrides={"Event_ID": pl.Int64},
    )


def _pf_events(
    rows: list[tuple[int, float, float | None, str]],
) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "EncounterEpicCsn": [row[0] for row in rows],
            "pf_ratio": [row[2] for row in rows],
            "pf_ratio_time": [
                START + timedelta(hours=row[1]) for row in rows
            ],
            "pf_pair_status": [row[3] for row in rows],
            "pf_pao2_event_id": [
                1000 + (2 * index) for index in range(len(rows))
            ],
            "pf_fio2_event_id": [
                1001 + (2 * index) for index in range(len(rows))
            ],
        },
        schema_overrides={
            "EncounterEpicCsn": pl.Int64,
            "pf_ratio": pl.Float64,
            "pf_ratio_time": pl.Datetime,
            "pf_pair_status": pl.String,
            "pf_pao2_event_id": pl.Int64,
            "pf_fio2_event_id": pl.Int64,
        },
    )


def test_state_is_unknown_then_persists_from_start_to_termination() -> None:
    events = _events(
        [
            (1, 0, "Unrelated", None),
            (1, 1, "Vent on Documentation", None),
            (1, 3, "Vent off Documentation", None),
            (1, 4, "Unrelated", None),
        ]
    )

    segments = build_pulmonary_state_segments(events, _pf_events([]))

    assert segments["segment_start"].to_list() == [
        START,
        START + timedelta(hours=1),
        START + timedelta(hours=3),
    ]
    assert segments["segment_end"].to_list() == [
        START + timedelta(hours=1),
        START + timedelta(hours=3),
        START + timedelta(hours=4),
    ]
    assert segments["pulmonary_dysfunction_flag"].to_list() == [None, 1, 0]


def test_simultaneous_termination_wins_and_retains_both_types() -> None:
    events = _events(
        [
            (1, 0, "Unrelated", None),
            (1, 1, "Vent on Documentation", None),
            (1, 1, "Vent off Documentation", None),
            (1, 2, "Unrelated", None),
        ]
    )

    timeline = build_pulmonary_state_timeline(events, _pf_events([]))
    transition = timeline.filter(
        pl.col("pulmonary_state_time") == START + timedelta(hours=1)
    )

    assert transition["pulmonary_dysfunction_flag"].to_list() == [0]
    assert transition["pulmonary_transition_type"].to_list() == [[
        "vent_documentation_start",
        "vent_documentation_termination",
    ]]
    assert transition["pulmonary_transition_event_ids"].to_list() == [[101, 102]]


def test_continuation_values_do_not_create_transitions() -> None:
    events = _events(
        [
            (1, 0, "Unrelated", None),
            (1, 1, "Vent on Documentation", None),
            (1, 2, "Vent On/Off", "Extubation not ordered"),
            (1, 3, "Vent On/Off", "Do not Extubate Patient"),
            (
                1,
                4,
                "Vent On/Off",
                "Do not Extubate Patient, Resume Ordered Settings",
            ),
            (1, 5, "Unrelated", None),
        ]
    )

    timeline = build_pulmonary_state_timeline(events, _pf_events([]))

    assert timeline["pulmonary_state_time"].to_list() == [
        START,
        START + timedelta(hours=1),
        START + timedelta(hours=5),
    ]
    assert timeline["pulmonary_dysfunction_flag"].to_list() == [None, 1, 1]


def test_vent_onoff_phase4_start_and_termination_values() -> None:
    config = PulmonaryDysfunctionConfig()

    for value in config.vent_onoff.start_values:
        timeline = build_pulmonary_state_timeline(
            _events(
                [
                    (1, 0, "Unrelated", None),
                    (1, 1, "Vent On/Off", value),
                    (1, 2, "Unrelated", None),
                ]
            ),
            _pf_events([]),
        )
        assert timeline["pulmonary_dysfunction_flag"].to_list() == [None, 1, 1]

    for value in [*config.vent_onoff.termination_values, None]:
        timeline = build_pulmonary_state_timeline(
            _events(
                [
                    (1, 0, "Vent on Documentation", None),
                    (1, 1, "Vent On/Off", value),
                    (1, 2, "Unrelated", None),
                ]
            ),
            _pf_events([]),
        )
        assert timeline["pulmonary_dysfunction_flag"].to_list() == [1, 0, 0]


@pytest.mark.parametrize("value", ["Z99.11", "Z93.0", "$ Home Vent Used"])
def test_exclusion_forces_zero_for_entire_encounter(value: str) -> None:
    grouper = "Vent On/Off" if value.startswith("$") else "Problem List"
    events = _events(
        [
            (1, 0, "Unrelated", None),
            (1, 1, "Vent on Documentation", None),
            (1, 2, grouper, value),
            (1, 3, "Unrelated", None),
        ]
    )

    timeline = build_pulmonary_state_timeline(events, _pf_events([]))

    assert timeline["pulmonary_dysfunction_flag"].to_list() == [0, 0, 0]
    assert timeline["pulmonary_exclusion_flag"].to_list() == [1, 1, 1]


def test_pf_ratio_recovery_does_not_terminate_state_by_default() -> None:
    events = _events(
        [(1, 0, "Unrelated", None), (1, 4, "Unrelated", None)]
    )
    pf_events = _pf_events(
        [(1, 1, 199.9, "paired"), (1, 3, 200.1, "paired")]
    )

    segments = build_pulmonary_state_segments(events, pf_events)

    assert segments["pulmonary_dysfunction_flag"].to_list() == [None, 1]
    assert segments["pulmonary_transition_type"].to_list() == [
        None,
        ["pf_ratio_start"],
    ]


def test_pf_ratio_recovery_terminates_state_when_explicitly_enabled() -> None:
    config = PulmonaryDysfunctionConfig(
        selected_termination=list(PulmonaryTerminationCriterionName)
    )
    events = _events(
        [(1, 0, "Unrelated", None), (1, 4, "Unrelated", None)]
    )
    pf_events = _pf_events(
        [(1, 1, 199.9, "paired"), (1, 3, 200.1, "paired")]
    )

    segments = build_pulmonary_state_segments(
        events,
        pf_events,
        config=config,
    )

    assert segments["pulmonary_dysfunction_flag"].to_list() == [None, 1, 0]
    assert segments["pulmonary_transition_type"].to_list() == [
        None,
        ["pf_ratio_start"],
        ["pf_ratio_termination"],
    ]


def test_non_rebreather_support_terminates_state() -> None:
    events = _events(
        [
            (1, 0, "Unrelated", None),
            (1, 1, "Vent on Documentation", None),
            (1, 2, "O2 Delivery Non-Rebreather Mask", "nonrebreather mask"),
            (1, 3, "Unrelated", None),
        ]
    )

    segments = build_pulmonary_state_segments(events, _pf_events([]))

    assert segments["pulmonary_dysfunction_flag"].to_list() == [None, 1, 0]
    assert segments["pulmonary_transition_type"].to_list() == [
        None,
        ["vent_documentation_start"],
        ["o2_delivery_termination"],
    ]


def test_high_flow_starts_and_does_not_terminate_pulmonary_state() -> None:
    events = _events(
        [
            (1, 0, "Unrelated", None),
            (1, 1, "O2 Delivery High-Flow", "high-flow nasal cannula"),
            (1, 2, "O2 Delivery High-Flow", "high-flow mask"),
            (1, 3, "Unrelated", None),
        ]
    )

    segments = build_pulmonary_state_segments(events, _pf_events([]))

    assert segments["pulmonary_dysfunction_flag"].to_list() == [None, 1, 1]
    assert segments["pulmonary_transition_type"].to_list() == [
        None,
        ["high_flow_o2_start"],
        ["high_flow_o2_start"],
    ]


def test_nighttime_bipap_starts_at_exactly_24_hours_if_uninterrupted() -> None:
    events = _events(
        [
            (1, 19, "Unrelated", None),
            (1, 20, "O2 Delivery Mechanical Ventilation", "BiPAP"),
            (1, 43.99, "Unrelated", None),
            (1, 44, "Unrelated", None),
            (1, 46, "Unrelated", None),
        ]
    )

    timeline = build_pulmonary_state_timeline(events, _pf_events([]))

    threshold = timeline.filter(
        pl.col("pulmonary_state_time") == START + timedelta(hours=44)
    )
    assert threshold["pulmonary_dysfunction_flag"].to_list() == [1]
    assert threshold["pulmonary_transition_type"].to_list() == [[
        "bipap_cpap_24h_start"
    ]]
    assert threshold["pulmonary_transition_event_ids"].to_list() == [[101]]


def test_nighttime_cpap_does_not_qualify_if_terminated_before_24_hours() -> None:
    events = _events(
        [
            (1, 19, "Unrelated", None),
            (1, 20, "O2 Delivery Mechanical Ventilation", "CPAP"),
            (1, 43, "O2 Delivery Room Air", None),
            (1, 46, "Unrelated", None),
        ]
    )

    timeline = build_pulmonary_state_timeline(events, _pf_events([]))

    assert "bipap_cpap_24h_start" not in {
        transition_type
        for types in timeline["pulmonary_transition_type"].drop_nulls()
        for transition_type in types
    }


def test_termination_at_24_hours_retains_start_evidence_but_wins_state() -> None:
    events = _events(
        [
            (1, 19, "Unrelated", None),
            (1, 20, "O2 Delivery Mechanical Ventilation", "BiPAP"),
            (1, 44, "O2 Delivery Room Air", None),
            (1, 46, "Unrelated", None),
        ]
    )

    timeline = build_pulmonary_state_timeline(events, _pf_events([]))
    threshold = timeline.filter(
        pl.col("pulmonary_state_time") == START + timedelta(hours=44)
    )

    assert threshold["pulmonary_dysfunction_flag"].to_list() == [0]
    assert threshold["pulmonary_transition_type"].to_list() == [[
        "bipap_cpap_24h_start",
        "o2_delivery_termination",
    ]]
    assert threshold["pulmonary_transition_event_ids"].to_list() == [[101, 102]]


def test_pf_ratio_exactly_200_creates_no_transition() -> None:
    events = _events(
        [(1, 0, "Unrelated", None), (1, 2, "Unrelated", None)]
    )

    segments = build_pulmonary_state_segments(
        events,
        _pf_events([(1, 1, 200.0, "paired")]),
    )

    assert segments["pulmonary_dysfunction_flag"].to_list() == [None]
    assert segments["pulmonary_transition_time"].to_list() == [None]


def test_state_rejects_missing_event_or_pf_columns() -> None:
    events = _events([(1, 0, "Unrelated", None)])

    with pytest.raises(ValueError, match="Value"):
        build_pulmonary_state_timeline(events.drop("Value"), _pf_events([]))

    with pytest.raises(ValueError, match="pf_pair_status"):
        build_pulmonary_state_timeline(
            events,
            _pf_events([]).drop("pf_pair_status"),
        )
