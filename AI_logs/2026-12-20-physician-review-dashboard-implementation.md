# Physician review dashboard implementation — 2026-12-20

## Completed scope

Implemented the approved internal workflow that compares one physician review
per encounter with a completed versioned clinical run. The workflow does not
recalculate or alter clinical classifications.

### Preparation workflow

- Added `main_physician_review.py` and
  `src_strategy/physician_review/preparation.py`.
- Requires a completed clinical run with `_SUCCESS`, a valid manifest, all
  required declared tables, matching file sizes, and matching schemas.
- Reads the physician CSV with an explicit schema so a late `N/A` value cannot
  break numeric inference.
- Implements the owner-approved mappings:
  - severity `N/A` to 0 while preserving the raw value;
  - POA `Y`/`y` to `POA`, `N`/`n` to `NPOA`, and `0`/`N/A` to unavailable;
  - POA comparison only when both severities are above zero and physician POA
    is available.
- Produces one encounter comparison row, canonical nonredundant timeline
  evidence, and all unique qualifying Sepsis 1/2/3 association links.
- Determines exact first-onset and maximum-severity associations from the
  compact outcome evidence JSON and flags them in the association table.
- Deduplicates carried-forward vital/lab states back to their distinct source
  measurement timestamps. Preserves source IDs where available.
- Writes through a new `.incomplete` directory and publishes only after all
  tables and the review manifest are written. Existing output is never
  overwritten.

### Streamlit dashboard

- Added `physician_review_dashboard.py` and
  `src_strategy/physician_review/dashboard.py`.
- Cohort overview includes severity heatmap, agreement direction, metric cards,
  and selectable arrival+48-hour/admission POA matrices.
- Disagreement explorer provides reviewer, severity, direction, timing, and
  criteria fields with shared sidebar filters.
- Encounter review provides three timeline detail levels:
  determining only, determining plus qualifying, and all canonical evidence.
- Determining associations are emphasized separately from other qualifying
  associations. Timeline tracks include infection, SIRS, organ systems,
  hypotension, pulmonary state/PF evidence, lactate, and vasopressors.
- The dashboard is read-only and does not record adjudication decisions.

### Documentation and tests

- Added `docs/GUIDES/PHYSICIAN_REVIEW_DASHBOARD.md`.
- Added `tests/test_physician_review.py` covering label validation,
  normalization, severity direction, approved POA denominator, measurement
  deduplication, determining-evidence identity, matrices, and timeline layers.

## Published review bundle

The sensitive internal bundle was published to:

`/endosome/work/InternalMedicine/s223850/Sepsis-data/data/output/output_data_phase5/physician_review/20261220T053612Z__curated_physician_cohort`

It references clinical run `20261220T053612Z` and contains:

- 154 encounter comparison rows;
- 406,350 unique canonical timeline-evidence rows;
- 157,955 unique qualifying association rows;
- 278 distinct associations selected as first-onset and/or maximum-severity
  determining evidence.

All 154 physician encounters matched the run. Verified invariants include one
comparison row per encounter, unique encounter/evidence keys, unique
encounter/association keys, and successful rendering of all cohort and timeline
figures. A timed internal Streamlit server-start check succeeded.

## Validation

- Focused new tests: 8 passed.
- New plus related run-manifest, Phase 4 analysis, and outcome-export tests:
  26 passed.
- Complete `tests/` suite: 367 passed and the same six previously documented
  unrelated failures remained:
  loader filename contract, three encounter-exclusion expectations,
  run-identity expectation, and SIRS-filter default.
- Python compilation and `git diff --check` passed.
- No patient identifiers or row-level evidence were printed during validation.

## Operation

Start the dashboard with the project Conda environment:

```bash
streamlit run physician_review_dashboard.py -- \
  --review-dir /endosome/work/InternalMedicine/s223850/Sepsis-data/data/output/output_data_phase5/physician_review/20261220T053612Z__curated_physician_cohort
```

Keep the dashboard within the approved internal environment. POA disagreement
remains descriptive because the physicians' POA reference definition is
unknown.
