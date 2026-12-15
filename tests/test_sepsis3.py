from datetime import datetime, timedelta

import polars as pl
import pytest

from src_strategy.events.sepsis import (
    build_sepsis3_associations,
    build_sepsis3_encounter_summary,
)


START = datetime(2026, 1, 3)


def _anchors() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "EncounterEpicCsn": [1],
            "infection_anchor_id": [1],
            "infection_episode_id": [10],
            "criterion": ["iv_dt"],
            "infect_dt": [START],
            "criterion_met_dt": [START + timedelta(hours=1)],
            "suspicion_infection_type": ["IV+Culture"],
        }
    )


def _sepsis2(hours: list[float]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "EncounterEpicCsn": [1] * len(hours),
            "infection_anchor_id": [1] * len(hours),
            "criterion": ["iv_dt"] * len(hours),
            "infect_dt": [START] * len(hours),
            "criterion_met_dt": [START + timedelta(hours=1)] * len(hours),
            "suspicion_infection_type": ["IV+Culture"] * len(hours),
            "organ_episode_id": list(range(1, len(hours) + 1)),
            "first_organ_dysfunction_types": [["renal"]] * len(hours),
            "sepsis_2_flag": [1] * len(hours),
            "sepsis_2_dt": [
                START + timedelta(hours=value) for value in hours
            ],
        },
        schema_overrides={
            "EncounterEpicCsn": pl.Int64,
            "infection_anchor_id": pl.Int64,
            "organ_episode_id": pl.Int64,
            "first_organ_dysfunction_types": pl.List(pl.String),
            "sepsis_2_flag": pl.Int8,
            "sepsis_2_dt": pl.Datetime,
        },
    )


def _hypotension(hours: list[float]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "EncounterEpicCsn": [1] * len(hours),
            "raw_hypotension_episode_id": list(range(1, len(hours) + 1)),
            "hypotension_episode_start": [
                START + timedelta(hours=value) for value in hours
            ],
            "hypotension_episode_end": [
                START + timedelta(hours=value, minutes=30)
                for value in hours
            ],
            "effective_hypotension_flag": [1] * len(hours),
        },
        schema_overrides={
            "EncounterEpicCsn": pl.Int64,
            "raw_hypotension_episode_id": pl.Int64,
            "hypotension_episode_start": pl.Datetime,
            "hypotension_episode_end": pl.Datetime,
            "effective_hypotension_flag": pl.Int8,
        },
    )


def _lactate(hours: list[float]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "EncounterEpicCsn": [1] * len(hours),
            "lactate_gt2_evidence_id": list(range(1, len(hours) + 1)),
            "lactate_gt2_dt": [
                START + timedelta(hours=value) for value in hours
            ],
            "lactate_gt2_value": [3.0] * len(hours),
        },
        schema_overrides={
            "EncounterEpicCsn": pl.Int64,
            "lactate_gt2_evidence_id": pl.Int64,
            "lactate_gt2_dt": pl.Datetime,
            "lactate_gt2_value": pl.Float64,
        },
    )


def _vasopressors(rows: list[tuple[float, float]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "EncounterEpicCsn": [1] * len(rows),
            "shock_point_id": list(range(1, len(rows) + 1)),
            "shock_point_time": [
                START + timedelta(hours=admin) for _, admin in rows
            ],
            "vasopressor_order_time": [
                START + timedelta(hours=anchor) for anchor, _ in rows
            ],
            "vasopressor_administration_time": [
                START + timedelta(hours=admin) for _, admin in rows
            ],
            "vasopressor_anchor_time": [
                START + timedelta(hours=anchor) for anchor, _ in rows
            ],
            "qualifying_vasopressor_dose_count": [1] * len(rows),
            "qualifying_vasopressor_groupers": [
                ["Norepinephrine"] for _ in rows
            ],
        },
        schema_overrides={
            "EncounterEpicCsn": pl.Int64,
            "shock_point_id": pl.Int64,
            "shock_point_time": pl.Datetime,
            "vasopressor_order_time": pl.Datetime,
            "vasopressor_administration_time": pl.Datetime,
            "vasopressor_anchor_time": pl.Datetime,
            "qualifying_vasopressor_dose_count": pl.Int64,
            "qualifying_vasopressor_groupers": pl.List(pl.String),
        },
    )


def _associations(
    *,
    sepsis2_hours: list[float] | None = None,
    hypotension_hours: list[float] | None = None,
    lactate_hours: list[float] | None = None,
    vasopressor_rows: list[tuple[float, float]] | None = None,
) -> pl.DataFrame:
    return build_sepsis3_associations(
        _anchors(),
        _sepsis2(sepsis2_hours or []),
        _hypotension(hypotension_hours or []),
        _lactate(lactate_hours or []),
        _vasopressors(vasopressor_rows or []),
    )


