"""Build a small, auditable review bundle from one completed clinical run."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

import polars as pl

from src_strategy.run_manifest import (
    ClinicalRunManifest,
    describe_output_table,
    file_sha256,
)


ENCOUNTER_COL = "EncounterEpicCsn"
PHYSICIAN_COLUMNS = [ENCOUNTER_COL, "Reviewer", "POA", "Severity"]

COHORT_FILENAME = "cohort_comparison.parquet"
EVIDENCE_FILENAME = "evidence_events.parquet"
ASSOCIATION_FILENAME = "association_links.parquet"
REVIEW_MANIFEST_FILENAME = "review_manifest.json"

REQUIRED_CLINICAL_FILES = (
    "df_sepsis_outcome.parquet",
    "df_sepsis_encounters.parquet",
    "df_suspected_infection.parquet",
    "df_infection_anchors.parquet",
    "df_sirs.parquet",
    "df_sirs_episodes_effective.parquet",
    "df_organ_dysfunction_episodes.parquet",
    "df_hypotension_episodes_effective.parquet",
    "df_pulmonary_state_segments.parquet",
    "df_pf_events.parquet",
    "df_vasopressor_evidence.parquet",
    "df_lactate_gt2_evidence.parquet",
    "df_sepsis1_associations.parquet",
    "df_sepsis2_associations.parquet",
    "df_sepsis3_associations.parquet",
)

EVENT_COLUMNS = (
    ENCOUNTER_COL,
    "evidence_id",
    "track",
    "label",
    "start_dt",
    "end_dt",
    "evidence_kind",
    "source_table",
    "source_event_id",
    "value",
    "details",
)


def validate_clinical_run(clinical_run_dir: Path) -> ClinicalRunManifest:
    """Require a completed run and all tables needed by the review workflow."""
    if not clinical_run_dir.is_dir():
        raise FileNotFoundError(
            f"Clinical-run directory does not exist: {clinical_run_dir}"
        )
    if clinical_run_dir.name.endswith(".incomplete"):
        raise ValueError("Physician review cannot consume an incomplete clinical run")
    if not (clinical_run_dir / "_SUCCESS").is_file():
        raise FileNotFoundError("Clinical run is missing _SUCCESS")

    manifest_path = clinical_run_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Clinical run is missing manifest.json")
    manifest = ClinicalRunManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )
    declared = {artifact.filename: artifact for artifact in manifest.output_tables}
    for filename in REQUIRED_CLINICAL_FILES:
        if filename not in declared:
            raise ValueError(
                f"Clinical-run manifest does not declare required table {filename!r}"
            )
        path = clinical_run_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Clinical run is missing {filename}")
        if path.stat().st_size != declared[filename].size_bytes:
            raise ValueError(
                f"Clinical-run table size differs from manifest: {filename}"
            )
        actual_schema = {
            name: str(dtype) for name, dtype in pl.read_parquet_schema(path).items()
        }
        if actual_schema != declared[filename].table_schema:
            raise ValueError(
                f"Clinical-run table schema differs from manifest: {filename}"
            )
    return manifest


def load_and_normalize_physician_reviews(path: Path) -> pl.DataFrame:
    """Read the approved four-column file and normalize its messy labels."""
    if not path.is_file():
        raise FileNotFoundError(f"Physician review file does not exist: {path}")
    reviews = pl.read_csv(
        path,
        schema_overrides={
            ENCOUNTER_COL: pl.Int64,
            "Reviewer": pl.String,
            "POA": pl.String,
            "Severity": pl.String,
        },
        infer_schema_length=10_000,
    )
    missing = sorted(set(PHYSICIAN_COLUMNS).difference(reviews.columns))
    if missing:
        raise ValueError(f"Physician review file is missing columns: {missing}")
    reviews = reviews.select(PHYSICIAN_COLUMNS)
    if reviews.height == 0:
        raise ValueError("Physician review file cannot be empty")
    if reviews[ENCOUNTER_COL].null_count():
        raise ValueError("Physician review encounters cannot be null")
    if reviews[ENCOUNTER_COL].n_unique() != reviews.height:
        raise ValueError("Each physician-review encounter must appear exactly once")
    if reviews["Reviewer"].is_null().any():
        raise ValueError("Every physician-review encounter requires a reviewer")

    normalized = reviews.with_columns(
        pl.col("POA").alias("physician_poa_raw"),
        pl.col("Severity").alias("physician_severity_raw"),
        pl.col("POA").str.strip_chars().str.to_uppercase().alias("_poa"),
        pl.col("Severity").str.strip_chars().str.to_uppercase().alias("_severity"),
    ).with_columns(
        pl.when(pl.col("_severity") == "N/A")
        .then(pl.lit(0, dtype=pl.Int8))
        .otherwise(pl.col("_severity").cast(pl.Int8, strict=False))
        .alias("physician_severity"),
        pl.when(pl.col("_poa") == "Y")
        .then(pl.lit("POA"))
        .when(pl.col("_poa") == "N")
        .then(pl.lit("NPOA"))
        .when(pl.col("_poa").is_in(["0", "N/A"]))
        .then(pl.lit(None, dtype=pl.String))
        .otherwise(pl.lit("INVALID"))
        .alias("physician_poa"),
    )
    if normalized["physician_severity"].is_null().any() or normalized.filter(
        ~pl.col("physician_severity").is_between(0, 3, closed="both")
    ).height:
        raise ValueError(
            "Physician Severity must be one of 0, 1, 2, 3, or N/A"
        )
    if normalized.filter(pl.col("physician_poa") == "INVALID").height:
        raise ValueError("Physician POA must be Y, N, 0, or N/A (case-insensitive)")
    return normalized.drop("POA", "Severity", "_poa", "_severity").sort(
        ENCOUNTER_COL
    )


def build_cohort_comparison(
    reviews: pl.DataFrame,
    sepsis_outcome: pl.DataFrame,
    sepsis_encounters: pl.DataFrame,
) -> pl.DataFrame:
    """Create one comparison row per physician-reviewed encounter."""
    missing_count = reviews.select(ENCOUNTER_COL).join(
        sepsis_outcome.select(ENCOUNTER_COL),
        on=ENCOUNTER_COL,
        how="anti",
    ).height
    if missing_count:
        raise ValueError(
            f"{missing_count} physician-review encounters are absent from the clinical run"
        )

    outcome_columns = [
        ENCOUNTER_COL,
        "sepsis_score",
        "sepsis_categorization",
        "sepsis_dt",
        "max_severity_dt",
        "poa_status_arrival_48h",
        "poa_status_admission",
        "first_onset_suspected_infection_criteria",
        "first_onset_sepsis_criteria",
        "max_severity_suspected_infection_criteria",
        "max_severity_sepsis_criteria",
    ]
    encounter_columns = [
        ENCOUNTER_COL,
        "Arrival_Instant",
        "InpatientAdmissionInstant",
        "LengthOfStayInDays",
        "Death_Flag",
        "ICU_YN",
    ]
    result = (
        reviews.join(
            sepsis_outcome.select(outcome_columns),
            on=ENCOUNTER_COL,
            how="inner",
            validate="1:1",
        )
        .join(
            sepsis_encounters.select(encounter_columns),
            on=ENCOUNTER_COL,
            how="left",
            validate="1:1",
        )
        .rename(
            {
                "sepsis_score": "algorithm_severity",
                "sepsis_categorization": "algorithm_category",
                "sepsis_dt": "algorithm_first_onset_dt",
                "max_severity_dt": "algorithm_max_severity_dt",
                "poa_status_arrival_48h": "algorithm_poa_arrival_48h",
                "poa_status_admission": "algorithm_poa_admission",
            }
        )
        .with_columns(
            (
                pl.col("algorithm_severity") - pl.col("physician_severity")
            ).alias("severity_delta"),
            pl.when(
                pl.col("algorithm_severity") == pl.col("physician_severity")
            )
            .then(pl.lit("Concordant"))
            .when(pl.col("algorithm_severity") > pl.col("physician_severity"))
            .then(pl.lit("Algorithm higher"))
            .otherwise(pl.lit("Algorithm lower"))
            .alias("severity_comparison"),
            (
                (pl.col("physician_severity") > 0)
                & (pl.col("algorithm_severity") > 0)
                & pl.col("physician_poa").is_not_null()
            ).alias("poa_comparable"),
            (pl.col("Arrival_Instant") + pl.duration(hours=48)).alias(
                "arrival_plus_48h"
            ),
        )
    )
    for source, target in [
        ("algorithm_poa_arrival_48h", "poa_comparison_arrival_48h"),
        ("algorithm_poa_admission", "poa_comparison_admission"),
    ]:
        result = result.with_columns(
            pl.when(~pl.col("poa_comparable"))
            .then(pl.lit("Not comparable"))
            .when(pl.col(source) == pl.col("physician_poa"))
            .then(pl.lit("Concordant"))
            .otherwise(pl.lit("Discordant"))
            .alias(target)
        )
    return result.sort(ENCOUNTER_COL)


def _cohort_table(
    clinical_run_dir: Path,
    filename: str,
    encounter_ids: pl.Series,
) -> pl.DataFrame:
    """Read only rows needed by the review cohort."""
    return (
        pl.scan_parquet(clinical_run_dir / filename)
        .filter(pl.col(ENCOUNTER_COL).is_in(encounter_ids.implode()))
        .collect()
    )


def _text_id(*expressions: pl.Expr) -> pl.Expr:
    return pl.concat_str(
        [expression.cast(pl.String).fill_null("null") for expression in expressions],
        separator="|",
    )


def _event_frame(
    data: pl.DataFrame,
    *,
    evidence_id: pl.Expr,
    track: str,
    label: pl.Expr,
    start: pl.Expr,
    end: pl.Expr | None,
    evidence_kind: str,
    source_table: str,
    source_event_id: pl.Expr | None = None,
    value: pl.Expr | None = None,
    details: pl.Expr | None = None,
) -> pl.DataFrame:
    """Project one evidence source into the shared timeline schema."""
    null_string = pl.lit(None, dtype=pl.String)
    null_float = pl.lit(None, dtype=pl.Float64)
    null_datetime = pl.lit(None, dtype=pl.Datetime)
    return data.select(
        ENCOUNTER_COL,
        evidence_id.alias("evidence_id"),
        pl.lit(track).alias("track"),
        label.alias("label"),
        start.cast(pl.Datetime).alias("start_dt"),
        (end if end is not None else null_datetime)
        .cast(pl.Datetime)
        .alias("end_dt"),
        pl.lit(evidence_kind).alias("evidence_kind"),
        pl.lit(source_table).alias("source_table"),
        (source_event_id if source_event_id is not None else null_string)
        .cast(pl.String)
        .alias("source_event_id"),
        (value if value is not None else null_float)
        .cast(pl.Float64)
        .alias("value"),
        (details if details is not None else null_string)
        .cast(pl.String)
        .alias("details"),
    ).filter(pl.col("start_dt").is_not_null())


def _measurement_events(
    wide: pl.DataFrame,
    feature: str,
    timestamp_col: str,
    track: str,
    label: str,
) -> pl.DataFrame:
    selected = wide.select(
        ENCOUNTER_COL,
        pl.col(timestamp_col).alias("_dt"),
        pl.col(feature).alias("_value"),
    ).drop_nulls(["_dt", "_value"]).unique()
    return _event_frame(
        selected,
        evidence_id=_text_id(
            pl.lit("measurement"),
            pl.lit(feature),
            pl.col("_dt"),
            pl.col("_value"),
        ),
        track=track,
        label=pl.lit(label),
        start=pl.col("_dt"),
        end=None,
        evidence_kind="source measurement",
        source_table="df_sirs.parquet",
        value=pl.col("_value"),
        details=pl.concat_str(
            pl.lit(label), pl.lit(" = "), pl.col("_value").cast(pl.String)
        ),
    ).sort(ENCOUNTER_COL, "start_dt", "evidence_id")


def _organ_source_events(organ_episodes: pl.DataFrame) -> list[pl.DataFrame]:
    mapping = [
        ("last_lactate_6h_source_evidence", "Cardiovascular", "Lactate"),
        ("last_creatinine_12h_source_evidence", "Renal", "Creatinine"),
        ("last_egfr_12h_source_evidence", "Renal", "eGFR"),
        ("last_bilirubin_12h_source_evidence", "Hepatic", "Bilirubin"),
        ("last_platelets_24h_source_evidence", "Coagulation", "Platelets"),
        ("last_inr_12h_source_evidence", "Coagulation", "INR"),
        ("last_aptt_24h_source_evidence", "Coagulation", "aPTT"),
        ("last_gcs_12h_source_evidence", "Neurological", "GCS"),
    ]
    frames: list[pl.DataFrame] = []
    for column, organ, feature in mapping:
        source = (
            organ_episodes.select(ENCOUNTER_COL, column)
            .explode(column)
            .drop_nulls(column)
            .unnest(column)
            .unique()
        )
        frames.append(
            _event_frame(
                source,
                evidence_id=_text_id(
                    pl.lit("source"), pl.col("type"), pl.col("event_id")
                ),
                track=f"{organ} measurements",
                label=pl.lit(feature),
                start=pl.col("result_dt"),
                end=None,
                evidence_kind="source measurement",
                source_table="df_organ_dysfunction_episodes.parquet",
                source_event_id=pl.col("event_id"),
                value=pl.col("value"),
                details=pl.concat_str(
                    pl.lit(feature),
                    pl.lit(" = "),
                    pl.col("value").cast(pl.String),
                    pl.lit("; "),
                    pl.col("event_name").fill_null("source name unavailable"),
                ),
            )
        )
    pulmonary = (
        organ_episodes.select(ENCOUNTER_COL, "pulmonary_source_evidence")
        .explode("pulmonary_source_evidence")
        .drop_nulls("pulmonary_source_evidence")
        .unnest("pulmonary_source_evidence")
        .unique()
    )
    pulmonary_event_ids = (
        pl.col("event_ids").list.eval(pl.element().cast(pl.String)).list.join(",")
    )
    frames.append(
        _event_frame(
            pulmonary,
            evidence_id=_text_id(
                pl.lit("pulmonary-transition"),
                pl.col("transition_dt"),
                pulmonary_event_ids,
            ),
            track="Pulmonary measurements",
            label=pl.col("transition_type").list.join(" + "),
            start=pl.col("transition_dt"),
            end=None,
            evidence_kind="source transition",
            source_table="df_organ_dysfunction_episodes.parquet",
            source_event_id=pulmonary_event_ids,
            details=pl.col("transition_type").list.join(" + "),
        )
    )
    return frames


def build_evidence_events(
    clinical_run_dir: Path,
    encounter_ids: pl.Series,
) -> pl.DataFrame:
    """Canonicalize source evidence and derived episodes for timeline display."""
    frames: list[pl.DataFrame] = []

    infection = _cohort_table(
        clinical_run_dir, "df_suspected_infection.parquet", encounter_ids
    )
    infection_events = (
        infection.group_by(
            ENCOUNTER_COL,
            "evidence_event_id",
            "evidence_dt",
            "suspicion_infection_type",
        )
        .agg(
            pl.col("criterion").unique().sort().str.join("; ").alias("_criteria"),
            pl.col("infection_episode_id")
            .unique()
            .sort()
            .str.join("; ")
            .alias("_episodes"),
        )
    )
    frames.append(
        _event_frame(
            infection_events,
            evidence_id=_text_id(
                pl.lit("infection-source"),
                pl.col("evidence_event_id"),
                pl.col("evidence_dt"),
            ),
            track="Suspected infection evidence",
            label=pl.col("suspicion_infection_type"),
            start=pl.col("evidence_dt"),
            end=None,
            evidence_kind="source event",
            source_table="df_suspected_infection.parquet",
            source_event_id=pl.col("evidence_event_id"),
            details=pl.concat_str(
                pl.lit("Criteria: "),
                pl.col("_criteria"),
                pl.lit("; infection episodes: "),
                pl.col("_episodes"),
            ),
        )
    )

    anchors = _cohort_table(
        clinical_run_dir, "df_infection_anchors.parquet", encounter_ids
    )
    frames.append(
        _event_frame(
            anchors.unique(subset=[ENCOUNTER_COL, "infection_anchor_id"]),
            evidence_id=_text_id(pl.lit("infection-anchor"), pl.col("infection_anchor_id")),
            track="Suspected infection anchors",
            label=pl.concat_str(
                pl.col("suspicion_infection_type"),
                pl.lit(" / "),
                pl.col("criterion"),
            ),
            start=pl.col("infect_dt"),
            end=None,
            evidence_kind="criterion anchor",
            source_table="df_infection_anchors.parquet",
            source_event_id=pl.col("infection_anchor_id"),
            details=pl.concat_str(
                pl.lit("Criterion completed: "),
                pl.col("criterion_met_dt").cast(pl.String),
            ),
        )
    )

    sirs = _cohort_table(clinical_run_dir, "df_sirs.parquet", encounter_ids)
    for feature, timestamp, track, label in [
        ("last_temp_8h", "last_temp_8h_source_ts", "SIRS measurements", "Temperature"),
        ("last_pulse_8h", "last_pulse_8h_source_ts", "SIRS measurements", "Pulse"),
        ("last_resp_8h", "last_resp_8h_source_ts", "SIRS measurements", "Respiratory rate"),
        ("last_wbc_12h", "last_wbc_12h_source_ts", "SIRS measurements", "WBC"),
        ("last_sbp_8h", "last_sbp_8h_source_ts", "Blood pressure measurements", "SBP"),
        ("last_map_8h", "last_map_8h_source_ts", "Blood pressure measurements", "MAP"),
    ]:
        frames.append(_measurement_events(sirs, feature, timestamp, track, label))

    sirs_episodes = _cohort_table(
        clinical_run_dir, "df_sirs_episodes_effective.parquet", encounter_ids
    ).filter(pl.col("effective_sirs_positive_flag") == 1)
    frames.append(
        _event_frame(
            sirs_episodes,
            evidence_id=_text_id(pl.lit("sirs-episode"), pl.col("sirs_episode_id")),
            track="SIRS episodes",
            label=pl.lit("SIRS score ≥2"),
            start=pl.col("sirs_episode_start"),
            end=pl.col("sirs_episode_end"),
            evidence_kind="criterion episode",
            source_table="df_sirs_episodes_effective.parquet",
            source_event_id=pl.col("sirs_episode_id"),
            value=pl.col("raw_sirs_state"),
            details=pl.concat_str(
                pl.lit("Duration minutes: "),
                pl.col("sirs_episode_duration_minutes").cast(pl.String),
            ),
        )
    )

    organ_episodes = _cohort_table(
        clinical_run_dir, "df_organ_dysfunction_episodes.parquet", encounter_ids
    ).filter(pl.col("organ_episode_state") == 1)
    organ_flags = [
        ("cardiovascular_failure_flag", "Cardiovascular"),
        ("pulmonary_failure_flag", "Pulmonary"),
        ("renal_failure_flag", "Renal"),
        ("hepatic_failure_flag", "Hepatic"),
        ("coagulation_failure_flag", "Coagulation"),
        ("neurological_failure_flag", "Neurological"),
    ]
    for flag, organ in organ_flags:
        positive = organ_episodes.filter(pl.col(flag) == 1)
        frames.append(
            _event_frame(
                positive,
                evidence_id=_text_id(
                    pl.lit("organ-episode"),
                    pl.col("organ_episode_id"),
                    pl.lit(organ.lower()),
                ),
                track=f"{organ} dysfunction",
                label=pl.lit(f"{organ} organ dysfunction"),
                start=pl.col("organ_episode_start"),
                end=pl.col("organ_episode_end"),
                evidence_kind="criterion episode",
                source_table="df_organ_dysfunction_episodes.parquet",
                source_event_id=pl.col("organ_episode_id"),
                value=pl.col("max_organ_dysfunction_total"),
                details=pl.concat_str(
                    pl.lit("Maximum organ count: "),
                    pl.col("max_organ_dysfunction_total").cast(pl.String),
                ),
            )
        )
    frames.extend(_organ_source_events(organ_episodes))

    hypotension = _cohort_table(
        clinical_run_dir, "df_hypotension_episodes_effective.parquet", encounter_ids
    ).filter(pl.col("effective_hypotension_flag") == 1)
    frames.append(
        _event_frame(
            hypotension,
            evidence_id=_text_id(
                pl.lit("hypotension-episode"),
                pl.col("raw_hypotension_episode_id"),
            ),
            track="Hypotension episodes",
            label=pl.lit("Effective hypotension"),
            start=pl.col("hypotension_episode_start"),
            end=pl.col("hypotension_episode_end"),
            evidence_kind="criterion episode",
            source_table="df_hypotension_episodes_effective.parquet",
            source_event_id=pl.col("raw_hypotension_episode_id"),
            details=pl.concat_str(
                pl.lit("Duration minutes: "),
                pl.col("episode_duration_minutes").cast(pl.String),
            ),
        )
    )

    pulmonary = _cohort_table(
        clinical_run_dir, "df_pulmonary_state_segments.parquet", encounter_ids
    ).filter(pl.col("pulmonary_dysfunction_flag") == 1)
    pulmonary_transition_event_ids = (
        pl.col("pulmonary_transition_event_ids")
        .list.eval(pl.element().cast(pl.String))
        .list.join(",")
    )
    frames.append(
        _event_frame(
            pulmonary,
            evidence_id=_text_id(
                pl.lit("pulmonary-segment"),
                pl.col("segment_start"),
                pl.col("segment_end"),
            ),
            track="Pulmonary state",
            label=pl.col("pulmonary_transition_type").list.join(" + "),
            start=pl.col("segment_start"),
            end=pl.col("segment_end"),
            evidence_kind="derived state",
            source_table="df_pulmonary_state_segments.parquet",
            source_event_id=pulmonary_transition_event_ids,
            details=pl.when(pl.col("pulmonary_exclusion_flag") == 1)
            .then(pl.concat_str(
                pl.lit("Exclusion: "),
                pl.col("pulmonary_exclusion_reason").list.join(" + "),
            ))
            .otherwise(pl.col("pulmonary_transition_type").list.join(" + ")),
        )
    )

    pf_events = _cohort_table(clinical_run_dir, "df_pf_events.parquet", encounter_ids)
    frames.append(
        _event_frame(
            pf_events.filter(pl.col("pf_ratio").is_not_null()),
            evidence_id=_text_id(
                pl.lit("pf-ratio"),
                pl.col("pf_pao2_event_id"),
                pl.col("pf_fio2_event_id"),
            ),
            track="Pulmonary measurements",
            label=pl.lit("P/F ratio"),
            start=pl.col("pf_ratio_time"),
            end=None,
            evidence_kind="derived measurement",
            source_table="df_pf_events.parquet",
            source_event_id=_text_id(
                pl.col("pf_pao2_event_id"), pl.col("pf_fio2_event_id")
            ),
            value=pl.col("pf_ratio"),
            details=pl.concat_str(
                pl.lit("PaO2 "),
                pl.col("pf_pao2_value").cast(pl.String),
                pl.lit("; FiO2 "),
                pl.col("pf_fio2_fraction").cast(pl.String),
                pl.lit("; pairing "),
                pl.col("pf_pair_status"),
            ),
        )
    )

    vasopressors = _cohort_table(
        clinical_run_dir, "df_vasopressor_evidence.parquet", encounter_ids
    ).filter(pl.col("vasopressor_qualifying_dose_flag") == 1)
    frames.append(
        _event_frame(
            vasopressors,
            evidence_id=_text_id(
                pl.lit("vasopressor"),
                pl.col("Event_ID"),
                pl.col("vasopressor_administration_time"),
            ),
            track="Vasopressors",
            label=pl.col("Event_Grouper"),
            start=pl.col("vasopressor_administration_time"),
            end=None,
            evidence_kind="source event",
            source_table="df_vasopressor_evidence.parquet",
            source_event_id=pl.col("Event_ID"),
            value=pl.col("NumericValue"),
            details=pl.concat_str(
                pl.col("Event_Name").fill_null("Medication name unavailable"),
                pl.lit("; order: "),
                pl.col("vasopressor_order_time").cast(pl.String),
            ),
        )
    )

    lactate = _cohort_table(
        clinical_run_dir, "df_lactate_gt2_evidence.parquet", encounter_ids
    )
    frames.append(
        _event_frame(
            lactate,
            evidence_id=_text_id(
                pl.lit("source"),
                pl.col("lactate_source_type"),
                pl.col("lactate_source_event_id"),
            ),
            track="Lactate >2",
            label=pl.lit("Lactate >2"),
            start=pl.col("lactate_gt2_dt"),
            end=None,
            evidence_kind="source measurement",
            source_table="df_lactate_gt2_evidence.parquet",
            source_event_id=pl.col("lactate_source_event_id"),
            value=pl.col("lactate_gt2_value"),
            details=pl.col("lactate_source_event_name"),
        )
    )

    return (
        pl.concat(frames, how="vertical_relaxed")
        .select(EVENT_COLUMNS)
        .unique(subset=[ENCOUNTER_COL, "evidence_id"], keep="first")
        .sort(ENCOUNTER_COL, "start_dt", "track", "evidence_id")
    )


def _association_id_expr(level: int) -> pl.Expr:
    if level == 1:
        parts = [
            pl.lit("S1"),
            pl.col("infection_anchor_id"),
            pl.col("sirs_episode_id"),
        ]
    elif level == 2:
        parts = [
            pl.lit("S2"),
            pl.col("infection_anchor_id"),
            pl.col("organ_episode_id"),
        ]
    else:
        parts = [
            pl.lit("S3"),
            pl.col("infection_anchor_id"),
            pl.col("organ_episode_id"),
            pl.col("sepsis_3_pathway"),
            pl.col("shock_evidence_key"),
        ]
    return _text_id(*parts)


def _association_id_from_record(level: int, record: dict[str, object]) -> str:
    if level == 1:
        values = ["S1", record.get("infection_anchor_id"), record.get("sirs_episode_id")]
    elif level == 2:
        values = ["S2", record.get("infection_anchor_id"), record.get("organ_episode_id")]
    else:
        values = [
            "S3",
            record.get("infection_anchor_id"),
            record.get("organ_episode_id"),
            record.get("sepsis_3_pathway"),
            record.get("shock_evidence_key"),
        ]
    return "|".join("null" if value is None else str(value) for value in values)


def _determining_associations(sepsis_outcome: pl.DataFrame) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for row in sepsis_outcome.iter_rows(named=True):
        for selection, column in [
            ("first onset", "first_onset_evidence_json"),
            ("maximum severity", "max_severity_evidence_json"),
        ]:
            payload = row.get(column)
            if payload is None:
                continue
            records = json.loads(payload)
            if len(records) != 1:
                raise ValueError(
                    f"{column} must contain one determining evidence object"
                )
            evidence = records[0]
            level = int(evidence["severity"])
            rows.append(
                {
                    ENCOUNTER_COL: row[ENCOUNTER_COL],
                    "association_id": _association_id_from_record(level, evidence),
                    "selection": selection,
                }
            )
    if not rows:
        return pl.DataFrame(
            schema={
                ENCOUNTER_COL: pl.Int64,
                "association_id": pl.String,
                "is_first_determining": pl.Boolean,
                "is_max_determining": pl.Boolean,
            }
        )
    return (
        pl.DataFrame(rows)
        .group_by(ENCOUNTER_COL, "association_id")
        .agg(
            (pl.col("selection") == "first onset")
            .any()
            .alias("is_first_determining"),
            (pl.col("selection") == "maximum severity")
            .any()
            .alias("is_max_determining"),
        )
    )


def build_association_links(
    clinical_run_dir: Path,
    encounter_ids: pl.Series,
    sepsis_outcome: pl.DataFrame,
) -> pl.DataFrame:
    """Retain every qualifying association and identify determining rows."""
    frames: list[pl.DataFrame] = []
    specifications = [
        (
            1,
            "df_sepsis1_associations.parquet",
            "sirs_episode_id",
            "sepsis_1_earliest_evidence_dt",
            "sepsis_1_dt",
            None,
        ),
        (
            2,
            "df_sepsis2_associations.parquet",
            "organ_episode_id",
            "sepsis_2_earliest_evidence_dt",
            "sepsis_2_dt",
            None,
        ),
        (
            3,
            "df_sepsis3_associations.parquet",
            "shock_evidence_key",
            "sepsis_3_earliest_evidence_dt",
            "sepsis_3_criterion_met_dt",
            "sepsis_3_pathway",
        ),
    ]
    for level, filename, clinical_id, onset, completion, pathway in specifications:
        data = _cohort_table(clinical_run_dir, filename, encounter_ids)
        frames.append(
            data.select(
                ENCOUNTER_COL,
                _association_id_expr(level).alias("association_id"),
                pl.lit(level, dtype=pl.Int8).alias("severity"),
                pl.col("infection_anchor_id").cast(pl.String),
                pl.col(clinical_id).cast(pl.String).alias("clinical_evidence_id"),
                (
                    pl.col(pathway)
                    if pathway is not None
                    else pl.lit(None, dtype=pl.String)
                ).alias("pathway"),
                pl.col(onset).alias("association_onset_dt"),
                pl.col(completion).alias("criterion_met_dt"),
            ).unique(subset=[ENCOUNTER_COL, "association_id"])
        )
    links = pl.concat(frames, how="vertical_relaxed")
    determining = _determining_associations(sepsis_outcome)
    links = links.join(
        determining,
        on=[ENCOUNTER_COL, "association_id"],
        how="left",
        validate="1:1",
    ).with_columns(
        pl.col("is_first_determining").fill_null(False),
        pl.col("is_max_determining").fill_null(False),
    )
    missing_determining = determining.join(
        links.select(ENCOUNTER_COL, "association_id"),
        on=[ENCOUNTER_COL, "association_id"],
        how="anti",
    ).height
    if missing_determining:
        raise ValueError(
            f"{missing_determining} determining associations are absent from links"
        )
    return links.sort(
        ENCOUNTER_COL,
        "association_onset_dt",
        "severity",
        "association_id",
    )


def _write_review_bundle(
    output_dir: Path,
    tables: dict[str, pl.DataFrame],
    clinical_run_dir: Path,
    clinical_manifest: ClinicalRunManifest,
    physician_file: Path,
) -> None:
    """Publish without overwriting an existing review bundle."""
    if output_dir.exists():
        raise FileExistsError(f"Review output directory already exists: {output_dir}")
    incomplete = output_dir.with_name(f"{output_dir.name}.incomplete")
    if incomplete.exists():
        raise FileExistsError(
            f"Incomplete review output already exists and requires inspection: {incomplete}"
        )
    incomplete.mkdir(parents=True)
    artifacts = []
    for filename, dataframe in tables.items():
        path = incomplete / filename
        dataframe.write_parquet(path)
        artifacts.append(describe_output_table(path, dataframe).model_dump(mode="json"))
    manifest = {
        "review_schema_version": "1",
        "status": "complete",
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "source_clinical_run": {
            "directory_name": clinical_run_dir.name,
            "dataset_version": clinical_manifest.dataset_version,
            "algorithm_variant": clinical_manifest.algorithm_variant,
            "run_timestamp_utc": clinical_manifest.run_timestamp_utc,
            "git_commit": clinical_manifest.git_commit,
            "configuration_sha256": clinical_manifest.configuration_sha256,
            "clinical_definition_version": clinical_manifest.clinical_definition_version,
        },
        "physician_input": {
            "filename": physician_file.name,
            "sha256": file_sha256(physician_file),
        },
        "normalization": {
            "severity": {"0": 0, "1": 1, "2": 2, "3": 3, "N/A": 0},
            "poa": {"Y/y": "POA", "N/n": "NPOA", "0/N/A": None},
            "poa_comparable": (
                "physician severity >0 and algorithm severity >0 and physician POA available"
            ),
        },
        "output_tables": artifacts,
    }
    (incomplete / REVIEW_MANIFEST_FILENAME).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (incomplete / "_SUCCESS").touch(exist_ok=False)
    incomplete.rename(output_dir)


def prepare_physician_review_bundle(
    clinical_run_dir: str | Path,
    physician_file: str | Path,
    output_dir: str | Path,
) -> dict[str, pl.DataFrame]:
    """Build and publish the complete physician-review input bundle."""
    clinical_run_dir = Path(clinical_run_dir)
    physician_file = Path(physician_file)
    output_dir = Path(output_dir)
    manifest = validate_clinical_run(clinical_run_dir)
    reviews = load_and_normalize_physician_reviews(physician_file)
    encounter_ids = reviews[ENCOUNTER_COL]
    sepsis_outcome = _cohort_table(
        clinical_run_dir, "df_sepsis_outcome.parquet", encounter_ids
    )
    sepsis_encounters = _cohort_table(
        clinical_run_dir, "df_sepsis_encounters.parquet", encounter_ids
    )
    comparison = build_cohort_comparison(
        reviews,
        sepsis_outcome,
        sepsis_encounters,
    )
    events = build_evidence_events(clinical_run_dir, encounter_ids)
    links = build_association_links(
        clinical_run_dir,
        encounter_ids,
        sepsis_outcome,
    )
    tables = {
        COHORT_FILENAME: comparison,
        EVIDENCE_FILENAME: events,
        ASSOCIATION_FILENAME: links,
    }
    _write_review_bundle(
        output_dir,
        tables,
        clinical_run_dir,
        manifest,
        physician_file,
    )
    return tables
