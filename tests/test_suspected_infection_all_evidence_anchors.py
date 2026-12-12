from datetime import datetime, timedelta

import polars as pl

from src_strategy.configs.suspected_infection import (
    SuspectedInfectionConfig,
    SuspectedInfectionCriterionName,
)
from src_strategy.events.sepsis import build_infection_anchors
from src_strategy.events.suspected_infection import (
    build_suspected_infection_pipeline,
)


BASE_TIME = datetime(2026, 1, 1, 12)


def test_one_antibiotic_and_three_cultures_create_four_unique_anchors() -> None:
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

    assert evidence.height == 6
    assert evidence["infection_association_id"].n_unique() == 3
    assert (
        evidence.group_by("infection_association_id")
        .len()["len"]
        .to_list()
        == [2, 2, 2]
    )
    assert evidence["infection_episode_id"].n_unique() == 4
    assert anchors.height == 4
    assert set(anchors["infect_dt"].to_list()) == {
        BASE_TIME - timedelta(hours=72),
        BASE_TIME - timedelta(hours=1),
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

    antibiotic_row = evidence.filter(pl.col("criterion") == "iv_dt").row(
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

    assert evidence.height == 4
    assert evidence["infection_association_id"].n_unique() == 2
    assert evidence["infection_episode_id"].n_unique() == 3
    assert anchors.height == 3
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