def test_organ_pathways_require_occurrences_but_not_temporal_overlap() -> None:
    associations = _associations(
        sepsis2_hours=[10],
        hypotension_hours=[20],
        lactate_hours=[30],
    )

    assert associations.height == 2
    assert associations["sepsis_3_pathway"].to_list() == [
        "hypotension_sepsis2", "lactate_noncardiovascular_sepsis2",
    ]
    assert associations["sepsis_3_dt"].to_list() == [START, START]
    assert associations["sepsis_3_criterion_met_dt"].to_list() == [
        START + timedelta(hours=20), START + timedelta(hours=30),
    ]


def test_organ_pathway_window_boundaries_are_inclusive() -> None:
    associations = _associations(
        sepsis2_hours=[-48],
        hypotension_hours=[48],
        lactate_hours=[-48],
    )

    assert associations.height == 2
    assert associations["sepsis_3_dt"].to_list() == [
        START - timedelta(hours=48), START - timedelta(hours=48),
    ]
    assert associations["sepsis_3_criterion_met_dt"].to_list() == [
        START + timedelta(hours=48), START + timedelta(hours=1),
    ]


def test_outside_lactate_does_not_prevent_hypotension_pathway() -> None:
    associations = _associations(
        sepsis2_hours=[10],
        hypotension_hours=[20],
        lactate_hours=[48.1],
    )

    assert associations["sepsis_3_pathway"].to_list() == ["hypotension_sepsis2"]


def test_vasopressor_pathway_is_independent_of_sepsis2_and_uses_order_anchor() -> None:
    associations = _associations(vasopressor_rows=[(-10, 20)])

    assert associations.height == 1
    assert associations["sepsis_3_pathway"].to_list() == [
        "infection_vasopressor"
    ]
    assert associations["organ_episode_id"].to_list() == [None]
    assert associations["sepsis_3_dt"].to_list() == [
        START - timedelta(hours=10)
    ]
    assert associations["sepsis_3_criterion_met_dt"].to_list() == [
        START + timedelta(hours=20)
    ]


def test_vasopressor_pathway_uses_inclusive_administration_window() -> None:
    associations = _associations(
        vasopressor_rows=[(-60, -48), (0, 48), (0, 48.1)]
    )

    assert associations.height == 1
    assert associations["vasopressor_administration_time"].to_list() == [
        START - timedelta(hours=48),
    ]
    earliest_id = "vasopressor_earliest_evidence_shock_point_id"
    assert associations[earliest_id].to_list() == [1]


def test_vasopressor_pathway_reduces_to_one_row_without_changing_times() -> None:
    associations = _associations(
        vasopressor_rows=[(20, -10), (-30, 10), (-40, 48.1)]
    )

    assert associations.height == 1
    # The earliest administration is the deterministic representative row.
    assert associations["shock_point_id"].to_list() == [1]
    assert associations["vasopressor_administration_time"].to_list() == [
        START - timedelta(hours=10)
    ]
    # Independent reductions preserve the old all-pairs timestamp minima.
    earliest_id = "vasopressor_earliest_evidence_shock_point_id"
    assert associations[earliest_id].to_list() == [2]
    assert associations["sepsis_3_dt"].to_list() == [
        START - timedelta(hours=30)
    ]
    assert associations["sepsis_3_criterion_met_dt"].to_list() == [
        START + timedelta(hours=1)
    ]


def test_vasopressor_representative_tie_uses_lowest_shock_point_id() -> None:
    associations = _associations(vasopressor_rows=[(5, 10), (-5, 10)])

    assert associations.height == 1
    assert associations["shock_point_id"].to_list() == [1]
    earliest_id = "vasopressor_earliest_evidence_shock_point_id"
    assert associations[earliest_id].to_list() == [2]


def test_vasopressor_reduction_matches_all_pairs_timestamp_oracle() -> None:
    second = _anchors().with_columns(
        pl.lit(2, dtype=pl.Int64).alias("infection_anchor_id"),
        (pl.col("infect_dt") + timedelta(hours=100)).alias("infect_dt"),
        (pl.col("criterion_met_dt") + timedelta(hours=100)).alias(
            "criterion_met_dt"
        ),
    )
    anchors = pl.concat([_anchors(), second])
    points = _vasopressors(
        [(-60, -48), (20, 10), (-30, 48), (50, 52), (90, 100), (0, 148)]
    )
    result = build_sepsis3_associations(
        anchors,
        _sepsis2([]),
        _hypotension([]),
        _lactate([]),
        points,
    ).sort("infection_anchor_id")

    oracle = (
        anchors.with_columns(
            (pl.col("infect_dt") - timedelta(hours=48)).alias("window_start"),
            (pl.col("infect_dt") + timedelta(hours=48)).alias("window_end"),
        )
        .join(points, on="EncounterEpicCsn", how="inner")
        .filter(
            pl.col("vasopressor_administration_time").is_between(
                "window_start", "window_end", closed="both"
            )
        )
        .with_columns(
            pl.min_horizontal("infect_dt", "vasopressor_anchor_time").alias(
                "legacy_sepsis_3_dt"
            ),
            pl.max_horizontal(
                "criterion_met_dt", "vasopressor_administration_time"
            ).alias("legacy_criterion_met_dt"),
        )
        .group_by("infection_anchor_id")
        .agg(
            pl.col("legacy_sepsis_3_dt").min(),
            pl.col("legacy_criterion_met_dt").min(),
        )
        .sort("infection_anchor_id")
    )

    assert result.height == anchors.height
    assert result["sepsis_3_dt"].to_list() == oracle[
        "legacy_sepsis_3_dt"
    ].to_list()
    assert result["sepsis_3_criterion_met_dt"].to_list() == oracle[
        "legacy_criterion_met_dt"
    ].to_list()
    assert result["shock_point_id"].to_list() == [1, 4]


