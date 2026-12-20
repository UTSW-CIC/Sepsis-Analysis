"""Internal Streamlit dashboard for physician-versus-algorithm review."""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl
import streamlit as st

from src_strategy.physician_review.dashboard import (
    build_encounter_timeline,
    build_poa_heatmap,
    build_severity_comparison_bar,
    build_severity_heatmap,
    load_review_bundle,
)
from src_strategy.physician_review.preparation import ENCOUNTER_COL


def review_directory_argument() -> Path | None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--review-dir", type=Path)
    arguments, _ = parser.parse_known_args()
    return arguments.review_dir


@st.cache_data(show_spinner="Loading physician-review bundle…")
def load_data(review_dir: str):
    return load_review_bundle(review_dir)


def filter_cohort(cohort: pl.DataFrame) -> pl.DataFrame:
    st.sidebar.header("Cohort filters")
    reviewers = sorted(cohort["Reviewer"].unique().to_list())
    selected_reviewers = st.sidebar.multiselect(
        "Reviewer", reviewers, default=reviewers
    )
    comparisons = ["Concordant", "Algorithm higher", "Algorithm lower"]
    selected_comparisons = st.sidebar.multiselect(
        "Severity comparison", comparisons, default=comparisons
    )
    physician_severity = st.sidebar.multiselect(
        "Physician severity", [0, 1, 2, 3], default=[0, 1, 2, 3]
    )
    algorithm_severity = st.sidebar.multiselect(
        "Algorithm severity", [0, 1, 2, 3], default=[0, 1, 2, 3]
    )
    return cohort.filter(
        pl.col("Reviewer").is_in(selected_reviewers)
        & pl.col("severity_comparison").is_in(selected_comparisons)
        & pl.col("physician_severity").is_in(physician_severity)
        & pl.col("algorithm_severity").is_in(algorithm_severity)
    )


def cohort_overview(cohort: pl.DataFrame) -> None:
    st.header("Cohort overview")
    if cohort.height == 0:
        st.warning("No encounters match the selected filters.")
        return
    comparison_counts = {
        row["severity_comparison"]: row["len"]
        for row in cohort.group_by("severity_comparison").len().to_dicts()
    }
    poa_comparable = cohort.filter(pl.col("poa_comparable"))
    poa_arrival_agreement = poa_comparable.filter(
        pl.col("poa_comparison_arrival_48h") == "Concordant"
    ).height
    metrics = st.columns(6)
    metrics[0].metric("Reviewed", cohort.height)
    metrics[1].metric("Severity concordant", comparison_counts.get("Concordant", 0))
    metrics[2].metric(
        "Algorithm higher", comparison_counts.get("Algorithm higher", 0)
    )
    metrics[3].metric(
        "Algorithm lower", comparison_counts.get("Algorithm lower", 0)
    )
    metrics[4].metric("POA comparable", poa_comparable.height)
    metrics[5].metric(
        "POA agreement (+48h)",
        (
            f"{poa_arrival_agreement / poa_comparable.height:.1%}"
            if poa_comparable.height
            else "N/A"
        ),
    )
    left, right = st.columns(2)
    left.plotly_chart(build_severity_heatmap(cohort), use_container_width=True)
    right.plotly_chart(build_severity_comparison_bar(cohort), use_container_width=True)
    reference = st.radio(
        "Algorithm POA reference",
        ["Arrival +48 hours", "Inpatient admission"],
        horizontal=True,
    )
    column = (
        "algorithm_poa_arrival_48h"
        if reference == "Arrival +48 hours"
        else "algorithm_poa_admission"
    )
    st.plotly_chart(build_poa_heatmap(cohort, column), use_container_width=True)


def disagreement_explorer(cohort: pl.DataFrame) -> None:
    st.header("Disagreement explorer")
    if cohort.height == 0:
        st.warning("No encounters match the selected filters.")
        return
    display_columns = [
        ENCOUNTER_COL,
        "Reviewer",
        "physician_severity_raw",
        "physician_severity",
        "algorithm_severity",
        "severity_delta",
        "severity_comparison",
        "physician_poa_raw",
        "physician_poa",
        "algorithm_poa_arrival_48h",
        "algorithm_poa_admission",
        "poa_comparison_arrival_48h",
        "poa_comparison_admission",
        "algorithm_first_onset_dt",
        "algorithm_max_severity_dt",
        "first_onset_suspected_infection_criteria",
        "first_onset_sepsis_criteria",
        "max_severity_sepsis_criteria",
    ]
    st.dataframe(
        cohort.select(display_columns).sort(
            "severity_comparison", "severity_delta", ENCOUNTER_COL,
            descending=[False, True, False],
        ).to_pandas(),
        use_container_width=True,
        hide_index=True,
        height=620,
    )


