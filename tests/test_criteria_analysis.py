import json
from datetime import datetime, timedelta

import polars as pl

from src_strategy.analysis.criteria_tables import (
    build_pulmonary_start_tables,
    build_sepsis3_pathway_organ_tables,
    build_sirs_contribution_tables,
)


START = datetime(2026, 1, 1)


def _evidence(**flags: int | None) -> str:
    return json.dumps([{"severity": 1, **flags}])


def test_sirs_contributions_use_one_determining_final_sepsis1_record() -> None:
    outcome = pl.DataFrame({
        "sepsis_score": [1, 1, 2],
        "max_severity_evidence_json": [
            _evidence(Temp_Abnormal_Flag=1, HR_High_Flag=1),
            _evidence(
                HR_High_Flag=1,
                Resp_Rate_High_Flag=1,
                WBC_Abnormal_Flag=1,
            ),
            json.dumps([{"severity": 2}]),
        ],
    })

    criteria, combinations = build_sirs_contribution_tables(outcome)

    heart_rate = criteria.filter(pl.col("sirs_criterion") == "Heart rate >90")
    assert heart_rate.select(
        "encounter_count", "denominator", "proportion"
    ).row(0) == (2, 2, 1.0)
    assert criteria["encounter_count"].sum() == 5
    assert combinations["encounter_count"].sum() == 2
    assert combinations.height == 2


def test_sepsis3_counts_every_pathway_and_unions_organs_per_pathway() -> None:
    encounters = pl.DataFrame({
        "EncounterEpicCsn": [1, 2, 3, 4],
        "calculated_sepsis_severity": pl.Series(
            [3, 3, 3, 2], dtype=pl.Int8
        ),
    })
    associations = pl.DataFrame({
        "EncounterEpicCsn": [1, 1, 1, 2, 2, 3, 4],
        "sepsis_3_pathway": [
            "hypotension_sepsis2",
            "lactate_noncardiovascular_sepsis2",
            "infection_vasopressor",
            "hypotension_sepsis2",
            "hypotension_sepsis2",
            "infection_vasopressor",
            "hypotension_sepsis2",
        ],
        "first_organ_dysfunction_types": [
            ["hepatic"],
            ["hepatic", "renal"],
            None,
            ["coagulation"],
            ["coagulation", "pulmonary"],
            None,
            ["renal"],
        ],
    }, schema_overrides={
        "EncounterEpicCsn": pl.Int64,
        "first_organ_dysfunction_types": pl.List(pl.String),
    })

    pathways, organs, combinations, focused = (
        build_sepsis3_pathway_organ_tables(encounters, associations)
    )

    pathway_lookup = {
        row["sepsis_3_pathway"]: row["encounter_count"]
        for row in pathways.iter_rows(named=True)
    }
    assert pathway_lookup == {
        "hypotension_sepsis2": 2,
        "infection_vasopressor": 2,
        "lactate_noncardiovascular_sepsis2": 1,
    }
    assert pathways["denominator"].unique().to_list() == [3]

    hypotension_organs = organs.filter(
        pl.col("sepsis_3_pathway") == "hypotension_sepsis2"
    )
    assert set(hypotension_organs["organ_dysfunction"].to_list()) == {
        "hepatic", "coagulation", "pulmonary"
    }
    assert hypotension_organs["pathway_denominator"].unique().to_list() == [2]
    assert set(
        combinations.filter(
            pl.col("sepsis_3_pathway") == "hypotension_sepsis2"
        )["organ_combination"].to_list()
    ) == {"hepatic", "coagulation + pulmonary"}
    assert combinations.group_by("sepsis_3_pathway").agg(
        pl.col("encounter_count").sum()
    ).sort("sepsis_3_pathway")["encounter_count"].to_list() == [2, 2, 1]
    hypotension_focused = focused.filter(
        pl.col("sepsis_3_pathway") == "hypotension_sepsis2"
    )
    assert set(hypotension_focused["hepatic_coagulation_group"].to_list()) == {
        "hepatic_only", "coagulation_with_other_organs"
    }


def test_pulmonary_counts_only_first_true_positive_transition() -> None:
    timeline = pl.DataFrame({
        "EncounterEpicCsn": [1, 1, 1, 1, 2, 3],
        "pulmonary_state_time": [
            START,
            START + timedelta(hours=1),
            START + timedelta(hours=2),
            START + timedelta(hours=3),
            START,
            START,
        ],
        "pulmonary_transition_time": [
            None,
            START + timedelta(hours=1),
            START + timedelta(hours=2),
            START + timedelta(hours=3),
            START,
            START,
        ],
        "pulmonary_transition_type": [
            None,
            ["mechanical_o2_start", "pf_ratio_start"],
            ["o2_delivery_termination"],
            ["high_flow_o2_start"],
            ["high_flow_o2_start"],
            ["vent_documentation_start"],
        ],
        "pulmonary_dysfunction_flag": pl.Series(
            [None, 1, 0, 1, 1, 0], dtype=pl.Int8
        ),
    }, schema_overrides={
        "EncounterEpicCsn": pl.Int64,
        "pulmonary_transition_type": pl.List(pl.String),
    })

    criteria, combinations = build_pulmonary_start_tables(timeline)

    assert criteria["denominator"].unique().to_list() == [2]
    assert set(criteria["pulmonary_start_criterion"].to_list()) == {
        "mechanical_o2_start", "pf_ratio_start", "high_flow_o2_start"
    }
    assert "vent_documentation_start" not in criteria[
        "pulmonary_start_criterion"
    ].to_list()
    assert combinations["encounter_count"].sum() == 2
    assert set(combinations["pulmonary_start_combination"].to_list()) == {
        "mechanical_o2_start + pf_ratio_start",
        "high_flow_o2_start",
    }