def test_or_composition_retains_all_three_pathways_and_summary_counts() -> None:
    associations = _associations(
        sepsis2_hours=[10],
        hypotension_hours=[20],
        lactate_hours=[30],
        vasopressor_rows=[(5, 15)],
    )
    encounters = pl.DataFrame({"EncounterEpicCsn": [1, 2]})

    summary = build_sepsis3_encounter_summary(encounters, associations)

    assert associations["sepsis_3_pathway"].sort().to_list() == [
        "hypotension_sepsis2",
        "infection_vasopressor",
        "lactate_noncardiovascular_sepsis2",
    ]
    assert summary["sepsis_3_flag"].to_list() == [1, 0]
    assert summary["sepsis_3_criterion_met_dt"].to_list() == [
        START + timedelta(hours=15),
        None,
    ]
    assert summary["sepsis_3_association_count"].to_list() == [3, 0]
    assert summary["sepsis_3_organ_episode_count"].to_list() == [1, 0]


@pytest.mark.parametrize("types,qualifies", [
    (["cardiovascular"], False),
    ([], False),
    (None, False),
    (["renal"], True),
    (["pulmonary"], True),
    (["hepatic"], True),
    (["coagulation"], True),
    (["neurological"], True),
    (["cardiovascular", "renal"], True),
])
def test_lactate_pathway_requires_other_organ(types, qualifies) -> None:
    organs = _sepsis2([10]).with_columns(
        pl.Series("first_organ_dysfunction_types", [types], dtype=pl.List(pl.String))
    )
    result = build_sepsis3_associations(
        _anchors(), organs, _hypotension([]), _lactate([20, 30]),
        _vasopressors([]),
    )
    assert result.height == (2 if qualifies else 0)
    if qualifies:
        assert result["sepsis_3_pathway"].unique().to_list() == [
            "lactate_noncardiovascular_sepsis2"
        ]


@pytest.mark.parametrize("hour,qualifies", [
    (-48, True), (48, True), (-48.01, False), (48.01, False),
])
@pytest.mark.parametrize("pathway", ["hypotension", "lactate"])
def test_independent_pathway_window_boundaries(hour, qualifies, pathway) -> None:
    result = _associations(
        sepsis2_hours=[0],
        hypotension_hours=[hour] if pathway == "hypotension" else [],
        lactate_hours=[hour] if pathway == "lactate" else [],
    )
    assert result.height == int(qualifies)


def test_all_pathways_require_the_same_infection_anchor() -> None:
    organs = _sepsis2([10]).with_columns(pl.lit(999).alias("infection_anchor_id"))
    result = build_sepsis3_associations(
        _anchors(), organs, _hypotension([20]), _lactate([30]),
        _vasopressors([]),
    )
    assert result.is_empty()
    result = build_sepsis3_associations(
        _anchors().head(0), _sepsis2([10]), _hypotension([20]), _lactate([30]),
        _vasopressors([(0, 20)]),
    )
    assert result.is_empty()


def test_pathway_validation_rejects_cardiovascular_only_lactate_evidence() -> None:
    from src_strategy.run_validation import (
        RunValidationError, validate_sepsis3_pathway_evidence,
    )
    organs = _sepsis2([10])
    result = _associations(sepsis2_hours=[10], lactate_hours=[20])
    assert validate_sepsis3_pathway_evidence(result, _anchors(), organs).passed
    invalid_organs = organs.with_columns(
        pl.lit(["cardiovascular"]).alias("first_organ_dysfunction_types")
    )
    invalid = result.with_columns(
        pl.lit(["cardiovascular"]).alias("first_organ_dysfunction_types")
    )
    with pytest.raises(RunValidationError):
        validate_sepsis3_pathway_evidence(invalid, _anchors(), invalid_organs)
    pressor_only = _associations(vasopressor_rows=[(0, 20)])
    assert validate_sepsis3_pathway_evidence(
        pressor_only, _anchors(), _sepsis2([])
    ).passed
    with pytest.raises(RunValidationError):
        validate_sepsis3_pathway_evidence(
            pl.concat([pressor_only, pressor_only]),
            _anchors(),
            _sepsis2([]),
        )
