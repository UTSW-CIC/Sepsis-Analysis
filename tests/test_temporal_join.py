from datetime import datetime, timedelta

import polars as pl
import pytest

from src_strategy.utils.temporal_join import temporal_inner_join


START = datetime(2026, 1, 1)


def test_temporal_join_matches_legacy_join_filter_at_boundaries() -> None:
    windows = pl.DataFrame({
        "encounter": [1, 1, 2],
        "window_id": [1, 2, 3],
        "start": [START, START + timedelta(hours=4), START],
        "end": [START + timedelta(hours=2), START + timedelta(hours=6), START],
    })
    points = pl.DataFrame({
        "encounter": [1, 1, 1, 1, 2],
        "point_id": [1, 2, 3, 4, 5],
        "point": [
            START,
            START + timedelta(hours=2),
            START + timedelta(hours=3),
            START + timedelta(hours=6),
            START,
        ],
    })
    legacy = (
        windows.join(points, on="encounter", how="inner")
        .filter(pl.col("point").is_between("start", "end", closed="both"))
        .sort("encounter", "window_id", "point_id")
    )
    optimized = temporal_inner_join(
        windows,
        points,
        encounter_col="encounter",
        comparisons=[("start", "<=", "point"), ("end", ">=", "point")],
    ).sort("encounter", "window_id", "point_id")

    assert optimized.equals(legacy)


def test_temporal_join_preserves_empty_input_dtypes() -> None:
    left = pl.DataFrame(
        schema={"encounter": pl.Int64, "start": pl.Datetime, "label": pl.Null}
    )
    right = pl.DataFrame(
        schema={"encounter": pl.Int64, "point": pl.Datetime, "value": pl.Float64}
    )
    result = temporal_inner_join(
        left,
        right,
        encounter_col="encounter",
        comparisons=[("start", "<=", "point")],
    )

    assert dict(result.schema) == {
        **dict(left.schema),
        "point": pl.Datetime,
        "value": pl.Float64,
    }


def test_temporal_join_rejects_ambiguous_payload_columns() -> None:
    left = pl.DataFrame({"encounter": [1], "time": [START], "value": [1]})
    right = pl.DataFrame({"encounter": [1], "point": [START], "value": [2]})

    with pytest.raises(ValueError, match="overlapping non-key columns"):
        temporal_inner_join(
            left,
            right,
            encounter_col="encounter",
            comparisons=[("time", "<=", "point")],
        )
