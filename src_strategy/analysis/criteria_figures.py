"""Figures for SIRS, Sepsis 3, and pulmonary criterion attribution."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import polars as pl
import seaborn as sns

from .figure_config import CALCULATED_COLOR, Phase4FigureConfig


_PATHWAY_LABELS = {
    "hypotension_sepsis2": "Hypotension + Sepsis 2",
    "lactate_noncardiovascular_sepsis2": "Lactate >2 + noncardiovascular Sepsis 2",
    "infection_vasopressor": "Infection + vasopressor",
}


def _display(value: str) -> str:
    return value.replace("_", " ").replace(" + ", " +\n")


def _save(fig: plt.Figure, path: Path, dpi: int) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def _plot_horizontal_counts(
    table: pl.DataFrame,
    *,
    label_col: str,
    title: str,
    denominator_note: str,
    filename: str,
    output_dir: Path,
    config: Phase4FigureConfig,
) -> None:
    """Render a readable count/rate chart from a patient-neutral table."""
    ordered = table.sort("encounter_count", label_col)
    height = max(4.0, 0.42 * max(ordered.height, 1) + 1.8)
    fig, ax = plt.subplots(figsize=(12, height))
    if ordered.is_empty():
        ax.text(0.5, 0.5, "No qualifying encounters", ha="center", va="center")
        ax.set_axis_off()
    else:
        labels = [_display(value) for value in ordered[label_col].to_list()]
        counts = np.asarray(ordered["encounter_count"].to_list(), dtype=float)
        proportions = ordered["proportion"].to_list()
        bars = ax.barh(labels, counts, color=CALCULATED_COLOR)
        padding = max(counts.max() * 0.01, 0.2)
        for bar, count, proportion in zip(bars, counts, proportions):
            ax.text(
                count + padding,
                bar.get_y() + bar.get_height() / 2,
                f"{int(count):,} ({proportion:.1%})",
                va="center",
                fontsize=9,
            )
        ax.set_xlim(0, max(counts.max() * 1.28, 1))
        ax.set_xlabel("Encounters")
        sns.despine(ax=ax)
    ax.set_title(f"{title}\n{denominator_note}")
    _save(fig, output_dir / filename, config.dpi)


def plot_sirs_criterion_contributions(
    criteria: pl.DataFrame,
    combinations: pl.DataFrame,
    *,
    output_dir: Path,
    config: Phase4FigureConfig,
) -> None:
    """Plot nonexclusive SIRS contributors and exclusive combinations."""
    _plot_horizontal_counts(
        criteria,
        label_col="sirs_criterion",
        title="SIRS Criteria Contributing to Final Sepsis 1",
        denominator_note=(
            "Percent of final Sepsis 1 encounters; criteria are nonexclusive"
        ),
        filename="sirs_criterion_contributions.png",
        output_dir=output_dir,
        config=config,
    )
    _plot_horizontal_counts(
        combinations,
        label_col="sirs_combination",
        title="SIRS Criterion Combinations for Final Sepsis 1",
        denominator_note="Mutually exclusive determining combinations",
        filename="sirs_criterion_combinations.png",
        output_dir=output_dir,
        config=config,
    )


def plot_sepsis3_pathway_attribution(
    pathways: pl.DataFrame,
    organs: pl.DataFrame,
    focused_groups: pl.DataFrame,
    *,
    output_dir: Path,
    config: Phase4FigureConfig,
) -> None:
    """Plot nonexclusive pathways and organ attribution within pathways."""
    pathway_plot = pathways.with_columns(
        pl.col("sepsis_3_pathway")
        .replace_strict(_PATHWAY_LABELS)
        .alias("pathway_label")
    )
    _plot_horizontal_counts(
        pathway_plot,
        label_col="pathway_label",
        title="Qualifying Pathways Among Final Sepsis 3 Encounters",
        denominator_note=(
            "Percent of final Sepsis 3 encounters; pathways are nonexclusive"
        ),
        filename="sepsis3_pathway_attribution.png",
        output_dir=output_dir,
        config=config,
    )

    organ_plot = organs.with_columns(
        pl.concat_str(
            pl.col("sepsis_3_pathway").replace_strict(_PATHWAY_LABELS),
            pl.lit(" — "),
            pl.col("organ_dysfunction"),
        ).alias("pathway_organ")
    )
    _plot_horizontal_counts(
        organ_plot,
        label_col="pathway_organ",
        title="Organ Contributors Within Each Sepsis 3 Pathway",
        denominator_note=(
            "Percent within pathway; organs are nonexclusive. "
            "Vasopressor pathway requires no organ dysfunction"
        ),
        filename="sepsis3_pathway_organ_contributions.png",
        output_dir=output_dir,
        config=config,
    )

    focused_plot = focused_groups.with_columns(
        pl.concat_str(
            pl.col("sepsis_3_pathway").replace_strict(_PATHWAY_LABELS),
            pl.lit(" — "),
            pl.col("hepatic_coagulation_group"),
        ).alias("pathway_hepatic_coagulation_group")
    )
    _plot_horizontal_counts(
        focused_plot,
        label_col="pathway_hepatic_coagulation_group",
        title="Hepatic and Coagulation Attribution by Sepsis 3 Pathway",
        denominator_note="Mutually exclusive groups within each pathway",
        filename="sepsis3_pathway_hepatic_coagulation_groups.png",
        output_dir=output_dir,
        config=config,
    )


def plot_pulmonary_start_attribution(
    criteria: pl.DataFrame,
    combinations: pl.DataFrame,
    *,
    output_dir: Path,
    config: Phase4FigureConfig,
) -> None:
    """Plot criteria at each encounter's first pulmonary-positive transition."""
    _plot_horizontal_counts(
        criteria,
        label_col="pulmonary_start_criterion",
        title="Criteria Starting Pulmonary Dysfunction",
        denominator_note=(
            "Percent of encounters with pulmonary dysfunction; criteria are "
            "nonexclusive at the first positive transition"
        ),
        filename="pulmonary_start_criterion_contributions.png",
        output_dir=output_dir,
        config=config,
    )
    _plot_horizontal_counts(
        combinations,
        label_col="pulmonary_start_combination",
        title="Criterion Combinations Starting Pulmonary Dysfunction",
        denominator_note="Mutually exclusive first-transition combinations",
        filename="pulmonary_start_criterion_combinations.png",
        output_dir=output_dir,
        config=config,
    )
