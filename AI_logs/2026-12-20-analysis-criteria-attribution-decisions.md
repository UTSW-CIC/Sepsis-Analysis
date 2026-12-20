# Analysis criteria-attribution decisions — 2026-12-20

## Scope

Design three new aggregate analyses for the completed clinical run
`20261220T053612Z__2166722a3a6e__cfg-fd3fe91d7e8e`. No analysis code was
implemented during this discussion.

## Clinical-definition correction

The project owner confirmed that this clinical run and these analyses use
`docs/clinical_definitions 5.docx`. That document defines the respiratory-rate
SIRS criterion as most-recent respiratory rate `>= 22` breaths/minute. The
earlier concern based on `clinical_definitions 3_1.docx` (`> 20`) does not apply
to this run.

## Questions and owner decisions

### 1. SIRS contributions to Sepsis 1

Question: Should the analysis use encounters whose final calculated severity
is exactly Sepsis 1 and count the four component flags at the start of the
deterministic maximum-severity SIRS episode, with nonexclusive criterion counts
and a separate criterion-combination distribution?

Owner answer: Approved.

### 2. Organ contributions to Sepsis 3

Question: How should hepatic and coagulation dysfunction be attributed when
Sepsis 3 has three possible pathways and an organ episode can contain multiple
organ dysfunction types?

Owner answer: First identify which of the three Sepsis 3 pathways resulted in
Sepsis 3, then identify which organ dysfunction type or types contributed to
that pathway. Hepatic-only and coagulation-only cases must be distinguishable,
and hepatic or coagulation occurring with another organ dysfunction must also
be counted. The analysis should be analogous to the SIRS analysis by retaining
both individual nonexclusive contributors and contributor combinations.

Owner clarification: retain every qualifying Sepsis 3 pathway once per
encounter rather than only the deterministic maximum-severity association.
Pathway counts are intentionally nonexclusive. The purpose is to measure
pathway redundancy: if one pathway were missed, another independently met
pathway could still preserve the encounter's Sepsis 3 classification.

Within each organ-dependent pathway, report both nonexclusive individual organ
contributors and mutually exclusive organ combinations. Thus hepatic-only,
coagulation-only, hepatic plus another organ, coagulation plus another organ,
and hepatic plus coagulation remain distinguishable. The infection-plus-
vasopressor pathway is reported as requiring no organ dysfunction.

### 3. Pulmonary dysfunction start criteria

Question: Should the analysis use the first true transition per encounter from
unknown/nonpositive pulmonary state to positive pulmonary dysfunction, across
all non-excluded encounters, and report both individual start criteria and
simultaneous-start combinations?

Owner answer: Approved.

## Implementation completed

Implemented the approved analyses in the Phase 4 aggregate-analysis and figure
pipelines.

### Aggregate tables

- `sirs_criterion_counts.parquet`: nonexclusive SIRS criteria in the
  deterministic maximum-severity evidence for final Sepsis 1 encounters.
- `sirs_combination_counts.parquet`: mutually exclusive SIRS combinations.
- `sepsis3_pathway_counts.parquet`: every independently qualifying pathway,
  once per final Sepsis 3 encounter and pathway.
- `sepsis3_pathway_organ_counts.parquet`: nonexclusive organ contributors
  within each pathway, using the union across the encounter's qualifying
  associations for that pathway.
- `sepsis3_pathway_organ_combinations.parquet`: full mutually exclusive organ
  combinations for audit.
- `sepsis3_pathway_hepatic_coagulation_groups.parquet`: focused mutually
  exclusive hepatic/coagulation groups for presentation.
- `pulmonary_start_criterion_counts.parquet`: nonexclusive criteria at the
  first true pulmonary-positive transition per encounter.
- `pulmonary_start_combination_counts.parquet`: mutually exclusive pulmonary
  first-transition combinations.

All saved analysis tables are patient-neutral and contain explicit
denominators and proportions.

### Figures

Added seven figures covering SIRS criteria/combinations, independently met
Sepsis 3 pathways, organ contributors, focused hepatic/coagulation groups, and
pulmonary start criteria/combinations. The full 125-row organ-combination table
is intentionally retained as an audit table rather than rendered as an
unreadable chart.

### Published local bundles

- Analysis: `output_phase5_debug_runs_attribution`
- Figures: `output_phase5_debug_runs_attribution_figures`

The existing completed debug bundles were not overwritten. The two Phase 4
composition scripts now point to the new attribution directories.

### Validation

- Focused analysis and figure tests: 11 passed.
- Complete `tests/` suite: 370 passed with the same six previously documented
  unrelated failures (loader filename contract, three encounter-exclusion
  expectations, run-identity expectation, and SIRS-filter default).
- Real completed clinical run produced a complete analysis-schema-version 6
  bundle and all 40 figure-schema-version 8 figures.
- Python compilation and `git diff --check` passed.

## End-of-session handoff

Status: implementation complete. No unresolved requirements remain for the
three approved attribution analyses.

Interpretation confirmed with the owner:

- Combination-chart percentages use mutually exclusive encounter groups and
  sum to 100% within their stated denominator.
- Contribution-chart percentages are nonexclusive because one encounter can
  contribute several criteria, pathways, or organs; they therefore need not
  sum to 100%.

Remaining repository issues are limited to the six pre-existing test failures
listed above. The generated attribution bundles are complete and marked with
`_SUCCESS`.
