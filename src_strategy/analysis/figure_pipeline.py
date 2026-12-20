"""Compose all Phase 4 figures from a completed aggregate analysis bundle."""

from pathlib import Path

import polars as pl

from .category_figures import (
    plot_category_distribution,
    plot_crosstab_heatmap,
    # plot_icu_by_category_heatmap,
    # plot_icu_by_severity_heatmap,
    plot_icu_by_category_heatmap_claude_rate,
    plot_icu_by_severity_heatmap_claude_rate,
    plot_icu_sepsis3_pathway_diverging_bars,
    plot_icu_status_diverging_bars,
    plot_mortality_by_category,
    plot_mortality_by_severity_heatmap,
    plot_poa_status_comparison,
    plot_single_category_counts,
)
from .config import Phase4AnalysisConfig, phase4_analysis_config
from .criteria_figures import (
    plot_pulmonary_start_attribution,
    plot_sepsis3_pathway_attribution,
    plot_sirs_criterion_contributions,
)
from .figure_config import Phase4FigureConfig, phase4_figure_config
from .figure_io import (
    load_completed_analysis_bundle,
    prepare_figure_output_dir,
    write_figure_manifest,
)
from .outcome_figures import (
    plot_los_agreement_distribution,
    plot_los_median_by_category,
    plot_mortality_agreement,
    plot_time_summary_intervals,
)


def _shared_icu_y_limits(
    counts: pl.DataFrame,
    classification_sources: tuple[str, str],
) -> tuple[float, float]:
    """Return padded limits shared by a computed/billed ICU plot pair."""
    pair_counts = counts.filter(
        pl.col("classification_source").is_in(classification_sources)
    )
    positive_max = pair_counts.filter(pl.col("icu_status") == 1)[
        "encounter_count"
    ].max()
    negative_max = pair_counts.filter(pl.col("icu_status") == 0)[
        "encounter_count"
    ].max()
    padding = 1.10
    return (
        -max(1.0, float(negative_max or 0) * padding),
        max(1.0, float(positive_max or 0) * padding),
    )


