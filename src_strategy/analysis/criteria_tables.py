"""Aggregate criterion-attribution tables for the Phase 4 analysis."""

import json

import polars as pl

from .config import (
    CALCULATED_SEVERITY_COL,
    ENCOUNTER_COL,
    HYPOTENSION_PATHWAY_VALUE,
    LACTATE_PATHWAY_VALUE,
    SEPSIS3_ORGAN_TYPES_COL,
    SEPSIS3_PATHWAY_COL,
    VASOPRESSORS_PATHWAY_VALUE,
)


_SIRS_FLAGS = (
    ("Temp_Abnormal_Flag", "Temperature abnormal"),
    ("HR_High_Flag", "Heart rate >90"),
    ("Resp_Rate_High_Flag", "Respiratory rate >=22"),
    ("WBC_Abnormal_Flag", "WBC abnormal"),
)
_SEPSIS3_PATHWAYS = (
    HYPOTENSION_PATHWAY_VALUE,
    LACTATE_PATHWAY_VALUE,
    VASOPRESSORS_PATHWAY_VALUE,
)
_NO_ORGAN_REQUIRED = "no_organ_required"


def _count_labels(
    labels: list[str],
    *,
    label_col: str,
    denominator: int,
) -> pl.DataFrame:
    """Count labels and attach one explicit encounter denominator."""
    schema = {
        label_col: pl.String,
        "encounter_count": pl.Int64,
        "denominator": pl.Int64,
        "proportion": pl.Float64,
    }
    if not labels:
        return pl.DataFrame(schema=schema)
    return (
        pl.DataFrame({label_col: labels})
        .group_by(label_col)
        .len(name="encounter_count")
        .with_columns(
            pl.col("encounter_count").cast(pl.Int64),
            pl.lit(denominator, dtype=pl.Int64).alias("denominator"),
            (pl.col("encounter_count") / denominator).alias("proportion"),
        )
        .select(list(schema))
        .sort("encounter_count", label_col, descending=[True, False])
    )


