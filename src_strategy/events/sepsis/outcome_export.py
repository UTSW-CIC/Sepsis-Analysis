"""One-row-per-encounter report with onset-specific, auditable evidence."""

from pathlib import Path

import polars as pl

from ...configs.severitysepsis import SeveritySepsisConfig, severitysepsisconfig
from .encounter_categorization import _validate_encounter_grain


def build_sepsis_outcome_export(
    encounters: pl.DataFrame,
    sepsis1: pl.DataFrame,
    sepsis2: pl.DataFrame,
    sepsis3: pl.DataFrame,
    infection_anchors: pl.DataFrame,
    *,
    sirs_observations: pl.DataFrame | None = None,
    config: SeveritySepsisConfig = severitysepsisconfig,
) -> pl.DataFrame:
    """Report first onset independently of maximum severity.

    Evidence describes the associations supporting the retrospective onset,
    not necessarily simultaneous abnormalities at that timestamp. All ties
    are retained. JSON arrays preserve which infection and clinical evidence
    belong together; the separate criteria columns are readable summaries.
    """
    enc = config.encounter_col
    infection = config.suspected_infection_config
    anchor = config.infection_anchor_id_col
    severity = config.calculated_sepsis_severity_col
    onset = config.first_sepsis_dt_col
    _validate_encounter_grain(encounters, encounter_col=enc, table_name="Final summary")
    association_specs = [
        (1, sepsis1, config.sepsis1_earliest_evidence_dt_col),
        (2, sepsis2, config.sepsis2_earliest_evidence_dt_col),
        (3, sepsis3, config.sepsis3_earliest_evidence_dt_col),
    ]
    metadata = pl.concat(
        [
            associations.select(
                enc,
                pl.lit(level, dtype=pl.Int8).alias("_severity"),
                pl.col(onset_col).alias("_onset"),
            )
            for level, associations, onset_col in association_specs
        ],
        how="vertical",
    )
    expected = metadata.group_by(enc).agg(
        pl.col("_severity").max().alias("_expected_severity"),
        pl.col("_onset").min().alias("_expected_onset"),
    )
    # Fail rather than attach an unrelated/partial evidence set to a summary.
    checked = encounters.join(
        expected, on=enc, how="full", coalesce=True, validate="1:1"
    )
    if checked.filter(
        ~pl.col(severity).eq_missing(pl.col("_expected_severity").fill_null(0))
        | ~pl.col(onset).eq_missing(pl.col("_expected_onset"))
    ).height:
        raise ValueError("Outcome summary does not match its sepsis associations")

    result = encounters.select(
        enc, config.arrival_datetime_col, config.inpatient_admission_datetime_col,
        config.billed_sepsis_category_col,
        pl.col(severity).alias("sepsis_score"),
        pl.col(onset).alias("sepsis_dt"),
        pl.col(config.calculated_sepsis_category_col).alias("sepsis_categorization"),
        pl.col(config.calculated_poa_status_col).alias("poa_status_arrival_48h"),
    ).with_columns(
        pl.when(
            (pl.col("sepsis_score") == 0)
            | pl.col(config.inpatient_admission_datetime_col).is_null()
        )
        .then(pl.lit(None, dtype=pl.String))
        .when(pl.col("sepsis_dt") <= pl.col(config.inpatient_admission_datetime_col))
        .then(pl.lit("POA"))
        .otherwise(pl.lit("NPOA"))
        .alias("poa_status_admission"),
    )
    maximum_onsets = (
        metadata.join(
            result.select(enc, "sepsis_score"),
            on=enc,
            how="inner",
            validate="m:1",
        )
        .filter(pl.col("_severity") == pl.col("sepsis_score"))
        .group_by(enc)
        .agg(pl.col("_onset").min().alias("_max_onset"))
    )
    selection = result.select(enc, "sepsis_score", "sepsis_dt").join(
        maximum_onsets, on=enc, how="left", validate="1:1"
    )

    association_keys = pl.concat(
        [
            associations.select(enc, anchor)
            for _, associations, _ in association_specs
        ],
        how="vertical",
    ).unique()
    missing_anchor_count = association_keys.join(
        infection_anchors.select(enc, anchor).unique(),
        on=[enc, anchor],
        how="anti",
    ).height
    if missing_anchor_count:
        raise ValueError("Outcome associations must reference existing infection anchors")

    frames = []
    for level, associations, onset_col in association_specs:
        selected = (
            associations.join(selection, on=enc, how="inner", validate="m:1")
            .filter(
                (pl.col(onset_col) == pl.col("sepsis_dt"))
                | (
                    (pl.lit(level) == pl.col("sepsis_score"))
                    & (pl.col(onset_col) == pl.col("_max_onset"))
                )
            )
            .with_columns(
                (pl.col(onset_col) == pl.col("sepsis_dt")).alias("_is_first"),
                (
                    (pl.lit(level) == pl.col("sepsis_score"))
                    & (pl.col(onset_col) == pl.col("_max_onset"))
                ).alias("_is_max"),
            )
            .drop("sepsis_score", "sepsis_dt", "_max_onset")
        )
        if level == 1 and sirs_observations is not None:
            sirs = config.sirs_config
            # Match the contributing SIRS episode start, not retrospective
            # onset, which may precede the abnormal observations.
            selected = selected.join(
                sirs_observations.select(
                    enc,
                    pl.col(config.event_dt_col).alias("sirs_episode_start"),
                    *sirs.flag_cols,
                    sirs.sirs_score_col,
                ),
                on=[enc, "sirs_episode_start"],
                how="left",
                validate="m:1",
            )
        # The saved anchor table links these records back to full infection
        # association evidence, including repeated order/admin/culture pairs.
        infection_label = pl.concat_str(
            infection.value_type_col, infection.variable_name_col, separator=" / "
        )
        if level == 1:
            clinical_label = pl.lit("Sepsis 1: SIRS >=2")
            if sirs_observations is not None:
                flags = pl.concat_list([
                    pl.when(pl.col(flag) == 1).then(pl.lit(flag))
                    for flag in config.sirs_config.flag_cols
                ]).list.drop_nulls().list.join(" + ")
                clinical_label = pl.concat_str(
                    clinical_label, pl.lit(" / "),
                    pl.when(flags != "").then(flags)
                    .otherwise(pl.lit("component detail unavailable at episode start")),
                )
        elif level == 2:
            clinical_label = pl.concat_str(
                pl.lit("Sepsis 2: "),
                pl.col(config.sepsis2_first_organ_types_col).list.join(" + "),
            )
        else:
            clinical_label = pl.concat_str(
                pl.lit("Sepsis 3: "), pl.col(config.sepsis3_pathway_col),
                pl.when(pl.col(config.sepsis2_first_organ_types_col).list.len() > 0)
                .then(pl.concat_str(
                    pl.lit(" / "),
                    pl.col(config.sepsis2_first_organ_types_col).list.join(" + "),
                ))
                .otherwise(pl.lit("")),
            )
        records = selected.drop(
            infection.infection_episode_id_col, strict=False,
        ).join(
            infection_anchors.select(enc, anchor, infection.infection_episode_id_col),
            on=[enc, anchor], how="left", validate="m:1",
        )
        payload_cols = [
            column for column in records.columns
            if column not in {enc, "_is_first", "_is_max"}
        ]
        frames.append(records.select(
            enc,
            pl.lit(level, dtype=pl.Int8).alias("_severity"),
            pl.col(onset_col).alias("_onset"),
            "_is_first",
            "_is_max",
            infection_label.alias("_infection"),
            clinical_label.alias("_criteria"),
            pl.struct(
                pl.lit(level).alias("severity"),
                pl.col(payload_cols),
            ).struct.json_encode().alias("_evidence"),
        ))
    records = pl.concat(frames, how="vertical")
    first = records.filter(pl.col("_is_first"))
    maximum = records.filter(pl.col("_is_max"))
    for prefix, selected in [("first_onset", first), ("max_severity", maximum)]:
        evidence = selected.group_by(enc).agg(
            pl.col("_onset").min().alias(f"{prefix}_dt"),
            pl.col("_infection").unique().sort().str.join("; ")
            .alias(f"{prefix}_suspected_infection_criteria"),
            pl.col("_criteria").unique().sort().str.join("; ")
            .alias(f"{prefix}_sepsis_criteria"),
            pl.concat_str(
                pl.lit("["), pl.col("_evidence").unique().sort().str.join(","), pl.lit("]"),
            ).alias(f"{prefix}_evidence_json"),
        )
        result = result.join(evidence, on=enc, how="left", validate="1:1")
    return result.drop("first_onset_dt").sort(enc)


def write_sepsis_outcome_csv(dataframe: pl.DataFrame, path: str | Path) -> None:
    """Write and round-trip validate the CSV before the run is published."""
    dataframe.write_csv(path)
    restored = pl.read_csv(path, schema_overrides=dataframe.schema, try_parse_dates=True)
    if not restored.equals(dataframe):
        raise ValueError("Sepsis outcome CSV did not round-trip without changes")
