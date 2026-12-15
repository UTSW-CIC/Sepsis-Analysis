"""Reconstruct pulmonary state from explicit start and termination evidence."""

from datetime import timedelta

import polars as pl

from ...configs.pulmonarydysfunction import (
    PulmonaryDysfunctionConfig,
    PulmonaryTerminationCriterionName,
    pulmonary_dysfunction_config,
)
from ...utils.logger import get_logger
from .exclusions import build_pulmonary_exclusion_evidence
from .pipeline import (
    build_pulmonary_pf_start_pipeline,
    build_pulmonary_pf_termination_pipeline,
    build_pulmonary_raw_start_pipeline,
    build_pulmonary_raw_termination_pipeline,
)


logger = get_logger(__name__)


_CHANGE_TIME = "_pulmonary_change_time"
_TRANSITION_TYPE = "_pulmonary_transition_type"
_TRANSITION_STATE = "_pulmonary_transition_state"
_TRANSITION_EVENT_IDS = "_pulmonary_transition_event_ids"


def _timeline_schema(
    df_events: pl.DataFrame,
    config: PulmonaryDysfunctionConfig,
) -> dict[str, pl.DataType]:
    event_time_type = df_events.schema[config.event_dt_col]
    return {
        config.encounter_col: df_events.schema[config.encounter_col],
        config.state_time_col: event_time_type,
        config.pulmonary_dysfunction_flag: pl.Int8,
        config.transition_time_col: event_time_type,
        config.transition_type_col: pl.List(pl.String),
        config.transition_event_ids_col: pl.List(
            df_events.schema[config.event_id]
        ),
        config.exclusions.flag_col: pl.Int8,
        config.exclusions.reason_col: pl.List(pl.String),
        config.exclusions.evidence_time_col: pl.List(event_time_type),
    }


def _raw_transition_rows(
    df_events: pl.DataFrame,
    config: PulmonaryDysfunctionConfig,
) -> pl.DataFrame:
    relevant_groupers = [
        config.vent_documentation.start_grouper,
        config.vent_documentation.termination_grouper,
        config.vent_onoff.grouper,
        config.o2_delivery.mechanical_grouper,
        config.o2_delivery.high_flow_grouper,
        *config.o2_delivery.all_termination_groupers,
    ]
    relevant = df_events.filter(
        (pl.col(config.type_col) == config.raw_transition_type_value)
        & pl.col(config.grouper_col).is_in(relevant_groupers)
    )

    vent_onoff = config.vent_onoff
    known_vent_values = [
        *vent_onoff.classified_non_null_values,
        config.exclusions.home_vent_value,
    ]
    unclassified_vent_count = relevant.filter(
        (pl.col(config.grouper_col) == vent_onoff.grouper)
        & (
            (
                pl.col(config.raw_val_col).is_not_null()
                & ~pl.col(config.raw_val_col).is_in(known_vent_values)
            )
            | (
                pl.col(config.raw_val_col).is_null()
                & pl.lit(not vent_onoff.null_value_terminates)
            )
        )
    ).height
    if unclassified_vent_count:
        # Report only the count: raw EHR values may contain sensitive text.
        logger.warning(
            "Pulmonary state ignored %s unclassified Vent On/Off events",
            unclassified_vent_count,
        )

    started = build_pulmonary_raw_start_pipeline(config).process(relevant)
    scored = build_pulmonary_raw_termination_pipeline(config).process(started)

    vent_documentation = config.vent_documentation
    vent_onoff = config.vent_onoff
    o2 = config.o2_delivery
    immediate_rows = (
        scored.filter(
            (pl.col(config.start_flag_col) == 1)
            | (pl.col(config.termination_flag_col) == 1)
        )
        .with_columns(
            pl.when(pl.col(vent_documentation.termination_flag_col) == 1)
            .then(pl.lit("vent_documentation_termination"))
            .when(pl.col(vent_onoff.termination_flag_col) == 1)
            .then(pl.lit("vent_onoff_termination"))
            .when(pl.col(o2.termination_flag_col) == 1)
            .then(pl.lit("o2_delivery_termination"))
            .when(pl.col(vent_documentation.start_flag_col) == 1)
            .then(pl.lit("vent_documentation_start"))
            .when(pl.col(vent_onoff.start_flag_col) == 1)
            .then(pl.lit("vent_onoff_start"))
            .when(pl.col(o2.start_flag_col) == 1)
            .then(pl.lit("mechanical_o2_start"))
            .when(pl.col(o2.high_flow_start_flag_col) == 1)
            .then(pl.lit("high_flow_o2_start"))
            .otherwise(pl.lit(None, dtype=pl.String))
            .alias(_TRANSITION_TYPE),
            pl.concat_list(pl.col(config.event_id)).alias(
                _TRANSITION_EVENT_IDS
            ),
        )
        .select(
            config.encounter_col,
            pl.col(config.event_dt_col).alias(_CHANGE_TIME),
            config.start_flag_col,
            config.termination_flag_col,
            _TRANSITION_TYPE,
            _TRANSITION_EVENT_IDS,
        )
    )
    delayed_rows = _nighttime_bilevel_24h_start_rows(scored, df_events, config)
    return pl.concat([immediate_rows, delayed_rows], how="vertical_relaxed")


