from datetime import datetime, timedelta

import polars as pl
import pytest

from src_strategy.configs.suspected_infection import (
    SuspectedInfectionConfig,
    SuspectedInfectionCriterionName,
)
from src_strategy.events.sepsis import build_infection_anchors, build_sepsis1_associations
from src_strategy.events.suspected_infection import (
    build_suspected_infection_pipeline,
)


BASE_TIME = datetime(2026, 1, 1, 12)


def antibiotic_events(order_hour, administration_hours, culture_hour):
    rows = [(order_hour, 10, "Medication Order", "IV Antibiotics")]
    rows += [(hour, 10, "Medication Administration", "IV Antibiotics")
             for hour in administration_hours]
    rows += [(culture_hour, 20, "Procedure Order", "Blood Culture Order")]
    return pl.DataFrame({
        "EncounterEpicCsn": [1] * len(rows),
        "Event_DateTime": [BASE_TIME + timedelta(hours=r[0]) for r in rows],
        "Event_ID": [r[1] for r in rows],
        "Type": [r[2] for r in rows],
        "Event_Grouper": [r[3] for r in rows],
        "Event_Name": [r[2] for r in rows],
        "Value": [None] * len(rows),
    })


@pytest.mark.parametrize("order_hour", [-1, 0])
def test_shared_order_retains_distinct_administrations_and_equal_time_anchors(order_hour):
    config = SuspectedInfectionConfig(
        selected=[SuspectedInfectionCriterionName.ANTIBIOTIC_CULTURE]
    )
    events = antibiotic_events(order_hour, [0, 12, 12], 1)
    pipeline = build_suspected_infection_pipeline(config)
    evidence = pipeline.process(events)
    anchors = build_infection_anchors(evidence)
    assert evidence.height == 6  # Duplicate administration row does not add a pair.
    assert evidence["infection_association_id"].n_unique() == 2
    assert anchors.height == 4  # One order, two administrations, one culture.
    assert anchors.filter(pl.col("criterion") == "iv_dt").height == 1
    admins = anchors.filter(pl.col("criterion") == "admin_dt")
    assert admins.height == 2
    assert admins["infect_dt"].to_list() == [BASE_TIME, BASE_TIME + timedelta(hours=12)]
    assert admins["criterion_met_dt"].to_list() == [
        BASE_TIME + timedelta(hours=1), BASE_TIME + timedelta(hours=12)
    ]
    assert evidence.filter(pl.col("criterion") == "iv_dt")["criterion_met_dt"].unique().to_list() == [BASE_TIME + timedelta(hours=1)]
    assert pipeline.process(events.reverse()).equals(evidence)


def test_later_administration_can_qualify_when_first_dose_cannot():
    config = SuspectedInfectionConfig(
        selected=[SuspectedInfectionCriterionName.ANTIBIOTIC_CULTURE]
    )
    evidence = build_suspected_infection_pipeline(config).process(
        antibiotic_events(-1, [0, 100], 101)
    )
    assert evidence.height == 3
    assert evidence["admin_dt"].unique().to_list() == [BASE_TIME + timedelta(hours=100)]


def test_administration_anchor_alone_captures_sirs_inside_window():
    config = SuspectedInfectionConfig(
        selected=[SuspectedInfectionCriterionName.ANTIBIOTIC_CULTURE]
    )
    anchors = build_infection_anchors(
        build_suspected_infection_pipeline(config).process(
            antibiotic_events(-96, [0], -72)
        )
    )
    sirs_start = BASE_TIME + timedelta(hours=23)
    sirs = pl.DataFrame({
        "EncounterEpicCsn": [1],
        "sirs_episode_id": [1],
        "sirs_episode_start": [sirs_start],
        "sirs_episode_end": [sirs_start + timedelta(hours=1)],
        "sirs_episode_duration_minutes": [60.0],
        "effective_sirs_positive_flag": [1],
        "sirs_filter_applied": [False],
    })
    associations = build_sepsis1_associations(anchors, sirs, use_filtered_sirs=False)
    assert associations.height == 1
    assert associations["infect_dt"].to_list() == [BASE_TIME]
    assert associations["criterion"].to_list() == ["admin_dt"]
    old_anchors = anchors.filter(pl.col("criterion") != "admin_dt")
    assert build_sepsis1_associations(old_anchors, sirs, use_filtered_sirs=False).is_empty()


