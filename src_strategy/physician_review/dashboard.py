"""Read a physician-review bundle and build interactive Plotly figures."""

from __future__ import annotations

import json
from pathlib import Path

import plotly.graph_objects as go
import polars as pl

from .preparation import (
    ASSOCIATION_FILENAME,
    COHORT_FILENAME,
    ENCOUNTER_COL,
    EVIDENCE_FILENAME,
    REVIEW_MANIFEST_FILENAME,
)


SEVERITY_LABELS = ["No Sepsis", "Sepsis 1", "Sepsis 2", "Sepsis 3"]
TRACK_COLORS = [
    "#2563eb",
    "#dc2626",
    "#059669",
    "#7c3aed",
    "#d97706",
    "#0891b2",
    "#be123c",
    "#4f46e5",
    "#65a30d",
    "#9333ea",
]


def load_review_bundle(
    review_dir: str | Path,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, dict[str, object]]:
    """Load a complete review bundle without falling back to partial output."""
    review_dir = Path(review_dir)
    if not review_dir.is_dir():
        raise FileNotFoundError(f"Review directory does not exist: {review_dir}")
    if review_dir.name.endswith(".incomplete"):
        raise ValueError("Dashboard cannot consume an incomplete review bundle")
    if not (review_dir / "_SUCCESS").is_file():
        raise FileNotFoundError("Review bundle is missing _SUCCESS")
    required = [
        COHORT_FILENAME,
        EVIDENCE_FILENAME,
        ASSOCIATION_FILENAME,
        REVIEW_MANIFEST_FILENAME,
    ]
    missing = [name for name in required if not (review_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Review bundle is missing files: {missing}")
    manifest = json.loads(
        (review_dir / REVIEW_MANIFEST_FILENAME).read_text(encoding="utf-8")
    )
    if manifest.get("status") != "complete":
        raise ValueError("Review manifest is not complete")
    return (
        pl.read_parquet(review_dir / COHORT_FILENAME),
        pl.read_parquet(review_dir / EVIDENCE_FILENAME),
        pl.read_parquet(review_dir / ASSOCIATION_FILENAME),
        manifest,
    )


def severity_matrix(cohort: pl.DataFrame) -> list[list[int]]:
    """Return algorithm rows by physician columns on the approved 0–3 scale."""
    counts = {
        (row["algorithm_severity"], row["physician_severity"]): row["len"]
        for row in cohort.group_by(
            "algorithm_severity", "physician_severity"
        ).len().to_dicts()
    }
    return [
        [counts.get((algorithm, physician), 0) for physician in range(4)]
        for algorithm in range(4)
    ]


def build_severity_heatmap(cohort: pl.DataFrame) -> go.Figure:
    matrix = severity_matrix(cohort)
    figure = go.Figure(
        go.Heatmap(
            z=matrix,
            x=SEVERITY_LABELS,
            y=SEVERITY_LABELS,
            text=matrix,
            texttemplate="%{text}",
            colorscale="Blues",
            hovertemplate=(
                "Physician: %{x}<br>Algorithm: %{y}<br>Encounters: %{z}<extra></extra>"
            ),
            colorbar={"title": "Encounters"},
        )
    )
    figure.update_layout(
        title="Physician vs algorithm severity",
        xaxis_title="Physician severity",
        yaxis_title="Algorithm severity",
        template="plotly_white",
        height=460,
    )
    return figure


def build_poa_heatmap(cohort: pl.DataFrame, algorithm_column: str) -> go.Figure:
    comparable = cohort.filter(pl.col("poa_comparable"))
    labels = ["POA", "NPOA"]
    counts = {
        (row[algorithm_column], row["physician_poa"]): row["len"]
        for row in comparable.group_by(
            algorithm_column, "physician_poa"
        ).len().to_dicts()
    }
    matrix = [
        [counts.get((algorithm, physician), 0) for physician in labels]
        for algorithm in labels
    ]
    reference = (
        "Arrival +48 hours"
        if algorithm_column == "algorithm_poa_arrival_48h"
        else "Inpatient admission"
    )
    figure = go.Figure(
        go.Heatmap(
            z=matrix,
            x=labels,
            y=labels,
            text=matrix,
            texttemplate="%{text}",
            colorscale="Teal",
            hovertemplate=(
                "Physician: %{x}<br>Algorithm: %{y}<br>Encounters: %{z}<extra></extra>"
            ),
            colorbar={"title": "Encounters"},
        )
    )
    figure.update_layout(
        title=f"POA comparison — {reference}",
        xaxis_title="Physician POA",
        yaxis_title="Algorithm POA",
        template="plotly_white",
        height=460,
    )
    return figure


def build_severity_comparison_bar(cohort: pl.DataFrame) -> go.Figure:
    order = ["Concordant", "Algorithm higher", "Algorithm lower"]
    counts = {
        row["severity_comparison"]: row["len"]
        for row in cohort.group_by("severity_comparison").len().to_dicts()
    }
    values = [counts.get(label, 0) for label in order]
    figure = go.Figure(
        go.Bar(
            x=order,
            y=values,
            text=values,
            textposition="outside",
            marker_color=["#059669", "#dc2626", "#2563eb"],
            hovertemplate="%{x}: %{y}<extra></extra>",
        )
    )
    figure.update_layout(
        title="Severity agreement direction",
        xaxis_title=None,
        yaxis_title="Encounters",
        template="plotly_white",
        height=400,
        showlegend=False,
    )
    return figure


def _hover_text(data: pl.DataFrame) -> list[str]:
    return [
        "<br>".join(
            [
                f"<b>{row['label']}</b>",
                f"Kind: {row['evidence_kind']}",
                f"Start: {row['start_dt']}",
                f"End: {row['end_dt']}" if row["end_dt"] is not None else "",
                f"Value: {row['value']}" if row["value"] is not None else "",
                f"Details: {row['details']}" if row["details"] else "",
                f"Source: {row['source_table']}",
                (
                    f"Source event: {row['source_event_id']}"
                    if row["source_event_id"]
                    else ""
                ),
            ]
        )
        for row in data.iter_rows(named=True)
    ]


def build_encounter_timeline(
    encounter_summary: dict[str, object],
    evidence: pl.DataFrame,
    associations: pl.DataFrame,
    display_level: str,
) -> go.Figure:
    """Plot determining, qualifying, or complete evidence for one encounter."""
    valid_levels = {"Determining only", "Determining + qualifying", "All evidence"}
    if display_level not in valid_levels:
        raise ValueError(f"Unknown timeline display level: {display_level}")

    if display_level == "Determining only":
        displayed_events = evidence.head(0)
        displayed_associations = associations.filter(
            pl.col("is_first_determining") | pl.col("is_max_determining")
        )
    elif display_level == "Determining + qualifying":
        displayed_events = evidence.filter(
            pl.col("evidence_kind").is_in(
                ["criterion anchor", "criterion episode", "derived state"]
            )
        )
        displayed_associations = associations
    else:
        displayed_events = evidence
        displayed_associations = associations

    figure = go.Figure()
    tracks = displayed_events["track"].unique(maintain_order=True).to_list()
    color_by_track = {
        track: TRACK_COLORS[index % len(TRACK_COLORS)]
        for index, track in enumerate(tracks)
    }
    for track in tracks:
        track_data = displayed_events.filter(pl.col("track") == track)
        intervals = track_data.filter(
            pl.col("end_dt").is_not_null()
            & (pl.col("end_dt") > pl.col("start_dt"))
        )
        points = track_data.join(
            intervals.select(ENCOUNTER_COL, "evidence_id"),
            on=[ENCOUNTER_COL, "evidence_id"],
            how="anti",
        )
        if intervals.height:
            x_values: list[object] = []
            y_values: list[object] = []
            hover_values: list[object] = []
            for row, hover in zip(
                intervals.iter_rows(named=True), _hover_text(intervals)
            ):
                x_values.extend([row["start_dt"], row["end_dt"], None])
                y_values.extend([track, track, None])
                hover_values.extend([hover, hover, None])
            figure.add_trace(
                go.Scatter(
                    x=x_values,
                    y=y_values,
                    mode="lines",
                    line={"width": 9, "color": color_by_track[track]},
                    name=track,
                    text=hover_values,
                    hovertemplate="%{text}<extra></extra>",
                    legendgroup=track,
                )
            )
        if points.height:
            figure.add_trace(
                go.Scattergl(
                    x=points["start_dt"].to_list(),
                    y=[track] * points.height,
                    mode="markers",
                    marker={"size": 8, "color": color_by_track[track]},
                    name=track,
                    text=_hover_text(points),
                    hovertemplate="%{text}<extra></extra>",
                    legendgroup=track,
                    showlegend=not intervals.height,
                )
            )

    if displayed_associations.height:
        association_tracks = [
            f"Sepsis {severity} associations"
            for severity in sorted(displayed_associations["severity"].unique())
        ]
        tracks.extend(association_tracks)
        for severity in sorted(displayed_associations["severity"].unique()):
            data = displayed_associations.filter(pl.col("severity") == severity)
            determining = data["is_first_determining"] | data["is_max_determining"]
            hover = [
                "<br>".join(
                    [
                        f"<b>Sepsis {severity} association</b>",
                        f"Onset evidence: {row['association_onset_dt']}",
                        f"Criterion completed: {row['criterion_met_dt']}",
                        f"Pathway: {row['pathway']}" if row["pathway"] else "",
                        (
                            "Determining: first onset"
                            if row["is_first_determining"]
                            else ""
                        ),
                        (
                            "Determining: maximum severity"
                            if row["is_max_determining"]
                            else ""
                        ),
                    ]
                )
                for row in data.iter_rows(named=True)
            ]
            figure.add_trace(
                go.Scattergl(
                    x=data["association_onset_dt"].to_list(),
                    y=[f"Sepsis {severity} associations"] * data.height,
                    mode="markers",
                    marker={
                        "size": [13 if value else 7 for value in determining],
                        "symbol": ["diamond" if value else "circle" for value in determining],
                        "color": ["#dc2626" if value else "#94a3b8" for value in determining],
                        "line": {"width": 1, "color": "white"},
                    },
                    name=f"Sepsis {severity} associations",
                    text=hover,
                    hovertemplate="%{text}<extra></extra>",
                )
            )

    reference_lines = [
        ("Arrival", encounter_summary.get("Arrival_Instant"), "#111827", "dash"),
        (
            "Admission",
            encounter_summary.get("InpatientAdmissionInstant"),
            "#475569",
            "dot",
        ),
        (
            "Arrival +48h",
            encounter_summary.get("arrival_plus_48h"),
            "#d97706",
            "dashdot",
        ),
        (
            "First onset",
            encounter_summary.get("algorithm_first_onset_dt"),
            "#dc2626",
            "solid",
        ),
        (
            "Maximum severity",
            encounter_summary.get("algorithm_max_severity_dt"),
            "#7c3aed",
            "solid",
        ),
    ]
    for name, timestamp, color, dash in reference_lines:
        if timestamp is None:
            continue
        figure.add_vline(x=timestamp, line_color=color, line_dash=dash, line_width=2)
        figure.add_annotation(
            x=timestamp,
            y=1.02,
            yref="paper",
            text=name,
            showarrow=False,
            font={"size": 10, "color": color},
            textangle=-35,
        )

    figure.update_layout(
        title=f"Encounter {encounter_summary[ENCOUNTER_COL]} evidence timeline",
        template="plotly_white",
        height=max(520, 35 * max(len(set(tracks)), 1) + 220),
        xaxis_title="Encounter time",
        yaxis_title=None,
        hovermode="closest",
        legend={"orientation": "h", "y": -0.18},
        margin={"l": 210, "r": 30, "t": 100, "b": 120},
    )
    return figure