def _nighttime_bilevel_24h_start_rows(
    scored: pl.DataFrame,
    df_events: pl.DataFrame,
    config: PulmonaryDysfunctionConfig,
) -> pl.DataFrame:
    """Create starts for uninterrupted nighttime BiPAP/CPAP lasting 24h."""
    o2 = config.o2_delivery
    encounter_col = config.encounter_col
    event_dt_col = config.event_dt_col
    event_id_col = config.event_id
    duration = timedelta(hours=o2.nighttime_minimum_duration_hours)

    terminations = (
        scored.filter(pl.col(config.termination_flag_col) == 1)
        .select(
            encounter_col,
            pl.col(event_dt_col).alias("_bilevel_termination_time"),
        )
        .unique()
        .sort(encounter_col, "_bilevel_termination_time")
    )
    hour = pl.col(event_dt_col).dt.hour()
    candidates = (
        scored.filter(
            (pl.col(config.grouper_col) == o2.mechanical_grouper)
            & pl.col(config.raw_val_col).is_in(o2.daytime_limited_values)
            & (
                (hour < o2.daytime_start_hour)
                | (hour >= o2.daytime_end_hour)
            )
        )
        .select(encounter_col, event_dt_col, event_id_col)
        .sort(encounter_col, event_dt_col)
    )
    if candidates.is_empty():
        return pl.DataFrame(schema={
            encounter_col: scored.schema[encounter_col],
            _CHANGE_TIME: scored.schema[event_dt_col],
            config.start_flag_col: pl.Int8,
            config.termination_flag_col: pl.Int8,
            _TRANSITION_TYPE: pl.String,
            _TRANSITION_EVENT_IDS: pl.List(scored.schema[event_id_col]),
        })

    # A termination divides support into episodes. Repeated nighttime
    # documentation within one episode does not reset its 24-hour clock.
    if terminations.is_empty():
        candidates = candidates.with_columns(
            pl.lit(None, dtype=scored.schema[event_dt_col]).alias(
                "_prior_bilevel_termination_time"
            )
        )
    else:
        candidates = candidates.join_asof(
            terminations.rename({
                "_bilevel_termination_time": (
                    "_prior_bilevel_termination_time"
                )
            }),
            left_on=event_dt_col,
            right_on="_prior_bilevel_termination_time",
            by=encounter_col,
            strategy="backward",
            check_sortedness=False,
        ).filter(
            pl.col("_prior_bilevel_termination_time").is_null()
            | (
                pl.col("_prior_bilevel_termination_time")
                < pl.col(event_dt_col)
            )
        )

    episode_starts = (
        candidates.group_by(
            encounter_col,
            "_prior_bilevel_termination_time",
            maintain_order=True,
        )
        .agg(
            pl.col(event_dt_col).first(),
            pl.col(event_id_col).first(),
        )
        .with_columns(
            (pl.col(event_dt_col) + duration).alias(_CHANGE_TIME)
        )
        .sort(encounter_col, event_dt_col)
    )
    if not terminations.is_empty():
        episode_starts = episode_starts.join_asof(
            terminations,
            left_on=event_dt_col,
            right_on="_bilevel_termination_time",
            by=encounter_col,
            strategy="forward",
            allow_exact_matches=False,
            check_sortedness=False,
        )
    else:
        episode_starts = episode_starts.with_columns(
            pl.lit(None, dtype=scored.schema[event_dt_col]).alias(
                "_bilevel_termination_time"
            )
        )

    encounter_ends = df_events.group_by(encounter_col).agg(
        pl.col(event_dt_col).max().alias("_encounter_end")
    )
    return (
        episode_starts.join(
            encounter_ends,
            on=encounter_col,
            how="left",
            validate="m:1",
        )
        .filter(
            (pl.col("_encounter_end") >= pl.col(_CHANGE_TIME))
            & (
                pl.col("_bilevel_termination_time").is_null()
                | (
                    pl.col("_bilevel_termination_time")
                    >= pl.col(_CHANGE_TIME)
                )
            )
        )
        .select(
            encounter_col,
            _CHANGE_TIME,
            pl.lit(1, dtype=pl.Int8).alias(config.start_flag_col),
            pl.lit(0, dtype=pl.Int8).alias(config.termination_flag_col),
            pl.lit("bipap_cpap_24h_start").alias(_TRANSITION_TYPE),
            pl.concat_list(pl.col(event_id_col)).alias(
                _TRANSITION_EVENT_IDS
            ),
        )
    )