def test_one_antibiotic_and_three_cultures_create_five_unique_anchors() -> None:
    events = pl.DataFrame(
        {
            "EncounterEpicCsn": [1, 1, 1, 1, 1],
            "Event_DateTime": [
                BASE_TIME - timedelta(hours=1),
                BASE_TIME,
                BASE_TIME - timedelta(hours=72),
                BASE_TIME + timedelta(hours=1),
                BASE_TIME + timedelta(hours=24),
            ],
            "Event_ID": [10, 10, 20, 21, 22],
            "Type": [
                "Medication Order",
                "Medication Administration",
                "Procedure Order",
                "Procedure Order",
                "Procedure Order",
            ],
            "Event_Grouper": [
                "IV Antibiotics",
                "IV Antibiotics",
                "Blood Culture Order",
                "Blood Culture Order",
                "Blood Culture Order",
            ],
            "Event_Name": [
                "antibiotic order",
                "antibiotic administration",
                "culture 1",
                "culture 2",
                "culture 3",
            ],
            "Value": [None] * 5,
        }
    )
    config = SuspectedInfectionConfig(
        selected=[SuspectedInfectionCriterionName.ANTIBIOTIC_CULTURE]
    )

    evidence = build_suspected_infection_pipeline(config).process(events)
    anchors = build_infection_anchors(evidence)

    assert evidence.height == 9
    assert evidence["infection_association_id"].n_unique() == 3
    assert (
        evidence.group_by("infection_association_id")
        .len()["len"]
        .to_list()
        == [3, 3, 3]
    )
    assert evidence["infection_episode_id"].n_unique() == 5
    assert anchors.height == 5
    assert set(anchors["infect_dt"].to_list()) == {
        BASE_TIME - timedelta(hours=72),
        BASE_TIME - timedelta(hours=1),
        BASE_TIME,
        BASE_TIME + timedelta(hours=1),
        BASE_TIME + timedelta(hours=24),
    }

    antibiotic_rows = evidence.filter(pl.col("criterion") == "iv_dt")
    assert antibiotic_rows.height == 3
    assert antibiotic_rows["infection_episode_id"].n_unique() == 1
    assert antibiotic_rows["infect_dt"].unique().to_list() == [
        BASE_TIME - timedelta(hours=1)
    ]
    assert antibiotic_rows["infect_dt_source"].unique().to_list() == [
        "medication_order"
    ]


def test_one_lactate_and_three_cultures_create_four_unique_anchors() -> None:
    events = pl.DataFrame(
        {
            "EncounterEpicCsn": [1, 1, 1, 1],
            "Event_DateTime": [
                BASE_TIME,
                BASE_TIME - timedelta(hours=6),
                BASE_TIME,
                BASE_TIME + timedelta(hours=6),
            ],
            "Event_ID": [10, 20, 21, 22],
            "Type": ["Procedure Order"] * 4,
            "Event_Grouper": [
                "Lab",
                "Blood Culture Order",
                "Blood Culture Order",
                "Blood Culture Order",
            ],
            "Event_Name": [
                "LACTATE (LACTIC ACID) SERUM",
                "culture 1",
                "culture 2",
                "culture 3",
            ],
            "NumericValue": [None] * 4,
            "Value": [None] * 4,
        }
    )
    config = SuspectedInfectionConfig(
        selected=[SuspectedInfectionCriterionName.LACTATE_CULTURE]
    )

    evidence = build_suspected_infection_pipeline(config).process(events)
    anchors = build_infection_anchors(evidence)

    assert evidence.height == 6
    assert evidence["infection_association_id"].n_unique() == 3
    assert evidence["infection_episode_id"].n_unique() == 4
    assert anchors.height == 4
    assert set(anchors["infect_dt"].to_list()) == {
        BASE_TIME - timedelta(hours=6),
        BASE_TIME,
        BASE_TIME + timedelta(hours=6),
    }

    lactate_rows = evidence.filter(pl.col("criterion") == "lactate_dt")
    assert lactate_rows.height == 3
    assert lactate_rows["infection_episode_id"].n_unique() == 1
    assert lactate_rows["infect_dt"].unique().to_list() == [BASE_TIME]