class Phase4FigurePipeline:
    """Render the approved Phase 4 aggregate analysis figures."""

    def __init__(
        self,
        analysis_dir: Path,
        output_dir: Path,
        analysis_config: Phase4AnalysisConfig = phase4_analysis_config,
        figure_config: Phase4FigureConfig = phase4_figure_config,
    ) -> None:
        self.analysis_dir = analysis_dir
        self.output_dir = output_dir
        self.analysis_config = analysis_config
        self.figure_config = figure_config

    def run(self) -> None:
        prepare_figure_output_dir(self.output_dir)
        analysis_manifest, tables = load_completed_analysis_bundle(
            self.analysis_dir,
            self.analysis_config,
        )
        self._render_figures(tables)
        write_figure_manifest(
            analysis_dir=self.analysis_dir,
            analysis_manifest=analysis_manifest,
            output_dir=self.output_dir,
            config=self.figure_config,
        )

    def _render_figures(self, tables: dict[str, pl.DataFrame]) -> None:
        self._render_category_figures(tables)
        self._render_criteria_figures(tables)
        self._render_vasopressor_figures(tables)
        self._render_outcome_figures(tables)

    def _render_category_figures(
        self,
        tables: dict[str, pl.DataFrame],
    ) -> None:
        counts = tables["category_counts"]
        plot_single_category_counts(
            counts,
            source="calculated_arrival_plus_48h",
            title="Cohort by Algorithm Categorization",
            filename="cohortbyComputedFromAnalysisScript.png",
            output_dir=self.output_dir,
            config=self.figure_config,
        )
        plot_single_category_counts(
            counts,
            source="billed",
            title="Cohort by Billing Categorization",
            filename="cohortbyBillingFromAnalysisScript.png",
            output_dir=self.output_dir,
            config=self.figure_config,
        )
        plot_mortality_by_category(
            tables["mortality_by_category"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )
        plot_mortality_by_severity_heatmap(
            tables["mortality_by_severity_crosstab"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )
        # plot_icu_by_category_heatmap(
        #     tables["icu_by_category_crosstab"],
        #     output_dir=self.output_dir,
        #     config=self.figure_config,
        # )
        # plot_icu_by_severity_heatmap(
        #     tables["icu_by_severity_crosstab"],
        #     output_dir=self.output_dir,
        #     config=self.figure_config,
        # )

        plot_icu_by_category_heatmap_claude_rate(
            tables["icu_by_category_crosstab"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )
        plot_icu_by_severity_heatmap_claude_rate(
            tables["icu_by_severity_crosstab"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )

        icu_status_counts = tables["icu_status_counts"]
        severity_order = ["1", "2", "3"]
        severity_labels = ["Sepsis 1", "Sepsis 2", "Sepsis 3"]
        category_order = list(self.figure_config.category_order)
        severity_y_limits = _shared_icu_y_limits(
            icu_status_counts,
            ("computed_severity", "billed_severity"),
        )
        category_y_limits = _shared_icu_y_limits(
            icu_status_counts,
            ("computed_category", "billed_category"),
        )
        for source, order, labels, title, filename, y_limits in [
            (
                "computed_severity",
                severity_order,
                severity_labels,
                "ICU Status by Computed Sepsis Severity",
                "icu_status_computed_severity_diverging_barplot.png",
                severity_y_limits,
            ),
            (
                "billed_severity",
                severity_order,
                severity_labels,
                "ICU Status by Billed Sepsis Severity",
                "icu_status_billed_severity_diverging_barplot.png",
                severity_y_limits,
            ),
            (
                "computed_category",
                category_order,
                category_order,
                "ICU Status by Computed Sepsis Category",
                "icu_status_computed_category_diverging_barplot.png",
                category_y_limits,
            ),
            (
                "billed_category",
                category_order,
                category_order,
                "ICU Status by Billed Sepsis Category",
                "icu_status_billed_category_diverging_barplot.png",
                category_y_limits,
            ),
        ]:
            plot_icu_status_diverging_bars(
                icu_status_counts,
                classification_source=source,
                classification_order=order,
                display_labels=labels,
                title=title,
                filename=filename,
                output_dir=self.output_dir,
                config=self.figure_config,
                y_limits=y_limits,
            )

        plot_icu_sepsis3_pathway_diverging_bars(
            tables["icu_sepsis3_pathway_counts"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )

        crosstabs = tables["category_crosstabs"]
        for reference, title, plain_filename, totals_filename in [
            (
                "arrival_plus_48h",
                "Computed Category vs Billing Category — Arrival + 48 Hours",
                "sepsis_heatmap_arrival.png",
                "sepsis_heatmap_arrival_with_totals.png",
            ),
            (
                "inpatient_admission",
                "Computed Category vs Billing Category — Inpatient Admission",
                "sepsis_heatmap_inpatient.png",
                "sepsis_heatmap_inpatient_with_totals.png",
            ),
        ]:
            subset = crosstabs.filter(
                pl.col("calculated_reference") == reference
            )
            plot_crosstab_heatmap(
                subset,
                title=title,
                filename=plain_filename,
                output_dir=self.output_dir,
                config=self.figure_config,
                show_totals=False,
            )
            plot_crosstab_heatmap(
                subset,
                title=title,
                filename=totals_filename,
                output_dir=self.output_dir,
                config=self.figure_config,
                show_totals=True,
            )

        plot_poa_status_comparison(
            tables["poa_status_counts"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )

    def _render_criteria_figures(
        self,
        tables: dict[str, pl.DataFrame],
    ) -> None:
        plot_sirs_criterion_contributions(
            tables["sirs_criterion_counts"],
            tables["sirs_combination_counts"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )
        plot_sepsis3_pathway_attribution(
            tables["sepsis3_pathway_counts"],
            tables["sepsis3_pathway_organ_counts"],
            tables["sepsis3_pathway_hepatic_coagulation_groups"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )
        plot_pulmonary_start_attribution(
            tables["pulmonary_start_criterion_counts"],
            tables["pulmonary_start_combination_counts"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )

    def _render_vasopressor_figures(
        self,
        tables: dict[str, pl.DataFrame],
    ) -> None:
        counts = tables["vasopressor_window_category_counts"]
        crosstabs = tables["vasopressor_window_crosstabs"]
        for window, title, distribution_filename, heatmap_filename in [
            (
                "within_48h_of_arrival",
                "Pressors Within 48 Hours of Arrival",
                "dist_48hrs_arrival.png",
                "heatmap_48hrs_arrival.png",
            ),
            (
                "within_24h_of_inpatient_admission",
                "Pressors Within 24 Hours of Admission",
                "dist_24hrs_admission.png",
                "heatmap_24hrs_admission.png",
            ),
        ]:
            plot_category_distribution(
                counts.filter(pl.col("vasopressor_window") == window),
                title=f"Billing vs Computed Sepsis Category\n{title}",
                filename=distribution_filename,
                output_dir=self.output_dir,
                config=self.figure_config,
            )
            plot_crosstab_heatmap(
                crosstabs.filter(pl.col("vasopressor_window") == window),
                title=f"Computed Category vs Billing Category — {title}",
                filename=heatmap_filename,
                output_dir=self.output_dir,
                config=self.figure_config,
                show_totals=True,
            )

    def _render_outcome_figures(
        self,
        tables: dict[str, pl.DataFrame],
    ) -> None:
        plot_time_summary_intervals(
            tables["arrival_to_sepsis_summary"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )

        los_distribution = tables["length_of_stay_distribution"]
        for comparison, target, filename in [
            ("severity", "1", "los_distribution_arrival_sepsis1.png"),
            ("severity", "2", "los_distribution_arrival_sepsis2.png"),
            ("severity", "3", "los_distribution_arrival_sepsis3.png"),
            ("category", "POA-3", "los_distribution_arrival_poa3.png"),
            ("category", "NPOA-3", "los_distribution_arrival_npoa3.png"),
        ]:
            plot_los_agreement_distribution(
                los_distribution,
                comparison=comparison,
                target=target,
                filename=filename,
                output_dir=self.output_dir,
                config=self.figure_config,
            )
        plot_los_median_by_category(
            tables["length_of_stay_by_category"],
            output_dir=self.output_dir,
            config=self.figure_config,
        )

        mortality = tables["mortality_agreement"]
        for comparison, target, filename in [
            ("category", "POA-3", "death_flag_distribution_ratio_poa3.png"),
            ("category", "POA-2", "death_flag_distribution_ratio_poa2.png"),
            ("category", "NPOA-3", "death_flag_distribution_ratio_npoa3.png"),
            ("severity", "3", "death_flag_distribution_ratio_sepsis3.png"),
            ("severity", "2", "death_flag_distribution_ratio_sepsis2.png"),
            ("severity", "1", "death_flag_distribution_ratio_sepsis1.png"),
        ]:
            plot_mortality_agreement(
                mortality,
                comparison=comparison,
                target=target,
                filename=filename,
                output_dir=self.output_dir,
                config=self.figure_config,
            )
