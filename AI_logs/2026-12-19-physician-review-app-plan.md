# Physician review application planning — 2026-12-19

## Purpose

Plan an internal interactive application for comparing physician-provided
sepsis classifications with the algorithm's classifications. No application
implementation has been authorized yet.

## Confirmed inputs and decisions

- The physician file contains four columns: `EncounterEpicCsn`, `Reviewer`,
  `POA Y/N`, and `Severity`.
- Each encounter is assigned to one reviewer; there are no multiple-reviewer
  consensus rules to implement.
- Observed physician severity values include `0`, `1`, `2`, `3`, `N/A`,
  `POA1`, `NPOA2`, and `NPOA3`.
- Severity comparisons use the ordinal mapping
  `No Sepsis < Sepsis 1 < Sepsis 2 < Sepsis 3`.
- The owner approved the provisional interpretation `N/A` = `No Sepsis` = 0.
  Preserve the original value and expose this mapping in review metadata so it
  is not silently treated as a confirmed physician definition.
- Physician POA labels will be compared as provided. The physicians' POA
  reference criterion is unknown. Therefore, POA disagreement is descriptive
  and must not be labeled an algorithm or physician error.
- The application will run only in the approved internal environment.
- The application does not need to record adjudication notes or meeting
  outcomes.
- The desired interface is interactive; Streamlit with interactive timeline
  visualizations is the current proposed approach.

## Planned evidence approach

- Keep the clinical classification pipeline unchanged and use an explicitly
  selected completed versioned clinical-run bundle.
- Prepare a review-specific bundle after filtering all inputs to the physician
  cohort.
- Retain determining evidence, other qualifying Sepsis 1/2/3 associations, and
  additional nonredundant clinical evidence.
- Represent distinct evidence once in a canonical long-form evidence table and
  retain its criterion/association relationships separately. Do not restore
  large evidence JSON cells in the encounter summary.
- Do not recreate every infection-anchor by vasopressor Cartesian pairing.
  Preserve each distinct vasopressor event and its selected determining link.

## Current status

- The owner reported that `main_strategy_phase4.py` completed successfully and
  saved the updated-data run.
- `main_analysis_phase4.py` is optional for this physician-review application.
- The completed run is:
  `/endosome/work/InternalMedicine/s223850/Sepsis-data/data/output/output_data_phase5/clinical_runs/phase4_2026-12-16_new_med/first_per_organ_type_si_all_anchors_3_septic_shock_pathways/20261220T053612Z__2166722a3a6e__cfg-fd3fe91d7e8e`.
  The initially supplied path omitted the final `e` from the configuration-hash
  suffix. The corrected directory contains `_SUCCESS` and `manifest.json`; all
  18 recorded run validations passed.
- The cleaned physician file is
  `/endosome/work/InternalMedicine/s223850/Sepsis-data/data/raw_data_phase4/curated_encounters_by_phys.csv`.
- Metadata-only validation found 154 rows, 154 unique non-null encounters, and
  16 reviewers. All 154 encounters match the completed clinical run.
- The actual physician columns are `EncounterEpicCsn`, `Reviewer`, `POA`, and
  `Severity`. The CSV reader must declare `POA` and `Severity` as strings;
  inference otherwise fails when it reaches `N/A` after initially numeric
  severity values.
- Normalization of `Y`/`y` and `N`/`n` produces 137 usable physician POA labels.
  The remaining 17 values are `0` or `N/A`; they remain unavailable for POA
  comparison. Severity normalization, including the approved provisional
  `N/A` to 0 mapping, produces no null severities.
- Under the proposed POA denominator (both physician and algorithm severity
  above zero and usable physician POA), 125 encounters are POA-comparable.
- Owner approval on 2026-12-19: normalize physician `Y`/`y` to `POA` and
  `N`/`n` to `NPOA`; treat physician POA `0` and `N/A` as unavailable; calculate
  POA concordance only when physician and algorithm severities are both above
  zero and physician POA is available. This produces the approved 125-encounter
  POA-comparison denominator for the current cohort.
- The cohort contains large repeated evidence/association grains (for example,
  88,754 suspected-infection evidence rows, 59,974 Sepsis 1 associations, and
  87,992 Sepsis 3 associations). Filter-first canonicalization is therefore a
  required preparation step before interactive display.
