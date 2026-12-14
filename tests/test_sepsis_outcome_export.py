"""Synthetic boss-facing export checks; no patient extracts are used."""

from datetime import datetime, timedelta
import json

import polars as pl
import pytest

from src_strategy.events.sepsis import (
    build_final_sepsis_encounter_summary,
    build_sepsis_outcome_export,
    write_sepsis_outcome_csv,
)


START = datetime(2026, 1, 1)


def inputs():
    encounters = pl.DataFrame({
        "EncounterEpicCsn": [1, 2, 3, 4, 5],
        "Arrival_Instant": [START] * 5,
        "InpatientAdmissionInstant": [START + timedelta(hours=1)] * 3 + [None, START],
        "LengthOfStayInDays": [8] * 5,
        "Death_Flag": [0] * 5,
        "ICU_YN": [0] * 5,
        "Sepsis_Category": ["POA-3", "NPOA-3", None, "POA-2", "POA-3"],
    })
    # A later maximum must not replace first-onset evidence. Both tied maximum
    # pathways survive, but an even later association does not enter the report.
    rows = {
        1: [(1, 1, "SIRS")],
        2: [(4, 48, "renal"), (5, 0, "pulmonary")],
        3: [(1, 72, "infection_vasopressor"),
            (1, 72, "hypotension_sepsis2"),
            (1, 90, "lactate_noncardiovascular_sepsis2"),
            (2, 48 + 1 / 3600, "infection_vasopressor"),
            (5, 0, "infection_vasopressor")],
    }
    frames, summaries, anchor_rows = [], [], []
    for level, values in rows.items():
        frame = pl.DataFrame({
            "EncounterEpicCsn": [v[0] for v in values],
            "infection_anchor_id": list(range(level * 10, level * 10 + len(values))),
            "criterion": ["admin_dt"] * len(values),
            "suspicion_infection_type": ["IV+Culture"] * len(values),
            "infect_dt": [START + timedelta(hours=v[1]) for v in values],
            f"sepsis_{level}_earliest_evidence_dt": [START + timedelta(hours=v[1]) for v in values],
        })
        if level == 1:
            frame = frame.with_columns(
                pl.col("infect_dt").alias("sirs_episode_start"),
                pl.lit(1).alias("sirs_episode_id"),
            )
        if level >= 2:
            frame = frame.with_columns(
                pl.Series("first_organ_dysfunction_types", [
                    [v[2]] if level == 2 else (["renal"] if v[2] != "infection_vasopressor" else None)
                    for v in values
                ], dtype=pl.List(pl.String)),
            )
        if level == 3:
            frame = frame.with_columns(
                pl.Series("sepsis_3_pathway", [v[2] for v in values]),
                # Mixed pathway schemas can leave this null; canonical anchors
                # must restore provenance for every association.
                pl.lit(None, dtype=pl.String).alias("infection_episode_id"),
            )
        frames.append(frame)
        summary = encounters.select("EncounterEpicCsn").join(
            frame.group_by("EncounterEpicCsn").agg(
                pl.col(f"sepsis_{level}_earliest_evidence_dt").min()
            ), on="EncounterEpicCsn", how="left",
        ).with_columns(
            pl.col(f"sepsis_{level}_earliest_evidence_dt").is_not_null()
            .cast(pl.Int8).alias(f"sepsis_{level}_flag")
        )
        summaries.append(summary)
        anchor_rows.append(frame.select("EncounterEpicCsn", "infection_anchor_id").with_columns(
            pl.col("infection_anchor_id").cast(pl.String).alias("infection_episode_id")
        ))
    final = build_final_sepsis_encounter_summary(encounters, *summaries)
    sirs = pl.DataFrame({
        "EncounterEpicCsn": [1], "Event_DateTime": [START + timedelta(hours=1)],
        "Temp_Abnormal_Flag": [1], "HR_High_Flag": [1],
        "Resp_Rate_High_Flag": [0], "WBC_Abnormal_Flag": [0], "sirs_score": [2],
    })
    return final, frames, pl.concat(anchor_rows), sirs


def test_export_separates_first_and_maximum_and_retains_ties(tmp_path):
    final, frames, anchors, sirs = inputs()
    result = build_sepsis_outcome_export(final, *frames, anchors, sirs_observations=sirs)
    assert result.height == 5
    assert result["sepsis_score"].to_list() == [3, 3, 0, 2, 3]
    assert result["sepsis_categorization"].to_list() == ["POA-3", "NPOA-3", "No Sepsis", "POA-2", "POA-3"]
    assert result["poa_status_admission"].to_list() == ["POA", "NPOA", None, None, "POA"]
    first = result.row(0, named=True)
    assert first["sepsis_dt"] == START + timedelta(hours=1)
    assert first["max_severity_dt"] == START + timedelta(hours=72)
    assert "HR_High_Flag" in first["first_onset_sepsis_criteria"]
    assert "Resp_Rate_High_Flag" not in first["first_onset_sepsis_criteria"]
    assert "lactate_noncardiovascular" not in first["max_severity_sepsis_criteria"]
    assert len(json.loads(first["first_onset_evidence_json"])) == 1
    maximum = json.loads(first["max_severity_evidence_json"])
    assert len(maximum) == 2
    assert all(row["infection_episode_id"] for row in maximum)
    tied = result.row(4, named=True)
    assert {r["severity"] for r in json.loads(tied["first_onset_evidence_json"])} == {2, 3}
    assert {r["severity"] for r in json.loads(tied["max_severity_evidence_json"])} == {3}
    no_sepsis = result.row(2, named=True)
    for column in ["sepsis_dt", "max_severity_dt", "first_onset_evidence_json", "poa_status_arrival_48h"]:
        assert no_sepsis[column] is None
    write_sepsis_outcome_csv(result, tmp_path / "sepsis_outcome.csv")
    restored = pl.read_csv(tmp_path / "sepsis_outcome.csv")
    assert json.loads(restored["max_severity_evidence_json"][0]) == maximum
    # Ordering and duplicate references cannot change the report.
    shuffled = [pl.concat([f.reverse(), f.head(1)]) for f in frames]
    assert build_sepsis_outcome_export(final.reverse(), *shuffled, anchors, sirs_observations=sirs).equals(result)


def test_export_all_negative_and_empty_cohorts(tmp_path):
    final, frames, anchors, sirs = inputs()
    for cohort in [final.head(0), final.filter(pl.col("calculated_sepsis_severity") == 0)]:
        result = build_sepsis_outcome_export(cohort, *[f.head(0) for f in frames], anchors, sirs_observations=sirs)
        assert result.height == cohort.height
        write_sepsis_outcome_csv(result, tmp_path / "outcome.csv")


def test_export_rejects_inconsistent_summary_or_missing_anchor():
    final, frames, anchors, _ = inputs()
    with pytest.raises(ValueError, match="does not match"):
        build_sepsis_outcome_export(final, frames[0].head(0), *frames[1:], anchors)
    with pytest.raises(ValueError, match="existing infection anchors"):
        build_sepsis_outcome_export(final, *frames, anchors.head(0))
