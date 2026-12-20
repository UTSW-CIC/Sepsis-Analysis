# Physician review workflow

## Purpose

`main_physician_review.py` prepares an internal review bundle that compares
physician classifications with classifications from one completed clinical
pipeline run. It also collects and canonicalizes the clinical evidence needed
by `physician_review_dashboard.py`.

This workflow does **not** recalculate or change the sepsis classification. It
reads the saved clinical outputs and limits them to the physician-reviewed
encounters.

## Requirements

### Python environment

Use the same Conda environment used to run `main_strategy_phase4.py`. The
workflow requires:

- Python
- Polars
- Pydantic
- Plotly
- Streamlit

The current project environment is:

```bash
conda activate ED
```

Run all commands from the repository root:

```bash
cd /endosome/work/InternalMedicine/s223850/Sepsis
```

### Completed clinical run

`--clinical-run-dir` must identify a completed versioned run produced by
`main_strategy_phase4.py`. The directory must:

- Contain `_SUCCESS` and `manifest.json`.
- Not end in `.incomplete`.
- Contain the required encounter, infection, SIRS, organ dysfunction,
  hypotension, pulmonary, lactate, vasopressor, and Sepsis 1/2/3 tables.
- Match the table sizes and schemas recorded in the clinical-run manifest.

The clinical run currently used for this review is:

```text
/endosome/work/InternalMedicine/s223850/Sepsis-data/data/output/output_data_phase5/clinical_runs/phase4_2026-12-16_new_med/first_per_organ_type_si_all_anchors_3_septic_shock_pathways/20261220T053612Z__2166722a3a6e__cfg-fd3fe91d7e8e
```

Be careful to retain the final `e` in the configuration-hash suffix.

### Physician review CSV

`--physician-file` must be a CSV with these four columns:

| Column | Meaning |
|---|---|
| `EncounterEpicCsn` | Encounter identifier |
| `Reviewer` | Assigned physician reviewer |
| `POA` | Physician POA label |
| `Severity` | Physician severity label |

Each encounter must appear exactly once and must have a reviewer. All reviewed
encounters must exist in the selected clinical run.

The cleaned file currently used is:

```text
/endosome/work/InternalMedicine/s223850/Sepsis-data/data/raw_data_phase4/curated_encounters_by_phys.csv
```

## Approved assumptions

### Severity normalization

Severity is treated as an ordinal scale:

```text
No Sepsis (0) < Sepsis 1 < Sepsis 2 < Sepsis 3
```

The approved mappings are:

| Physician value | Normalized severity |
|---|---:|
| `0` | 0 |
| `1` | 1 |
| `2` | 2 |
| `3` | 3 |
| `N/A` | 0, provisionally interpreted as No Sepsis |

The original physician value remains in the prepared output.

The severity comparison is:

- `Concordant` when physician and algorithm severities are equal.
- `Algorithm higher` when algorithm severity is greater.
- `Algorithm lower` when algorithm severity is less.

### POA normalization

The approved mappings are:

| Physician value | Normalized POA |
|---|---|
| `Y` or `y` | `POA` |
| `N` or `n` | `NPOA` |
| `0` or `N/A` | Unavailable |

An encounter is included in the POA comparison only when:

1. Physician severity is above zero.
2. Algorithm severity is above zero.
3. Physician POA is available.

The physicians' POA reference definition is unknown. The dashboard therefore
compares their label separately against:

- Algorithm POA using `Arrival_Instant + 48 hours`.
- Algorithm POA using inpatient admission.

POA disagreement is descriptive and must not be interpreted automatically as
an error by either the physician or the algorithm.

## Prepare a review bundle

The command has three required arguments:

```text
--clinical-run-dir  Completed versioned clinical-run directory
--physician-file    Cleaned physician CSV
--output-dir        New directory for the prepared review bundle
```

Example using the current inputs:

