"""Memory-bounded encounter and temporal joins used by clinical criteria."""

from collections.abc import Sequence

import duckdb
import polars as pl


_ALLOWED_OPERATORS = {"<", "<=", ">", ">="}


def temporal_inner_join(
    left: pl.DataFrame,
    right: pl.DataFrame,
    *,
    encounter_col: str,
    comparisons: Sequence[tuple[str, str, str]],
) -> pl.DataFrame:
    """Join on encounter and temporal predicates without a Cartesian interim.

    Each comparison is ``(left_column, operator, right_column)``. DuckDB keeps
    equality and range conditions in one hash-join plan, so nonmatching pairs
    are not emitted and then filtered in a second dataframe operation.
    """
    if encounter_col not in left.columns or encounter_col not in right.columns:
        raise ValueError(f"Temporal join requires encounter column {encounter_col!r}")
    overlapping = sorted(
        set(left.columns).intersection(right.columns).difference({encounter_col})
    )
    if overlapping:
        raise ValueError(
            "Temporal join inputs have overlapping non-key columns: "
            f"{overlapping}"
        )
    predicates = [f'l."{encounter_col}" = r."{encounter_col}"']
    for left_col, operator, right_col in comparisons:
        if operator not in _ALLOWED_OPERATORS:
            raise ValueError(f"Unsupported temporal join operator: {operator!r}")
        if left_col not in left.columns or right_col not in right.columns:
            raise ValueError(
                "Temporal join comparison references a missing column: "
                f"{left_col!r} {operator} {right_col!r}"
            )
        predicates.append(f'l."{left_col}" {operator} r."{right_col}"')

    output_schema = {
        **left.schema,
        **{
            column: dtype for column, dtype in right.schema.items()
            if column != encounter_col
        },
    }
    with duckdb.connect() as connection:
        connection.register("left_frame", left)
        connection.register("right_frame", right)
        result = connection.sql(f"""
            SELECT l.*, r.* EXCLUDE ("{encounter_col}")
            FROM left_frame AS l
            INNER JOIN right_frame AS r
                ON {' AND '.join(predicates)}
        """).pl()
    # DuckDB cannot infer Arrow Null columns on empty frames. Restore every
    # source dtype so empty pathways cannot coerce timestamps during concat.
    return result.cast(output_schema)
