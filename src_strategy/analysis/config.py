"""Configuration and shared column names for Phase 4 analysis."""

from dataclasses import dataclass, field


ENCOUNTER_COL = "EncounterEpicCsn"
BILLED_CATEGORY_COL = "Sepsis_Category"
CALCULATED_CATEGORY_COL = "calculated_sepsis_category"
CALCULATED_SEVERITY_COL = "calculated_sepsis_severity"
CALCULATED_POA_STATUS_COL = "calculated_poa_status"
FIRST_SEPSIS_DT_COL = "first_sepsis_dt"
ARRIVAL_COL = "Arrival_Instant"
INPATIENT_ADMISSION_COL = "InpatientAdmissionInstant"
LOS_COL = "LengthOfStayInDays"
DEATH_COL = "Death_Flag"
ICU_COL = "ICU_YN"

INPATIENT_CATEGORY_COL = "calculated_inpatient_category"
INPATIENT_POA_STATUS_COL = "calculated_inpatient_poa_status"
BILLED_SEVERITY_COL = "billed_sepsis_severity"
BILLED_POA_STATUS_COL = "billed_poa_status"
ARRIVAL_TO_SEPSIS_HOURS_COL = "arrival_to_sepsis_hours"

SEPSIS_ENCOUNTER_FILENAME = "df_sepsis_encounters.parquet"
SEPSIS_OUTCOME_FILENAME = "df_sepsis_outcome.parquet"
SEPSIS3_ASSOCIATION_FILENAME = "df_sepsis3_associations.parquet"
VASOPRESSOR_EVIDENCE_FILENAME = "df_vasopressor_evidence.parquet"
PULMONARY_TIMELINE_FILENAME = "df_pulmonary_state_timeline.parquet"
SEPSIS3_PATHWAY_COL = "sepsis_3_pathway"
SEPSIS3_ORGAN_TYPES_COL = "first_organ_dysfunction_types"
HYPOTENSION_PATHWAY_VALUE = "hypotension_sepsis2"
LACTATE_PATHWAY_VALUE = "lactate_noncardiovascular_sepsis2"
VASOPRESSORS_PATHWAY_VALUE = "infection_vasopressor"
SEPSIS3_PATHWAY_GROUPS = [
    "hypotension", "lactate", "vasopressors",
    "hypotension+lactate", "hypotension+vasopressors",
    "lactate+vasopressors", "hypotension+lactate+vasopressors", "neither",
]


