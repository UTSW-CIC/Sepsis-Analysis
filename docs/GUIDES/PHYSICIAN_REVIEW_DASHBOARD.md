# Physician review dashboard

This internal workflow compares one completed, versioned clinical run with a
physician-supplied encounter list. It does not recalculate or change any sepsis
classification.

The physician CSV must contain one row per encounter with these columns:

- `EncounterEpicCsn`
- `Reviewer`
- `POA`
- `Severity`

Approved normalization:

- Severity `0`, `1`, `2`, and `3` map directly.
- Severity `N/A` provisionally maps to No Sepsis (`0`), while the raw value is
  retained.
- POA `Y`/`y` maps to `POA`; `N`/`n` maps to `NPOA`.
- POA `0` and `N/A` are unavailable.
- POA is comparable only when physician and algorithm severities are both
  above zero and physician POA is available.

## Prepare the review bundle

Use the same Conda environment used for the Phase 4 pipeline:

```bash
python main_physician_review.py \
  --clinical-run-dir <completed-clinical-run-directory> \
  --physician-file <cleaned-physician-csv> \
  --output-dir <new-review-bundle-directory>
```

The output directory must not already exist. A successful bundle contains:

- `cohort_comparison.parquet`
- `evidence_events.parquet`
- `association_links.parquet`
- `review_manifest.json`
- `_SUCCESS`

The bundle contains encounter identifiers and must remain in the approved
internal environment.

## Start the dashboard

```bash
streamlit run physician_review_dashboard.py -- \
  --review-dir <completed-review-bundle-directory>
```

The dashboard provides cohort summaries, a disagreement explorer, and an
encounter timeline. The timeline can show determining evidence only,
determining plus all qualifying associations, or all canonicalized supporting
evidence.

Physician POA is displayed against both algorithm reference points. Because
the physicians' POA definition is unknown, disagreement is descriptive and is
not labeled as an error by either party.