def build_sirs_contribution_tables(
    sepsis_outcome: pl.DataFrame,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Count SIRS flags in the determining final-Sepsis-1 association.

    The clinical outcome export already selects one deterministic
    maximum-severity association per encounter. Its evidence object records
    the SIRS flags at the contributing episode start, which avoids treating
    every qualifying SIRS/infection association as independently determining.
    """
    required = {
        "sepsis_score",
        "max_severity_evidence_json",
    }
    missing = sorted(required.difference(sepsis_outcome.columns))
    if missing:
        raise ValueError(f"Sepsis outcome is missing SIRS fields: {missing}")

    cohort = sepsis_outcome.filter(pl.col("sepsis_score") == 1)
    denominator = cohort.height
    criterion_labels: list[str] = []
    combination_labels: list[str] = []
    for payload in cohort["max_severity_evidence_json"]:
        if payload is None:
            raise ValueError("Final Sepsis 1 encounters require determining evidence")
        records = json.loads(payload)
        if len(records) != 1 or records[0].get("severity") != 1:
            raise ValueError(
                "Final Sepsis 1 evidence must contain one severity-1 object"
            )
        active = [
            label
            for flag, label in _SIRS_FLAGS
            if records[0].get(flag) == 1
        ]
        if len(active) < 2:
            raise ValueError(
                "Determining Sepsis 1 evidence must contain at least two SIRS flags"
            )
        criterion_labels.extend(active)
        combination_labels.append(" + ".join(active))

    criteria = _count_labels(
        criterion_labels,
        label_col="sirs_criterion",
        denominator=denominator,
    )
    combinations = _count_labels(
        combination_labels,
        label_col="sirs_combination",
        denominator=denominator,
    )
    if combinations["encounter_count"].sum() != denominator:
        raise ValueError("SIRS combinations must partition final Sepsis 1 encounters")
    return criteria, combinations


def build_sepsis3_pathway_organ_tables(
    sepsis_encounters: pl.DataFrame,
    sepsis3_associations: pl.DataFrame,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Count every met Sepsis 3 pathway and its encounter-level organ union."""
    encounter_required = {ENCOUNTER_COL, CALCULATED_SEVERITY_COL}
    association_required = {
        ENCOUNTER_COL,
        SEPSIS3_PATHWAY_COL,
        SEPSIS3_ORGAN_TYPES_COL,
    }
    missing_encounters = sorted(
        encounter_required.difference(sepsis_encounters.columns)
    )
    missing_associations = sorted(
        association_required.difference(sepsis3_associations.columns)
    )
    if missing_encounters or missing_associations:
        raise ValueError(
            "Sepsis 3 attribution inputs are missing fields: "
            f"encounters={missing_encounters}, associations={missing_associations}"
        )

    sepsis3_cohort = sepsis_encounters.filter(
        pl.col(CALCULATED_SEVERITY_COL) == 3
    ).select(ENCOUNTER_COL)
    denominator = sepsis3_cohort.height
    qualifying = (
        sepsis3_associations.join(
            sepsis3_cohort,
            on=ENCOUNTER_COL,
            how="inner",
            validate="m:1",
        )
        .select(
            ENCOUNTER_COL,
            SEPSIS3_PATHWAY_COL,
            SEPSIS3_ORGAN_TYPES_COL,
        )
        .unique()
    )
    invalid = sorted(
        set(qualifying[SEPSIS3_PATHWAY_COL].drop_nulls().unique().to_list())
        .difference(_SEPSIS3_PATHWAYS)
    )
    if invalid:
        raise ValueError(f"Unexpected Sepsis 3 pathways: {invalid}")
    represented = qualifying.select(ENCOUNTER_COL).unique().height
    if represented != denominator:
        raise ValueError(
            "Every final Sepsis 3 encounter must have a qualifying pathway"
        )

    pathway_pairs = qualifying.select(
        ENCOUNTER_COL,
        SEPSIS3_PATHWAY_COL,
    ).unique()
    pathway_counts = (
        pathway_pairs.group_by(SEPSIS3_PATHWAY_COL)
        .len(name="encounter_count")
        .with_columns(
            pl.col("encounter_count").cast(pl.Int64),
            pl.lit(denominator, dtype=pl.Int64).alias("denominator"),
            (pl.col("encounter_count") / denominator).alias("proportion"),
        )
        .sort(SEPSIS3_PATHWAY_COL)
    )

    organ_dependent = qualifying.filter(
        pl.col(SEPSIS3_PATHWAY_COL) != VASOPRESSORS_PATHWAY_VALUE
    )
    empty_organ_count = organ_dependent.filter(
        pl.col(SEPSIS3_ORGAN_TYPES_COL).is_null()
        | (pl.col(SEPSIS3_ORGAN_TYPES_COL).list.len() == 0)
    ).height
    if empty_organ_count:
        raise ValueError(
            "Organ-dependent Sepsis 3 pathways require organ dysfunction types"
        )

    # An encounter can have several qualifying associations for one pathway.
    # Collapse them to the union of organ types so it is counted once per
    # pathway and once per individual contributing organ.
    pathway_organs = (
        organ_dependent.explode(SEPSIS3_ORGAN_TYPES_COL)
        .group_by(ENCOUNTER_COL, SEPSIS3_PATHWAY_COL)
        .agg(
            pl.col(SEPSIS3_ORGAN_TYPES_COL)
            .drop_nulls()
            .unique()
            .sort()
        )
    )
    vasopressor_organs = pathway_pairs.filter(
        pl.col(SEPSIS3_PATHWAY_COL) == VASOPRESSORS_PATHWAY_VALUE
    ).with_columns(
        pl.lit([_NO_ORGAN_REQUIRED], dtype=pl.List(pl.String)).alias(
            SEPSIS3_ORGAN_TYPES_COL
        )
    )
    pathway_organs = pl.concat(
        [pathway_organs, vasopressor_organs],
        how="vertical",
    )
    pathway_denominators = pathway_counts.select(
        SEPSIS3_PATHWAY_COL,
        pl.col("encounter_count").alias("pathway_denominator"),
    )
    organ_counts = (
        pathway_organs.explode(SEPSIS3_ORGAN_TYPES_COL)
        .group_by(SEPSIS3_PATHWAY_COL, SEPSIS3_ORGAN_TYPES_COL)
        .len(name="encounter_count")
        .join(
            pathway_denominators,
            on=SEPSIS3_PATHWAY_COL,
            how="left",
            validate="m:1",
        )
        .with_columns(
            pl.col("encounter_count").cast(pl.Int64),
            pl.col("pathway_denominator").cast(pl.Int64),
            (
                pl.col("encounter_count") / pl.col("pathway_denominator")
            ).alias("proportion")
        )
        .rename({SEPSIS3_ORGAN_TYPES_COL: "organ_dysfunction"})
        .sort(
            SEPSIS3_PATHWAY_COL,
            "encounter_count",
            "organ_dysfunction",
            descending=[False, True, False],
        )
    )
    combination_counts = (
        pathway_organs.with_columns(
            pl.col(SEPSIS3_ORGAN_TYPES_COL)
            .list.join(" + ")
            .alias("organ_combination")
        )
        .group_by(SEPSIS3_PATHWAY_COL, "organ_combination")
        .len(name="encounter_count")
        .join(
            pathway_denominators,
            on=SEPSIS3_PATHWAY_COL,
            how="left",
            validate="m:1",
        )
        .with_columns(
            pl.col("encounter_count").cast(pl.Int64),
            pl.col("pathway_denominator").cast(pl.Int64),
            (
                pl.col("encounter_count") / pl.col("pathway_denominator")
            ).alias("proportion")
        )
        .sort(
            SEPSIS3_PATHWAY_COL,
            "encounter_count",
            "organ_combination",
            descending=[False, True, False],
        )
    )
    partition_totals = combination_counts.group_by(SEPSIS3_PATHWAY_COL).agg(
        pl.col("encounter_count").sum().alias("combination_total"),
        pl.col("pathway_denominator").first(),
    )
    if partition_totals.filter(
        pl.col("combination_total") != pl.col("pathway_denominator")
    ).height:
        raise ValueError("Organ combinations must partition each pathway")

    organ_list = pl.col(SEPSIS3_ORGAN_TYPES_COL)
    has_hepatic = organ_list.list.contains("hepatic")
    has_coagulation = organ_list.list.contains("coagulation")
    organ_count = organ_list.list.len()
    focused_groups = (
        pathway_organs.with_columns(
            pl.when(
                pl.col(SEPSIS3_PATHWAY_COL) == VASOPRESSORS_PATHWAY_VALUE
            )
            .then(pl.lit("no_organ_required"))
            .when(has_hepatic & has_coagulation & (organ_count == 2))
            .then(pl.lit("hepatic_and_coagulation_only"))
            .when(has_hepatic & has_coagulation)
            .then(pl.lit("hepatic_and_coagulation_with_other_organs"))
            .when(has_hepatic & (organ_count == 1))
            .then(pl.lit("hepatic_only"))
            .when(has_hepatic)
            .then(pl.lit("hepatic_with_other_organs"))
            .when(has_coagulation & (organ_count == 1))
            .then(pl.lit("coagulation_only"))
            .when(has_coagulation)
            .then(pl.lit("coagulation_with_other_organs"))
            .otherwise(pl.lit("neither_hepatic_nor_coagulation"))
            .alias("hepatic_coagulation_group")
        )
        .group_by(SEPSIS3_PATHWAY_COL, "hepatic_coagulation_group")
        .len(name="encounter_count")
        .join(
            pathway_denominators,
            on=SEPSIS3_PATHWAY_COL,
            how="left",
            validate="m:1",
        )
        .with_columns(
            pl.col("encounter_count").cast(pl.Int64),
            pl.col("pathway_denominator").cast(pl.Int64),
            (
                pl.col("encounter_count") / pl.col("pathway_denominator")
            ).alias("proportion")
        )
        .sort(
            SEPSIS3_PATHWAY_COL,
            "encounter_count",
            "hepatic_coagulation_group",
            descending=[False, True, False],
        )
    )
    focused_totals = focused_groups.group_by(SEPSIS3_PATHWAY_COL).agg(
        pl.col("encounter_count").sum().alias("group_total"),
        pl.col("pathway_denominator").first(),
    )
    if focused_totals.filter(
        pl.col("group_total") != pl.col("pathway_denominator")
    ).height:
        raise ValueError("Hepatic/coagulation groups must partition each pathway")
    return pathway_counts, organ_counts, combination_counts, focused_groups


def build_pulmonary_start_tables(
    pulmonary_timeline: pl.DataFrame,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Count criteria at the first true pulmonary-positive transition."""
    required = {
        ENCOUNTER_COL,
        "pulmonary_state_time",
        "pulmonary_transition_time",
        "pulmonary_transition_type",
        "pulmonary_dysfunction_flag",
    }
    missing = sorted(required.difference(pulmonary_timeline.columns))
    if missing:
        raise ValueError(f"Pulmonary timeline is missing fields: {missing}")
    first_starts = (
        pulmonary_timeline.sort(ENCOUNTER_COL, "pulmonary_state_time")
        .with_columns(
            pl.col("pulmonary_dysfunction_flag")
            .shift(1)
            .over(ENCOUNTER_COL)
            .alias("_prior_pulmonary_flag")
        )
        .filter(
            (pl.col("pulmonary_dysfunction_flag") == 1)
            & (pl.col("_prior_pulmonary_flag") != 1).fill_null(True)
            & (
                pl.col("pulmonary_state_time")
                == pl.col("pulmonary_transition_time")
            )
        )
        .sort(ENCOUNTER_COL, "pulmonary_state_time")
        .unique(subset=ENCOUNTER_COL, keep="first", maintain_order=True)
    )
    denominator = first_starts.height
    if first_starts.filter(
        pl.col("pulmonary_transition_type").is_null()
        | (pl.col("pulmonary_transition_type").list.len() == 0)
    ).height:
        raise ValueError("Pulmonary starts require transition criteria")

    criteria = (
        first_starts.select(
            pl.col("pulmonary_transition_type")
            .explode()
            .alias("pulmonary_start_criterion")
        )
        .group_by("pulmonary_start_criterion")
        .len(name="encounter_count")
        .with_columns(
            pl.col("encounter_count").cast(pl.Int64),
            pl.lit(denominator, dtype=pl.Int64).alias("denominator"),
            (pl.col("encounter_count") / denominator).alias("proportion"),
        )
        .sort(
            "encounter_count",
            "pulmonary_start_criterion",
            descending=[True, False],
        )
    )
    combinations = (
        first_starts.select(
            pl.col("pulmonary_transition_type")
            .list.join(" + ")
            .alias("pulmonary_start_combination")
        )
        .group_by("pulmonary_start_combination")
        .len(name="encounter_count")
        .with_columns(
            pl.col("encounter_count").cast(pl.Int64),
            pl.lit(denominator, dtype=pl.Int64).alias("denominator"),
            (pl.col("encounter_count") / denominator).alias("proportion"),
        )
        .sort(
            "encounter_count",
            "pulmonary_start_combination",
            descending=[True, False],
        )
    )
    if combinations["encounter_count"].sum() != denominator:
        raise ValueError("Pulmonary start combinations must partition encounters")
    return criteria, combinations