def encounter_review(
    cohort: pl.DataFrame,
    evidence: pl.DataFrame,
    associations: pl.DataFrame,
) -> None:
    st.header("Encounter review")
    if cohort.height == 0:
        st.warning("No encounters match the selected filters.")
        return
    encounter_options = cohort.select(
        ENCOUNTER_COL,
        "Reviewer",
        "severity_comparison",
        "physician_severity",
        "algorithm_severity",
    ).sort("severity_comparison", ENCOUNTER_COL)
    labels = {
        row[ENCOUNTER_COL]: (
            f"{row[ENCOUNTER_COL]} — {row['severity_comparison']} "
            f"(physician {row['physician_severity']}, algorithm {row['algorithm_severity']})"
        )
        for row in encounter_options.iter_rows(named=True)
    }
    selected_encounter = st.selectbox(
        "Encounter",
        encounter_options[ENCOUNTER_COL].to_list(),
        format_func=lambda value: labels[value],
    )
    summary = cohort.filter(
        pl.col(ENCOUNTER_COL) == selected_encounter
    ).row(0, named=True)
    columns = st.columns(5)
    columns[0].metric("Reviewer", summary["Reviewer"])
    columns[1].metric("Physician severity", summary["physician_severity"])
    columns[2].metric("Algorithm severity", summary["algorithm_severity"])
    columns[3].metric("Physician POA", summary["physician_poa"] or "Unavailable")
    columns[4].metric(
        "Algorithm POA (+48h)", summary["algorithm_poa_arrival_48h"] or "N/A"
    )
    st.caption(
        "POA labels are compared descriptively because the physicians' POA "
        "reference definition is unknown."
    )
    display_level = st.radio(
        "Timeline detail",
        ["Determining only", "Determining + qualifying", "All evidence"],
        index=1,
        horizontal=True,
    )
    encounter_evidence = evidence.filter(
        pl.col(ENCOUNTER_COL) == selected_encounter
    )
    encounter_associations = associations.filter(
        pl.col(ENCOUNTER_COL) == selected_encounter
    )
    figure = build_encounter_timeline(
        summary,
        encounter_evidence,
        encounter_associations,
        display_level,
    )
    st.plotly_chart(figure, use_container_width=True)
    association_tab, evidence_tab = st.tabs(
        ["Qualifying associations", "Canonical evidence"]
    )
    with association_tab:
        st.dataframe(
            encounter_associations.to_pandas(),
            use_container_width=True,
            hide_index=True,
            height=420,
        )
    with evidence_tab:
        kind_options = sorted(encounter_evidence["evidence_kind"].unique().to_list())
        selected_kinds = st.multiselect(
            "Evidence kinds", kind_options, default=kind_options
        )
        st.dataframe(
            encounter_evidence.filter(
                pl.col("evidence_kind").is_in(selected_kinds)
            ).to_pandas(),
            use_container_width=True,
            hide_index=True,
            height=500,
        )


def main() -> None:
    st.set_page_config(
        page_title="Sepsis Physician Review",
        page_icon="🩺",
        layout="wide",
    )
    st.title("Sepsis physician review")
    review_dir = review_directory_argument()
    if review_dir is None:
        st.error(
            "Start the dashboard with `streamlit run physician_review_dashboard.py "
            "-- --review-dir <completed-review-bundle>`."
        )
        st.stop()
    try:
        cohort, evidence, associations, manifest = load_data(str(review_dir))
    except Exception as error:
        st.error(f"Could not load the review bundle: {error}")
        st.stop()

    filtered = filter_cohort(cohort)
    page = st.sidebar.radio(
        "View",
        ["Cohort overview", "Disagreement explorer", "Encounter review"],
    )
    st.sidebar.caption(
        f"Clinical run: {manifest['source_clinical_run']['run_timestamp_utc']}"
    )
    st.sidebar.caption(f"Filtered encounters: {filtered.height} / {cohort.height}")
    if page == "Cohort overview":
        cohort_overview(filtered)
    elif page == "Disagreement explorer":
        disagreement_explorer(filtered)
    else:
        encounter_review(filtered, evidence, associations)


if __name__ == "__main__":
    main()