@dataclass(frozen=True)
class Phase4AnalysisConfig:
    """Approved cohort, timing, and output settings for the first analysis slice."""

    sepsis_categories: tuple[str, ...] = (
        "NPOA-1",
        "NPOA-2",
        "NPOA-3",
        "POA-1",
        "POA-2",
        "POA-3",
    )
    poa_statuses: tuple[str, ...] = ("NPOA", "POA")
    arrival_poa_boundary_hours: int = 48
    inpatient_poa_boundary_hours: int = 0
    distribution_upper_quantile: float = 0.99
    arrival_to_sepsis_positive_hours_only: bool = True
    arrival_vasopressor_window_hours: int = 48
    inpatient_vasopressor_window_hours: int = 24
    output_filenames: dict[str, str] = field(
        default_factory=lambda: {
            "category_counts": "category_counts.parquet",
            "poa_status_counts": "poa_status_counts.parquet",
            "category_crosstabs": "category_crosstabs.parquet",
            "mortality_by_category": "mortality_by_category.parquet",
            "mortality_by_severity_crosstab": (
                "mortality_by_severity_crosstab.parquet"
            ),
            "icu_by_category_crosstab": "icu_by_category_crosstab.parquet",
            "icu_by_severity_crosstab": "icu_by_severity_crosstab.parquet",
            "icu_status_counts": "icu_status_counts.parquet",
            "icu_sepsis3_pathway_counts": (
                "icu_sepsis3_pathway_counts.parquet"
            ),
            "sirs_criterion_counts": "sirs_criterion_counts.parquet",
            "sirs_combination_counts": "sirs_combination_counts.parquet",
            "sepsis3_pathway_counts": "sepsis3_pathway_counts.parquet",
            "sepsis3_pathway_organ_counts": (
                "sepsis3_pathway_organ_counts.parquet"
            ),
            "sepsis3_pathway_organ_combinations": (
                "sepsis3_pathway_organ_combinations.parquet"
            ),
            "sepsis3_pathway_hepatic_coagulation_groups": (
                "sepsis3_pathway_hepatic_coagulation_groups.parquet"
            ),
            "pulmonary_start_criterion_counts": (
                "pulmonary_start_criterion_counts.parquet"
            ),
            "pulmonary_start_combination_counts": (
                "pulmonary_start_combination_counts.parquet"
            ),
            "arrival_to_sepsis_summary": "arrival_to_sepsis_summary.parquet",
            "length_of_stay_by_category": (
                "length_of_stay_by_category.parquet"
            ),
            "length_of_stay_agreement": "length_of_stay_agreement.parquet",
            "length_of_stay_distribution": (
                "length_of_stay_distribution.parquet"
            ),
            "mortality_agreement": "mortality_agreement.parquet",
            "vasopressor_window_category_counts": (
                "vasopressor_window_category_counts.parquet"
            ),
            "vasopressor_window_crosstabs": (
                "vasopressor_window_crosstabs.parquet"
            ),
        }
    )

    def manifest_parameters(self) -> dict[str, object]:
        """Return patient-neutral settings recorded with every analysis bundle."""
        return {
            "calculated_no_sepsis_included": False,
            "billed_upoa_included": False,
            "arrival_poa_boundary_hours": self.arrival_poa_boundary_hours,
            "inpatient_poa_boundary_hours": self.inpatient_poa_boundary_hours,
            "distribution_upper_quantile": self.distribution_upper_quantile,
            "distribution_upper_boundary_inclusive": False,
            "arrival_to_sepsis_positive_hours_only": (
                self.arrival_to_sepsis_positive_hours_only
            ),
            "vasopressor_evidence": "qualifying Phase 4 administrations",
            "arrival_vasopressor_window_hours": (
                self.arrival_vasopressor_window_hours
            ),
            "inpatient_vasopressor_window_hours": (
                self.inpatient_vasopressor_window_hours
            ),
            "vasopressor_window_upper_boundary_inclusive": False,
            "icu_flag_column": ICU_COL,
            "icu_positive_value": 1,
            "icu_missing_value_treatment": "not counted as ICU",
            "icu_computed_category_reference": "arrival_plus_48h",
            "icu_status_nulls_in_barplots": "omitted",
            "icu_sepsis3_pathway_groups": {
                "hypotension": HYPOTENSION_PATHWAY_VALUE,
                "lactate": LACTATE_PATHWAY_VALUE,
                "vasopressors": VASOPRESSORS_PATHWAY_VALUE,
                "combinations": "all met pathways, joined by + in the listed order",
                "neither": "no computed pathway met",
            },
            "icu_sepsis3_pathway_percentage_denominator": (
                "non-null ICU status within computed or billed Sepsis 3"
            ),
            "sirs_contribution_cohort": (
                "final calculated severity exactly Sepsis 1"
            ),
            "sirs_contribution_evidence": (
                "component flags at the deterministic maximum-severity "
                "SIRS episode start"
            ),
            "sepsis3_pathway_attribution": (
                "every qualifying pathway once per final Sepsis 3 encounter"
            ),
            "sepsis3_organ_attribution": (
                "union of organ types across qualifying associations within "
                "each encounter and pathway"
            ),
            "pulmonary_start_cohort": (
                "all non-excluded encounters with positive pulmonary state"
            ),
            "pulmonary_start_evidence": (
                "criteria at the first transition from unknown/nonpositive "
                "to positive pulmonary dysfunction"
            ),
        }


phase4_analysis_config = Phase4AnalysisConfig()
