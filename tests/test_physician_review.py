import json
from datetime import datetime, timedelta

import polars as pl
import pytest

from src_strategy.physician_review.dashboard import (
    build_encounter_timeline,
    severity_matrix,
)
from src_strategy.physician_review.preparation import (
    ENCOUNTER_COL,
    _determining_associations,
    _measurement_events,
    build_cohort_comparison,
    load_and_normalize_physician_reviews,
)


BASE_TIME = datetime(2026, 1, 1)


def test_physician_labels_are_normalized_using_approved_rules(tmp_path) -> None:
    path = tmp_path / "reviews.csv"
    path.write_text(
        "EncounterEpicCsn,Reviewer,POA,Severity\n"
        "1,A,Y,1\n"
        "2,B,n,2\n"
        "3,C,0,0\n"
        "4,D,N/A,N/A\n",
        encoding="utf-8",
    )

    result = load_and_normalize_physician_reviews(path)

    assert result["physician_poa"].to_list() == ["POA", "NPOA", None, None]
    assert result["physician_severity"].to_list() == [1, 2, 0, 0]
    assert result["physician_poa_raw"].to_list() == ["Y", "n", "0", "N/A"]
    assert result["physician_severity_raw"].to_list() == ["1", "2", "0", "N/A"]


@pytest.mark.parametrize(
    "rows, message",
    [
        (
            "1,A,Y,1\n1,B,N,2\n",
            "exactly once",
        ),
        (
            "1,A,MAYBE,1\n",
            "POA must be",
        ),
        (
            "1,A,Y,4\n",
            "Severity must be",
        ),
    ],
)
def test_invalid_physician_inputs_fail(rows, message, tmp_path) -> None:
    path = tmp_path / "reviews.csv"
    path.write_text(
        "EncounterEpicCsn,Reviewer,POA,Severity\n" + rows,
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=message):
        load_and_normalize_physician_reviews(path)


def _reviews() -> pl.DataFrame:
    return pl.DataFrame(
        {
            ENCOUNTER_COL: [1, 2, 3, 4],
            "Reviewer": ["A", "B", "C", "D"],
            "physician_poa_raw": ["Y", "N", "Y", "0"],
            "physician_severity_raw": ["1", "3", "0", "0"],
            "physician_poa": ["POA", "NPOA", "POA", None],
            "physician_severity": [1, 3, 0, 0],
        },
        schema_overrides={"physician_severity": pl.Int8},
    )


def _outcome() -> pl.DataFrame:
    return pl.DataFrame(
        {
            ENCOUNTER_COL: [1, 2, 3, 4],
            "sepsis_score": [1, 2, 2, 0],
            "sepsis_categorization": ["POA-1", "NPOA-2", "POA-2", "No Sepsis"],
            "sepsis_dt": [BASE_TIME] * 3 + [None],
            "max_severity_dt": [BASE_TIME] * 3 + [None],
            "poa_status_arrival_48h": ["POA", "NPOA", "POA", None],
            "poa_status_admission": ["POA", "POA", "POA", None],
            "first_onset_suspected_infection_criteria": ["infection"] * 3 + [None],
            "first_onset_sepsis_criteria": ["criteria"] * 3 + [None],
            "max_severity_suspected_infection_criteria": ["infection"] * 3 + [None],
            "max_severity_sepsis_criteria": ["criteria"] * 3 + [None],
        },
        schema_overrides={"sepsis_score": pl.Int8},
    )


def _encounters() -> pl.DataFrame:
    return pl.DataFrame(
        {
            ENCOUNTER_COL: [1, 2, 3, 4],
            "Arrival_Instant": [BASE_TIME] * 4,
            "InpatientAdmissionInstant": [BASE_TIME + timedelta(hours=2)] * 4,
            "LengthOfStayInDays": [3.0] * 4,
            "Death_Flag": [0] * 4,
            "ICU_YN": [0] * 4,
        }
    )


