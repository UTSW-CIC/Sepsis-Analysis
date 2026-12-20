"""Concrete Template Method implementation for the Phase 4 CoreAnalysis port."""

from dataclasses import dataclass
from pathlib import Path

import polars as pl

from .category_tables import (
    build_category_counts,
    build_category_crosstabs,
    build_icu_by_category_crosstab,
    build_icu_by_severity_crosstab,
    build_icu_sepsis3_pathway_counts,
    build_icu_status_counts,
    build_poa_status_counts,
)
from .cohort import build_analysis_cohort
from .criteria_tables import (
    build_pulmonary_start_tables,
    build_sepsis3_pathway_organ_tables,
    build_sirs_contribution_tables,
)
from .config import (
    ENCOUNTER_COL,
    PULMONARY_TIMELINE_FILENAME,
    SEPSIS_ENCOUNTER_FILENAME,
    SEPSIS_OUTCOME_FILENAME,
    SEPSIS3_ASSOCIATION_FILENAME,
    SEPSIS3_ORGAN_TYPES_COL,
    SEPSIS3_PATHWAY_COL,
    VASOPRESSOR_EVIDENCE_FILENAME,
    Phase4AnalysisConfig,
    phase4_analysis_config,
)
from .outcome_tables import (
    build_arrival_to_sepsis_summary,
    build_length_of_stay_agreement,
    build_length_of_stay_by_category,
    build_length_of_stay_distribution,
    build_mortality_agreement,
    build_mortality_by_category,
    build_mortality_by_severity_crosstab,
)
from .pipeline import AnalysisPipeline
from .vasopressor_tables import (
    build_first_vasopressor_table,
    build_vasopressor_window_category_counts,
    build_vasopressor_window_crosstabs,
)


@dataclass(frozen=True)
class Phase4AnalysisInputs:
    """Versioned clinical tables required by the aggregate analyses."""

    sepsis_encounters: pl.DataFrame
    sepsis_outcome: pl.DataFrame
    sepsis3_associations: pl.DataFrame
    vasopressor_evidence: pl.DataFrame
    pulmonary_timeline: pl.DataFrame


class Phase4CoreAnalysisPipeline(AnalysisPipeline):
    """Reproduce active CoreAnalysis questions as aggregate Parquet tables."""

    def __init__(
        self,
        clinical_run_dir: Path,
        output_dir: Path,
        config: Phase4AnalysisConfig = phase4_analysis_config,
    ) -> None:
        super().__init__(clinical_run_dir, output_dir, config)

    def load_inputs(self) -> Phase4AnalysisInputs:
        return Phase4AnalysisInputs(
            sepsis_encounters=pl.read_parquet(
                self.clinical_run_dir / SEPSIS_ENCOUNTER_FILENAME
            ),
            sepsis_outcome=pl.read_parquet(
                self.clinical_run_dir / SEPSIS_OUTCOME_FILENAME,
                columns=[
                    "sepsis_score",
                    "max_severity_evidence_json",
                ],
            ),
            # The association artifact is large. Column pruning and uniqueness
            # retain only encounter/pathway/organ attribution evidence.
            sepsis3_associations=(
                pl.scan_parquet(
                    self.clinical_run_dir / SEPSIS3_ASSOCIATION_FILENAME
                )
                .select(
                    ENCOUNTER_COL,
                    SEPSIS3_PATHWAY_COL,
                    SEPSIS3_ORGAN_TYPES_COL,
                )
                .unique()
                .collect()
            ),
            vasopressor_evidence=pl.read_parquet(
                self.clinical_run_dir / VASOPRESSOR_EVIDENCE_FILENAME
            ),
            pulmonary_timeline=pl.read_parquet(
                self.clinical_run_dir / PULMONARY_TIMELINE_FILENAME
            ),
        )

    def prepare_cohort(self, inputs: Phase4AnalysisInputs) -> pl.DataFrame:
        return build_analysis_cohort(inputs.sepsis_encounters, self.config)

    def build_tables(
        self,
        inputs: Phase4AnalysisInputs,
        cohort: pl.DataFrame,
    ) -> dict[str, pl.DataFrame]:
        first_vasopressor = build_first_vasopressor_table(
            cohort,
            inputs.vasopressor_evidence,
        )
        sirs_criteria, sirs_combinations = build_sirs_contribution_tables(
            inputs.sepsis_outcome
        )
        (
            sepsis3_pathways,
            sepsis3_organs,
            sepsis3_organ_combinations,
            sepsis3_hepatic_coagulation_groups,
        ) = build_sepsis3_pathway_organ_tables(
            inputs.sepsis_encounters,
            inputs.sepsis3_associations,
        )
        (
            pulmonary_start_criteria,
            pulmonary_start_combinations,
        ) = build_pulmonary_start_tables(inputs.pulmonary_timeline)
        return {
            "category_counts": build_category_counts(cohort, self.config),
            "poa_status_counts": build_poa_status_counts(cohort, self.config),
            "category_crosstabs": build_category_crosstabs(
                cohort,
                self.config,
            ),
            "icu_by_category_crosstab": build_icu_by_category_crosstab(
                cohort,
                self.config,
            ),
            "icu_by_severity_crosstab": build_icu_by_severity_crosstab(
                cohort
            ),
            "icu_status_counts": build_icu_status_counts(
                cohort,
                self.config,
            ),
            "icu_sepsis3_pathway_counts": (
                build_icu_sepsis3_pathway_counts(
                    cohort,
                    inputs.sepsis3_associations,
                )
            ),
            "sirs_criterion_counts": sirs_criteria,
            "sirs_combination_counts": sirs_combinations,
            "sepsis3_pathway_counts": sepsis3_pathways,
            "sepsis3_pathway_organ_counts": sepsis3_organs,
            "sepsis3_pathway_organ_combinations": (
                sepsis3_organ_combinations
            ),
            "sepsis3_pathway_hepatic_coagulation_groups": (
                sepsis3_hepatic_coagulation_groups
            ),
            "pulmonary_start_criterion_counts": pulmonary_start_criteria,
            "pulmonary_start_combination_counts": (
                pulmonary_start_combinations
            ),
            "mortality_by_category": build_mortality_by_category(
                cohort,
                self.config,
            ),
            "mortality_by_severity_crosstab": (
                build_mortality_by_severity_crosstab(cohort)
            ),
            "arrival_to_sepsis_summary": build_arrival_to_sepsis_summary(
                cohort,
                self.config,
            ),
            "length_of_stay_by_category": build_length_of_stay_by_category(
                cohort,
                self.config,
            ),
            "length_of_stay_agreement": build_length_of_stay_agreement(
                cohort,
                self.config,
            ),
            "length_of_stay_distribution": (
                build_length_of_stay_distribution(cohort, self.config)
            ),
            "mortality_agreement": build_mortality_agreement(cohort),
            "vasopressor_window_category_counts": (
                build_vasopressor_window_category_counts(
                    first_vasopressor,
                    self.config,
                )
            ),
            "vasopressor_window_crosstabs": (
                build_vasopressor_window_crosstabs(
                    first_vasopressor,
                    self.config,
                )
            ),
        }