def _pf_transition_rows(
    df_pf_events: pl.DataFrame,
    config: PulmonaryDysfunctionConfig,
) -> pl.DataFrame:
    pf = config.pf
    pf_termination_enabled = (
        PulmonaryTerminationCriterionName.PF_RATIO
        in config.selected_termination
    )
    started = build_pulmonary_pf_start_pipeline(config).process(df_pf_events)
    if pf_termination_enabled:
        scored = build_pulmonary_pf_termination_pipeline(config).process(
            started
        )
        transition_type = (
            pl.when(pl.col(pf.termination_flag_col) == 1)
            .then(pl.lit("pf_ratio_termination"))
            .when(pl.col(pf.start_flag_col) == 1)
            .then(pl.lit("pf_ratio_start"))
            .otherwise(pl.lit(None, dtype=pl.String))
        )
    else:
        # P/F recovery is not a termination criterion. Supply the neutral
        # combined flag needed by the common transition-row filter without
        # creating a P/F termination evidence column.
        scored = started.with_columns(
            pl.lit(0, dtype=pl.Int8).alias(config.termination_flag_col)
        )
        transition_type = (
            pl.when(pl.col(pf.start_flag_col) == 1)
            .then(pl.lit("pf_ratio_start"))
            .otherwise(pl.lit(None, dtype=pl.String))
        )

    return (
        scored.filter(
            (pl.col(config.start_flag_col) == 1)
            | (pl.col(config.termination_flag_col) == 1)
        )
        .with_columns(
            transition_type.alias(_TRANSITION_TYPE),
            pl.concat_list(
                pf.pao2_event_id_col,
                pf.fio2_event_id_col,
            ).alias(_TRANSITION_EVENT_IDS),
        )
        .select(
            config.encounter_col,
            pl.col(pf.pf_ratio_time_col).alias(_CHANGE_TIME),
            config.start_flag_col,
            config.termination_flag_col,
            _TRANSITION_TYPE,
            _TRANSITION_EVENT_IDS,
        )
    )