def test_comparison_uses_approved_severity_and_poa_denominators() -> None:
    result = build_cohort_comparison(_reviews(), _outcome(), _encounters())

    assert result["severity_comparison"].to_list() == [
        "Concordant",
        "Algorithm lower",
        "Algorithm higher",
        "Concordant",
    ]
    assert result["poa_comparable"].to_list() == [True, True, False, False]
    assert result["poa_comparison_arrival_48h"].to_list() == [
        "Concordant",
        "Concordant",
        "Not comparable",
        "Not comparable",
    ]
    assert result["poa_comparison_admission"].to_list() == [
        "Concordant",
        "Discordant",
        "Not comparable",
        "Not comparable",
    ]
    assert result["arrival_plus_48h"].to_list()[0] == BASE_TIME + timedelta(hours=48)


def test_carried_forward_measurements_are_canonicalized() -> None:
    wide = pl.DataFrame(
        {
            ENCOUNTER_COL: [1, 1, 1],
            "Event_DateTime": [
                BASE_TIME,
                BASE_TIME + timedelta(hours=1),
                BASE_TIME + timedelta(hours=2),
            ],
            "last_temp_8h": [101.0, 101.0, 98.6],
            "last_temp_8h_source_ts": [
                BASE_TIME,
                BASE_TIME,
                BASE_TIME + timedelta(hours=2),
            ],
        }
    )

    events = _measurement_events(
        wide,
        "last_temp_8h",
        "last_temp_8h_source_ts",
        "SIRS measurements",
        "Temperature",
    )

    assert events.height == 2
    assert events["start_dt"].to_list() == [
        BASE_TIME,
        BASE_TIME + timedelta(hours=2),
    ]
    assert events["value"].to_list() == [101.0, 98.6]


def test_determining_json_becomes_exact_association_flags() -> None:
    first = {
        "severity": 1,
        "infection_anchor_id": 10,
        "sirs_episode_id": 20,
    }
    maximum = {
        "severity": 3,
        "infection_anchor_id": 11,
        "organ_episode_id": 21,
        "sepsis_3_pathway": "infection_vasopressor",
        "shock_evidence_key": "vasopressor:1",
    }
    outcome = pl.DataFrame(
        {
            ENCOUNTER_COL: [1],
            "first_onset_evidence_json": [json.dumps([first])],
            "max_severity_evidence_json": [json.dumps([maximum])],
        }
    )

    result = _determining_associations(outcome).sort("association_id")

    assert result["association_id"].to_list() == [
        "S1|10|20",
        "S3|11|21|infection_vasopressor|vasopressor:1",
    ]
    assert result["is_first_determining"].to_list() == [True, False]
    assert result["is_max_determining"].to_list() == [False, True]


def test_dashboard_matrix_and_timeline_use_review_grains() -> None:
    cohort = build_cohort_comparison(_reviews(), _outcome(), _encounters())
    assert severity_matrix(cohort) == [
        [1, 0, 0, 0],
        [0, 1, 0, 0],
        [1, 0, 0, 1],
        [0, 0, 0, 0],
    ]
    summary = cohort.row(0, named=True)
    evidence = pl.DataFrame(
        {
            ENCOUNTER_COL: [1],
            "evidence_id": ["episode:1"],
            "track": ["SIRS episodes"],
            "label": ["SIRS score ≥2"],
            "start_dt": [BASE_TIME],
            "end_dt": [BASE_TIME + timedelta(hours=1)],
            "evidence_kind": ["criterion episode"],
            "source_table": ["sirs.parquet"],
            "source_event_id": ["1"],
            "value": [2.0],
            "details": ["test episode"],
        }
    )
    associations = pl.DataFrame(
        {
            ENCOUNTER_COL: [1],
            "association_id": ["S1|10|20"],
            "severity": [1],
            "infection_anchor_id": ["10"],
            "clinical_evidence_id": ["20"],
            "pathway": [None],
            "association_onset_dt": [BASE_TIME],
            "criterion_met_dt": [BASE_TIME + timedelta(hours=1)],
            "is_first_determining": [True],
            "is_max_determining": [True],
        }
    )

    determining = build_encounter_timeline(
        summary, evidence, associations, "Determining only"
    )
    complete = build_encounter_timeline(
        summary, evidence, associations, "All evidence"
    )

    assert len(determining.data) == 1
    assert len(complete.data) == 2