```bash
python main_physician_review.py \
  --clinical-run-dir /endosome/work/InternalMedicine/s223850/Sepsis-data/data/output/output_data_phase5/clinical_runs/phase4_2026-12-16_new_med/first_per_organ_type_si_all_anchors_3_septic_shock_pathways/20261220T053612Z__2166722a3a6e__cfg-fd3fe91d7e8e \
  --physician-file /endosome/work/InternalMedicine/s223850/Sepsis-data/data/raw_data_phase4/curated_encounters_by_phys.csv \
  --output-dir /endosome/work/InternalMedicine/s223850/Sepsis-data/data/output/output_data_phase5/physician_review/20261220T053612Z__curated_physician_cohort
```

The output directory must not already exist. This prevents an earlier review
bundle from being overwritten. Use a new output directory when regenerating a
bundle from different clinical data, physician labels, or code.

The workflow writes to `<output-dir>.incomplete` first. It renames that
directory to the requested output path only after successful completion. If a
run fails, inspect the `.incomplete` directory before deciding whether to move
or remove it.

## Prepared outputs

A successful directory contains:

| File | Contents |
|---|---|
| `cohort_comparison.parquet` | One row per reviewed encounter with normalized physician labels, algorithm results, severity direction, and both POA comparisons |
| `evidence_events.parquet` | Canonical timeline evidence with repeated carried-forward states removed |
| `association_links.parquet` | Unique qualifying Sepsis 1/2/3 associations and determining-evidence flags |
| `review_manifest.json` | Source-run identity, physician-file hash, normalization assumptions, and output metadata |
| `_SUCCESS` | Indicates that preparation completed successfully |

The currently prepared bundle is:

```text
/endosome/work/InternalMedicine/s223850/Sepsis-data/data/output/output_data_phase5/physician_review/20261220T053612Z__curated_physician_cohort
```

## Start the Streamlit dashboard

After preparation completes, run:

```bash
streamlit run physician_review_dashboard.py -- \
  --review-dir /endosome/work/InternalMedicine/s223850/Sepsis-data/data/output/output_data_phase5/physician_review/20261220T053612Z__curated_physician_cohort
```

The `--` separates Streamlit's arguments from the dashboard's
`--review-dir` argument.

The dashboard contains:

1. **Cohort overview** — severity matrix, agreement direction, and POA
   comparison using either reference point.
2. **Disagreement explorer** — filterable encounter-level comparison table.
3. **Encounter review** — interactive timeline with determining evidence,
   other qualifying associations, and additional canonical evidence.

## Evidence handling

The preparation workflow avoids restoring the very large evidence JSON cells
previously written to `sepsis_outcome.csv`. Instead, it uses two normalized
grains:

- A canonical evidence table containing each distinct source event or clinical
  episode once.
- An association table retaining how infection anchors and clinical criteria
  form qualifying Sepsis 1/2/3 associations.

The workflow retains every distinct qualifying vasopressor event but does not
recreate every redundant infection-anchor-by-vasopressor Cartesian pairing.

The dashboard offers three timeline detail levels:

- `Determining only`
- `Determining + qualifying`
- `All evidence`

## Data security

The review CSV and generated Parquet files contain encounter identifiers and
clinical evidence. They are sensitive EHR-derived artifacts.

- Run the workflow and dashboard only in the approved internal environment.
- Do not commit generated review bundles to Git.
- Do not publish the Streamlit application on a public server.
- Do not copy encounter-level output into patient-neutral analysis folders.

## Common errors

### `Clinical-run directory does not exist`

Confirm the complete path, including the full configuration-hash suffix.

### `Clinical run is missing _SUCCESS`

The selected clinical run did not publish successfully. Do not use an
`.incomplete` run.

### `Physician Severity must be one of...`

The CSV contains a value outside `0`, `1`, `2`, `3`, and `N/A`. Resolve the
label explicitly instead of silently coercing it.

### `Physician POA must be...`

The CSV contains a value outside `Y`, `N`, `0`, and `N/A`, ignoring case.

### `Review output directory already exists`

Choose a new directory name. Existing bundles are intentionally protected from
overwriting.

### Dashboard reports a missing `_SUCCESS`

Pass a completed review bundle, not its `.incomplete` working directory.