def build_pulmonary_state_timeline(
    df_events: pl.DataFrame,
    df_pf_events: pl.DataFrame,
    *,
    config: PulmonaryDysfunctionConfig = pulmonary_dysfunction_config,
) -> pl.DataFrame:
    """Return pulmonary state at encounter bounds and every transition time."""
    missing_events = sorted(
        set(config.required_event_columns).difference(df_events.columns)
    )
    if missing_events:
        raise ValueError(
            "Pulmonary state event input is missing required columns: "
            f"{missing_events}"
        )
    missing_pf = sorted(
        set(config.required_pf_columns).difference(df_pf_events.columns)
    )
    if missing_pf:
        raise ValueError(
            "Pulmonary state P/F input is missing required columns: "
            f"{missing_pf}"
        )

    output_schema = _timeline_schema(df_events, config)
    if df_events.is_empty():
        return pl.DataFrame(schema=output_schema)
    if df_events.select(
        pl.any_horizontal(
            pl.col([config.encounter_col, config.event_dt_col]).is_null()
        ).any()
    ).item():
        raise ValueError(
            "Pulmonary state encounter identifiers and timestamps cannot be null"
        )

    bounds = df_events.group_by(config.encounter_col).agg(
        pl.col(config.event_dt_col).min().alias("_encounter_start"),
        pl.col(config.event_dt_col).max().alias("_encounter_end"),
    )
    transition_rows = pl.concat(
        [
            _raw_transition_rows(df_events, config),
            _pf_transition_rows(df_pf_events, config),
        ],
        how="vertical_relaxed",
    )
    transitions = (
        transition_rows.group_by(config.encounter_col, _CHANGE_TIME)
        .agg(
            pl.col(config.start_flag_col).max(),
            pl.col(config.termination_flag_col).max(),
            pl.col(_TRANSITION_TYPE)
            .drop_nulls()
            .unique()
            .sort()
            .alias(config.transition_type_col),
            pl.col(_TRANSITION_EVENT_IDS)
            .explode()
            .drop_nulls()
            .unique()
            .sort()
            .alias(config.transition_event_ids_col),
        )
        # Approved decision: termination wins when start and termination
        # evidence occur at the same encounter timestamp.
        .with_columns(
            pl.when(pl.col(config.termination_flag_col) == 1)
            .then(pl.lit(0, dtype=pl.Int8))
            .when(pl.col(config.start_flag_col) == 1)
            .then(pl.lit(1, dtype=pl.Int8))
            .otherwise(pl.lit(None, dtype=pl.Int8))
            .alias(_TRANSITION_STATE),
            pl.col(_CHANGE_TIME).alias(config.transition_time_col),
        )
        .sort(config.encounter_col, _CHANGE_TIME)
    )

    points = pl.concat(
        [
            bounds.select(
                config.encounter_col,
                pl.col("_encounter_start").alias(_CHANGE_TIME),
            ),
            bounds.select(
                config.encounter_col,
                pl.col("_encounter_end").alias(_CHANGE_TIME),
            ),
            transitions.select(config.encounter_col, _CHANGE_TIME),
        ],
        how="vertical",
    ).unique().sort(config.encounter_col, _CHANGE_TIME)

    if transitions.is_empty():
        points = points.with_columns(
            pl.lit(None, dtype=pl.Int8).alias(_TRANSITION_STATE),
            pl.lit(None, dtype=df_events.schema[config.event_dt_col]).alias(
                config.transition_time_col
            ),
            pl.lit(None, dtype=pl.List(pl.String)).alias(
                config.transition_type_col
            ),
            pl.lit(
                None,
                dtype=pl.List(df_events.schema[config.event_id]),
            ).alias(config.transition_event_ids_col),
        )
    else:
        points = points.join_asof(
            transitions.select(
                config.encounter_col,
                _CHANGE_TIME,
                _TRANSITION_STATE,
                config.transition_time_col,
                config.transition_type_col,
                config.transition_event_ids_col,
            ),
            on=_CHANGE_TIME,
            by=config.encounter_col,
            strategy="backward",
            check_sortedness=False,
        )

    exclusion_evidence = build_pulmonary_exclusion_evidence(
        df_events,
        config=config,
    )
    exclusions = exclusion_evidence.group_by(config.encounter_col).agg(
        pl.col(config.exclusions.flag_col).max(),
        pl.col(config.exclusions.reason_col)
        .unique()
        .sort()
        .alias(config.exclusions.reason_col),
        pl.col(config.exclusions.evidence_time_col)
        .sort()
        .alias(config.exclusions.evidence_time_col),
    )
    points = points.join(
        exclusions,
        on=config.encounter_col,
        how="left",
        validate="m:1",
    ).with_columns(
        pl.col(config.exclusions.flag_col).fill_null(0).cast(pl.Int8)
    )

    # Approved decision: an encounter-level dependency exclusion forces the
    # pulmonary state to 0 for the entire encounter without deleting evidence.
    # Approved decision: before the first transition, do not fill the null
    # state; null explicitly represents unknown pulmonary evidence.
    state = (
        pl.when(pl.col(config.exclusions.flag_col) == 1)
        .then(pl.lit(0, dtype=pl.Int8))
        .otherwise(pl.col(_TRANSITION_STATE))
    )
    return (
        points.with_columns(
            pl.col(_CHANGE_TIME).alias(config.state_time_col),
            state.alias(config.pulmonary_dysfunction_flag),
        )
        .select(output_schema.keys())
        .sort(config.encounter_col, config.state_time_col)
    )


def build_pulmonary_state_segments(
    df_events: pl.DataFrame,
    df_pf_events: pl.DataFrame,
    *,
    df_state_timeline: pl.DataFrame | None = None,
    config: PulmonaryDysfunctionConfig = pulmonary_dysfunction_config,
) -> pl.DataFrame:
    """Convert pulmonary state change points into half-open intervals."""
    timeline = (
        build_pulmonary_state_timeline(
            df_events,
            df_pf_events,
            config=config,
        )
        if df_state_timeline is None
        else df_state_timeline
    )
    return (
        timeline.with_columns(
            pl.col(config.state_time_col).alias(config.segment_start_col),
            pl.col(config.state_time_col)
            .shift(-1)
            .over(config.encounter_col)
            .alias(config.segment_end_col),
        )
        .filter(
            pl.col(config.segment_end_col).is_not_null()
            & (
                pl.col(config.segment_end_col)
                > pl.col(config.segment_start_col)
            )
        )
        .drop(config.state_time_col)
    )