def test_missing_antibiotic_order_uses_administration_anchor() -> None:
    culture_time = BASE_TIME + timedelta(hours=1)
    events = pl.DataFrame(
        {
            "EncounterEpicCsn": [1, 1],
            "Event_DateTime": [BASE_TIME, culture_time],
            "Event_ID": [10, 20],
            "Type": ["Medication Administration", "Procedure Order"],
            "Event_Grouper": ["IV Antibiotics", "Blood Culture Order"],
            "Event_Name": ["antibiotic administration", "culture"],
            "Value": [None, None],
        }
    )
    config = SuspectedInfectionConfig(
        selected=[SuspectedInfectionCriterionName.ANTIBIOTIC_CULTURE]
    )

    evidence = build_suspected_infection_pipeline(config).process(events)

    assert evidence.height == 2
    assert evidence.filter(pl.col("criterion") == "iv_dt").is_empty()
    antibiotic_row = evidence.filter(pl.col("criterion") == "admin_dt").row(
        0, named=True
    )
    assert antibiotic_row["infect_dt"] == BASE_TIME
    assert antibiotic_row["admin_dt"] == BASE_TIME
    assert antibiotic_row["infect_dt_source"] == "administration_fallback"


def test_one_culture_shared_by_two_antibiotics_is_one_unique_anchor() -> None:
    first_order = BASE_TIME - timedelta(hours=1)
    first_administration = BASE_TIME
    culture_time = BASE_TIME + timedelta(hours=1)
    second_order = BASE_TIME + timedelta(hours=1, minutes=30)
    second_administration = BASE_TIME + timedelta(hours=2)
    events = pl.DataFrame(
        {
            "EncounterEpicCsn": [1] * 5,
            "Event_DateTime": [
                first_order,
                first_administration,
                culture_time,
                second_order,
                second_administration,
            ],
            "Event_ID": [10, 10, 20, 30, 30],
            "Type": [
                "Medication Order",
                "Medication Administration",
                "Procedure Order",
                "Medication Order",
                "Medication Administration",
            ],
            "Event_Grouper": [
                "IV Antibiotics",
                "IV Antibiotics",
                "Blood Culture Order",
                "IV Antibiotics",
                "IV Antibiotics",
            ],
            "Event_Name": [
                "antibiotic order 1",
                "antibiotic administration 1",
                "culture",
                "antibiotic order 2",
                "antibiotic administration 2",
            ],
            "Value": [None] * 5,
        }
    )
    config = SuspectedInfectionConfig(
        selected=[SuspectedInfectionCriterionName.ANTIBIOTIC_CULTURE]
    )

    evidence = build_suspected_infection_pipeline(config).process(events)
    anchors = build_infection_anchors(evidence)
    culture_rows = evidence.filter(pl.col("criterion") == "culture_dt")

    assert evidence.height == 6
    assert evidence["infection_association_id"].n_unique() == 2
    assert evidence["infection_episode_id"].n_unique() == 5
    assert anchors.height == 5
    assert culture_rows.height == 2
    assert culture_rows["infection_episode_id"].n_unique() == 1
    assert culture_rows["criterion_met_dt"].unique().to_list() == [
        culture_time
    ]
    assert set(
        culture_rows["association_criterion_met_dt"].to_list()
    ) == {culture_time, second_administration}


def test_two_lactates_and_three_cultures_preserve_all_associations() -> None:
    events = pl.DataFrame(
        {
            "EncounterEpicCsn": [1] * 5,
            "Event_DateTime": [
                BASE_TIME,
                BASE_TIME + timedelta(hours=1),
                BASE_TIME - timedelta(hours=1),
                BASE_TIME + timedelta(minutes=30),
                BASE_TIME + timedelta(hours=2),
            ],
            "Event_ID": [10, 11, 20, 21, 22],
            "Type": ["Procedure Order"] * 5,
            "Event_Grouper": [
                "Lab",
                "Lab",
                "Blood Culture Order",
                "Blood Culture Order",
                "Blood Culture Order",
            ],
            "Event_Name": [
                "LACTATE (LACTIC ACID) SERUM",
                "LACTATE (LACTIC ACID) POC ABL",
                "culture 1",
                "culture 2",
                "culture 3",
            ],
            "NumericValue": [None] * 5,
            "Value": [None] * 5,
        }
    )
    config = SuspectedInfectionConfig(
        selected=[SuspectedInfectionCriterionName.LACTATE_CULTURE]
    )

    evidence = build_suspected_infection_pipeline(config).process(events)
    anchors = build_infection_anchors(evidence)

    assert evidence.height == 12
    assert evidence["infection_association_id"].n_unique() == 6
    assert evidence["infection_episode_id"].n_unique() == 5
    assert anchors.height == 5
    assert (
        evidence.group_by("infection_association_id")
        .len()["len"]
        .to_list()
        == [2, 2, 2, 2, 2, 2]
    )
