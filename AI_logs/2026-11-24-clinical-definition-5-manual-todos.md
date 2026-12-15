# Clinical definition 5 — manual implementation TODOs

## Session scope

The project owner will implement the changes in this log manually and will
later ask the assistant to review the implementation.

This session is documentation-only. No patient data, generated data artifact,
or notebook was inspected. No clinical pipeline, analysis code, configuration,
or test was changed. The requirements below were recorded from the owner's
request and `docs/clinical_definitions 5.docx`.

## Source-of-truth note

For this planned work, `docs/clinical_definitions 5.docx` supersedes earlier
clinical-definition versions only where the owner confirms that its wording is
intentional. Existing approved behavior must not be silently removed when the
new document is ambiguous. In particular, the current implementation and prior
decisions include independent suspected-infection anchors, earliest-evidence
onset timestamps, a two-pathway Sepsis 3 composition, and a binary pulmonary
dysfunction state rather than a reported tier.

## Git milestone restore point

Use the following commit message to mark the completion of Phase 4 / Clinical
Definition 4 and the beginning of the Clinical Definition 5 milestone:

```text
milestone: complete Phase 4 and begin Clinical Definition 5

Mark the Clinical Definition 4 milestone as complete and establish the
starting point for the Clinical Definition 5 changes.
```

After creating that commit, attach an annotated tag to it:

```bash
git tag -a phase4-clinical-definition-4-complete -m "Phase 4 / Clinical Definition 4 completed"
```

Confirm that the tag points to the intended commit:

```bash
git show phase4-clinical-definition-4-complete
```

To inspect or run the repository exactly as it existed at that milestone:

```bash
git switch --detach phase4-clinical-definition-4-complete
```

This produces a detached `HEAD`. Do not make work that needs to be retained
there without first creating a branch. To create a new branch from the saved
milestone instead, use:

```bash
git switch -c revisit-phase4 phase4-clinical-definition-4-complete
```

After inspecting the tagged version, return to the main development branch
with its actual branch name, for example:

```bash
git switch main
```

The annotated tag is the durable restore-point label. The commit and tag must
still be created manually after verifying that the intended Phase 4 files—and
no unrelated changes—are staged.

## Manual implementation TODOs

### 1. Add the new suspected-infection criterion

- Add the `Indication of Use` criterion described in clinical definition 5.
- The qualifying values listed in the document are `Empiric Therapy` and
  `Culture-Driven Therapy`.
- Treat this as an additional OR pathway only after confirming its exact source
  event fields, timestamp, and anchor behavior.
- Preserve the criterion name, source event identifier, source timestamp,
  criterion-completion timestamp, and retrospective anchor timestamp for audit.
- Do not remove the existing antibiotic/culture, culture/lactate, flowsheet,
  Code Sepsis, or Sepsis Documentation pathways unless separately approved.

### 2. Add the new Sepsis 3 pathway

- Update Sepsis 3 to match the owner-approved interpretation of the three lines
  in clinical definition 5:
  1. Sepsis 2 (severe sepsis) and lactate `>2`.
  2. Hypotension and Sepsis 2.
  3. A qualifying administered vasopressor.
- Confirm whether these are three independent OR pathways and how each remains
  associated with a specific suspected-infection anchor and its inclusive
  `-48 hour/+48 hour` window.
- Preserve a pathway label, all contributing evidence timestamps, the
  criterion-completion timestamp, and the earliest-evidence onset timestamp.
- Review the vasopressor list because version 5 adds dopamine to vasopressin,
  phenylephrine, norepinephrine, and epinephrine.
- Revisit tests and analyses that currently assume only the Organ Dysfunction
  and Vasopressors pathways.

### 3. Update the SIRS respiratory-rate threshold

- Change the respiratory-rate SIRS criterion from strict `>20` to inclusive
  `>=22` breaths/minute.
- Add exact-boundary regression cases proving that `21` is negative and `22`
  is positive.
- Preserve the existing eight-hour validity, most-recent-value aggregation,
  expiration behavior, and approved SIRS episode-duration filter unless a
  separate change is approved.

### 4. Update pulmonary-dysfunction criteria

- Reconcile the pulmonary start, termination, and exclusion rules with clinical
  definition 5.
- Version 5 lists the following positive evidence:
  - Tier 1: current mechanical-ventilation evidence and P/F ratio `<100`.
  - Tier 2: daytime BiPAP/CPAP and NPPV/NIV evidence and P/F ratio `<200`.
  - Tier 3: configured high-flow oxygen evidence and P/F ratio `<300`.
- Version 5 retains nasal cannula, simple face mask, room air, Vent Off
  Documentation, and `Vent On/Off` values `Standby`/null as termination
  evidence.
- Version 5 retains the exclusions for ventilator dependence (`Z99.11`),
  tracheostomy status (`Z93.0`), and `$ Home Vent Used`.
- Confirm whether the Tier 4 non-rebreather pathway from definition 4 is
  intentionally removed.
- Preserve source-event provenance, deterministic same-instant transition
  handling, the encounter-wide exclusions, and auditable unknown-value
  monitoring.
- Add focused start/termination/exclusion and exact P/F-boundary tests once the
  conflicts listed below are resolved.

### 5. Require organ dysfunction to start inside the infection window

- For association with a suspected-infection anchor, require the organ-
  dysfunction episode's **start timestamp** to fall within that anchor's
  inclusive interval `[infect_dt - 48 hours, infect_dt + 48 hours]`.
- Do not qualify an organ episode merely because an episode that started before
  the window remains active and overlaps the window.
- Keep the original organ-episode start and end timestamps in the association
  evidence.
- Add boundary tests for starts exactly at `-48 hours` and `+48 hours`, just
  outside both boundaries, an episode starting before but overlapping the
  window, and multiple episodes of the same organ type.
- Review downstream Sepsis 2 and all Sepsis 3 pathways that consume Sepsis 2 so
  they use the corrected association semantics.

### 6. Create all eligible suspected-infection associations and anchors

- For antibiotic + blood-culture and lactate + blood-culture logic, retain
  every eligible association within the criterion's configured time window;
  do not reduce qualifying evidence to only the earliest event or earliest
  association.
- Each qualifying antibiotic administration, blood-culture order, and lactate
  order/result identified by an eligible association must create its own
  suspected-infection anchor and its own inclusive `-48 hour/+48 hour` window.
- Keep each anchor independent even when windows overlap or reuse a partner
  event.
- Preserve the criterion type, anchor event type, anchor timestamp, partner
  event identifiers/timestamps, criterion-completion timestamp, and stable
  source IDs so every association can be reconstructed.
- Avoid accidental row loss or unintentional deduplication when one event has
  several eligible partners. Conversely, deduplicate only exact repeated source
  associations under an explicitly defined key.
- Add small synthetic tests covering one-to-many, many-to-one, many-to-many,
  overlapping-window, same-timestamp, and exact-boundary associations.
- For the two-culture + lactate criterion, retain and test the requirement for
  two distinct qualifying blood-culture orders within six hours of the lactate
  event.

## Clarifications required before implementation is considered review-ready

1. Which source `Type`, `Event_Grouper`, `Event_Name`, and value column encode
   `Indication of Use`, and which event timestamp becomes its infection anchor?
2. Is the Suspected Infection flowsheet pathway intentionally marked obsolete
   but still classification-active, or should it be removed?
3. Are the three Sepsis 3 lines independent OR pathways? Does the vasopressor
   pathway still require association with suspected infection, as the current
   implementation does?
   - **Answered 2026-12-12:** yes. Suspected infection is the core prerequisite
     for Sepsis 1, Sepsis 2, and every Sepsis 3 pathway. The three Sepsis 3
     pathways are independent OR pathways associated with a specific
     suspected-infection anchor. The vasopressor pathway requires suspected
     infection but does not require Sepsis 2.
4. For Sepsis 3, does lactate `>2` no longer need simultaneous/occurrence-only
   hypotension, with hypotension + Sepsis 2 now a separate pathway?
   - **Answered 2026-12-12:** yes. Split the current combined pathway into
     (1) Sepsis 2 + hypotension and (2) Sepsis 2 + lactate `>2`. Neither
     pathway requires the other pathway's shock evidence.
5. Does any positive administered dose of the five listed vasopressors qualify,
   including dopamine, and do the current order/administration-link and missing-
   order fallback rules remain unchanged?
6. How are `daytime hours` defined for BiPAP and CPAP, and does the qualifier
   apply to both values but not NPPV/NIV?
   - **Answered 2026-12-12:** daytime is `08:00 <= Event_DateTime < 20:00`.
     BiPAP and CPAP documented during daytime qualify immediately. A nighttime
     BiPAP/CPAP start qualifies at `start + 24 hours` when support remains
     uninterrupted through that inclusive 24-hour boundary. NPPV/NIV is not
     time-limited.
7. Does definition 5 intentionally make Tier 3 high-flow and P/F `<300`
   classification-active? This conflicts with the prior approved decision that
   only Tier 1 and Tier 2 evidence starts the single pulmonary state and that
   high-flow terminates it.
   - **Answered 2026-12-12:** the five approved High-Flow values independently
     start pulmonary dysfunction; they do not require P/F `<300` and must be
     removed from termination evidence.
8. Is non-rebreather evidence intentionally removed as a pulmonary tier, and
   should it remain termination evidence under the existing approved logic?
9. Should the algorithm continue to output only one binary pulmonary-
   dysfunction state, or must it now retain/report the qualifying tier?
10. For antibiotic + culture, does every eligible pair create two anchors (one
    at the antibiotic and one at the culture), or does each event anchor only
    once even if it participates in several eligible pairs?
11. For two cultures + lactate, should the two culture orders and lactate create
    three anchors per qualifying set? If more than two cultures qualify, should
    all culture/lactate combinations be retained, or should each source event
    produce one anchor with all partner evidence attached?
12. For the culture/lactate criterion, does “lactate order” remain the required
    anchor/evidence timestamp, or should a lactate result event also qualify?

These questions are intentionally recorded rather than resolved by assumption.

## Clarifications received — 2026-12-12

### All qualifying suspected-infection evidence becomes an anchor

For a completed IV-antibiotic + culture criterion, every distinct qualifying
source event becomes its own downstream infection anchor. Do not reduce the
criterion to the earliest evidence timestamp.

For example, one administered IV antibiotic associated with three qualifying
cultures produces four distinct anchors: one antibiotic anchor and three
culture anchors. It does not produce six anchors by repeating the antibiotic
once per antibiotic/culture pair.

The evidence-association table may still contain six long-form evidence rows:
two evidence rows for each of the three antibiotic/culture associations. This
intentional repetition preserves the exact evidence relationship supporting
each downstream sepsis case. Anchor identity and evidence-association identity
must therefore be represented separately.

For IV-antibiotic evidence, administration confirms that the medication was
actually given, but the linked medication-order timestamp is the anchor
timestamp. Culture eligibility remains evaluated against the administered IV
antibiotic according to the approved 72-hours-before/24-hours-after rule. The
administration timestamp must remain available as confirmation/provenance and
must not replace a linked order timestamp as the anchor.

Still unresolved: when a qualifying IV administration has no linked medication
order timestamp, confirm whether the event is excluded or whether an approved
fallback timestamp may be used. The existing implementation can fall back to
another event timestamp or the administration timestamp; that behavior must
not be retained by assumption.

### Missing medication-order timestamp fallback

The project owner confirmed that an administered qualifying IV antibiotic may
still satisfy the criterion when its linked medication-order timestamp is
missing. In that case, use the administration timestamp as the antibiotic
anchor timestamp. Retain a provenance field that distinguishes the normal
`medication_order` anchor source from the `administration_fallback` source.

### Lactate + culture anchor and evidence grain

The project owner confirmed that the lactate + culture pathway follows the
same all-evidence model. Once one lactate order has at least two distinct
qualifying culture orders within the inclusive six-hour window, the lactate
order and every qualifying culture order become unique infection anchors.

For example, one qualifying lactate order with three qualifying culture orders
produces four unique anchors and six long-form traceability rows: one
lactate/culture association per culture, represented by two evidence rows.
The repeated lactate evidence is deduplicated only when constructing the
downstream anchor table; it remains repeated in the association evidence so
each qualifying relationship can be reconstructed.

## Review checklist for the owner's manual implementation

When review is requested, inspect code/configuration and tests only unless the
owner separately authorizes data or notebook inspection.

- Confirm that clinical thresholds and windows are centralized in configuration
  and have provenance back to clinical definition 5.
- Confirm that all time-window boundaries use the approved inclusive/exclusive
  semantics.
- Confirm that each infection anchor and each many-to-many source association
  has stable, traceable provenance and deterministic keys.
- Confirm that no earliest-only reduction remains in the two paired-event
  suspected-infection criteria.
- Confirm that Sepsis 2 requires organ **start** within the infection window,
  not interval overlap alone.
- Confirm that Sepsis 3 uses the approved pathway composition and that its
  timestamps distinguish earliest evidence from criterion completion.
- Confirm that pulmonary starts, terminations, and exclusions match the
  resolved owner decisions and do not silently inherit contradictory version 4
  behavior.
- Run focused synthetic/unit tests first. Do not inspect patient-level data or
  regenerate clinical artifacts without a separate explicit request.
- Report any changed output grain, multiplicative join risk, broken downstream
  pathway labels, and migration/regeneration requirement.

## Implementation status

- [ ] Requirement clarifications answered and appended to this log.
- [ ] New suspected-infection criterion implemented.
- [x] New Sepsis 3 pathway/composition implemented (2026-12-14).
- [x] SIRS respiratory-rate threshold updated.
- [ ] Pulmonary-dysfunction criteria updated.
- [ ] Organ-start-within-window rule implemented.
- [x] All eligible suspected-infection associations and per-event anchors
      implemented.
- [ ] Focused tests added and passing.
- [ ] Assistant review completed.

## All-evidence suspected-infection implementation — 2026-12-12

Implemented the approved anchor and association grain for the IV-antibiotic +
culture and lactate + culture pathways.

- Every eligible pair receives a deterministic `infection_association_id`.
- Each pair remains represented by two long-form evidence rows.
- `infection_episode_id` now identifies the unique source-event anchor for the
  paired criteria, so repeated evidence is deduplicated only when
  `build_infection_anchors()` constructs the downstream anchor table.
- Anchor IDs prefer the source `Event_ID`; deterministic row-key fallbacks are
  used when a source ID is missing.
- `evidence_event_id` retains the available source ID on each evidence row.
- The antibiotic anchor uses medication-order time when present and the
  administration timestamp only when the linked order timestamp is missing.
- Culture eligibility continues to use the administration-centered inclusive
  72-hours-before/24-hours-after window.
- Lactate/culture eligibility continues to require at least two distinct
  culture orders in the inclusive six-hour window.
- `association_criterion_met_dt` records completion of the specific
  association. `criterion_met_dt` records the earliest completion at which a
  repeated unique anchor became qualified. This prevents different repeated
  rows for one anchor from carrying inconsistent anchor-level state.

Focused synthetic coverage now includes one-to-many antibiotic/culture,
one-to-many lactate/culture, many-to-one antibiotic/culture, many-to-many
lactate/culture, inclusive boundary behavior, distinct-culture cardinality,
and administration fallback behavior.

Validation:

- Suspected-infection plus downstream Sepsis 1/2/3 focused suite: 48 passed.
- Maintained `tests/` suite: 320 passed, 6 unrelated pre-existing/stale
  failures (DataLoader-v2 filename contract, three encounter-exclusion
  expectations, Phase 3 run-identity expectation, and SIRS-filter default).
- Root-level `pytest` collection remains blocked by the unrelated legacy
  `main_test.py` import of removed `input_output_config`.
- `git diff --check` and Python compilation passed.

## 2026-12-12 SIRS and pulmonary update

Approved and implemented behavior:

- SIRS respiratory rate is positive at `>=22` breaths/minute; `21` is
  negative and the exact `22` boundary is positive.
- The five requested `O2 Delivery High-Flow` values were verified against the
  Phase 4 source extract with exact spelling. None were missing. The grouper
  also contains `Venturi mask` and `Venturi mask system`, which were not added
  because they were outside the approved value list.
- The five approved High-Flow values now independently start pulmonary
  dysfunction and no longer terminate it.
- BiPAP and CPAP start pulmonary dysfunction immediately only from 08:00
  through 19:59:59.999999 using the stored local/naive event timestamp.
- A BiPAP/CPAP event beginning from 20:00 through 07:59:59.999999 creates a
  pulmonary start at the original event time plus 24 hours when no pulmonary
  termination occurs before that boundary. A simultaneous termination retains
  both evidence types and wins the resulting state. Repeated nighttime
  documentation before termination does not reset the 24-hour clock.
- The delayed transition retains the original nighttime source event ID and a
  distinct `bipap_cpap_24h_start` transition label.
- NPPV/NIV, ventilator, and mechanical-ventilator starts remain independent of
  time of day.

Focused validation: 39 SIRS and pulmonary tests passed, including exact 08:00,
20:00, respiratory-rate 22, and 24-hour boundaries, termination before the
24-hour boundary, and simultaneous termination at the boundary. The maintained
`tests/` suite completed with 325 passes and the same six unrelated existing
failures documented above.

## 2026-12-12 session close handoff

Completed this session:

- Changed SIRS respiratory-rate evidence to inclusive `>=22`.
- Made the five verified High-Flow values independent pulmonary starts and
  removed them from pulmonary termination evidence.
- Added daytime BiPAP/CPAP starts (`08:00 <= time < 20:00`) and delayed starts
  for uninterrupted nighttime support at the inclusive 24-hour boundary.
- Preserved source-event provenance and simultaneous-transition precedence.

Approved but not yet implemented:

- Replace the current two-pathway Sepsis 3 composition with three independent,
  suspected-infection-anchored OR pathways:
  1. Sepsis 2 + hypotension.
  2. Sepsis 2 + lactate `>2`.
  3. Qualifying administered vasopressor, without requiring Sepsis 2.
- Split the existing combined hypotension+lactate+Sepsis 2 association, update
  pathway labels and downstream pathway analyses, and replace the global
  Sepsis-3-is-a-subset-of-Sepsis-2 validation with pathway-aware validation.
- Preserve the inclusive infection-anchor `-48/+48 hour` windows and all
  pathway-specific evidence IDs and timestamps.

## 2026-12-14 three-pathway Sepsis 3 implementation

The owner authorized implementation after reviewing the old/new diagrams and
clarified an additional restriction: Pathway 2 must use Sepsis 2 established by
an organ other than cardiovascular dysfunction. Lactate >2 already establishes
cardiovascular Sepsis 2 and cannot alone establish Sepsis 3.

Implemented independent OR pathways, each requiring a suspected-infection anchor:

1. `hypotension_sepsis2`: Sepsis 2 plus retained hypotension, without requiring lactate.
2. `lactate_noncardiovascular_sepsis2`: Sepsis 2 with pulmonary, renal,
   hepatic, coagulation, or neurological evidence plus lactate >2.
3. `infection_vasopressor`: qualifying administered vasopressor, without
   requiring Sepsis 2.

Preserved inclusive +/-48-hour anchor windows, occurrence-based association,
the existing Sepsis 2 episode selection, and source evidence columns. Pathway 2
checks the selected organ types on the same anchor/organ association. Repeated
elevated lactates cannot substitute for a non-cardiovascular organ.

Added a pathway-aware versioned-run validation gate. The older global subset
validator remains available for legacy callers but is not used by the active
pipeline. Analysis tables and figures distinguish seven nonempty pathway
combinations plus neither. Historical two-pathway analysis inputs require
regeneration; they are not silently reinterpreted as new criteria.

Lowercased the owner's three-pathway algorithm label to satisfy existing
validation. Dataset version remains manually maintained as requested.
Preserved the owner's other entry-point and data-path edits.

Validation: 345 tests passed, with the same six previously documented failures
(loader filename contract, three encounter-exclusion expectations, stale run
identity expectation, and SIRS filter default). Focused clinical checks passed,
including all five non-cardiovascular organs, cardiovascular-only rejection,
missing organ types, repeated lactates, independent pathway boundaries,
infection-anchor linkage, vasopressor independence, and pathway validation.
Analysis tests cover all eight mutually exclusive pathway combinations.
No patient-data pipeline was run or saved clinical outputs regenerated.

## 2026-12-14 separate antibiotic order and administration anchors

Owner clarification and authorization: use both the linked IV antibiotic order
and each qualifying administration as separate infection anchors, alongside
the culture order. This supersedes the earlier order-preferred/fallback-only
anchor decision above. Pair qualification still uses administration minus
72 hours through plus 24 hours, inclusive; other infection pathways are unchanged.

Implemented in the antibiotic/culture criterion:

- `criterion=iv_dt` now represents only an available medication order;
  `criterion=admin_dt` represents the independent administration anchor.
- Missing order time creates administration and culture rows only. The existing
  `administration_fallback` provenance is retained for missing orders; otherwise
  administration rows carry `medication_administration`.
- Retain distinct administration timestamps under the same source Event_ID
  instead of selecting the earliest dose. Administration identity includes
  the linked source ID and timestamp; exact duplicate rows are collapsed.
  Source IDs are retained in `evidence_event_id`; existing missing-ID row-key
  fallbacks remain in use.
- Association IDs identify administration/culture pairs. Shared order and
  culture anchors deduplicate downstream, including when order and
  administration have the same timestamp. No downstream window logic changed.
- One order, one administration, and three eligible cultures yield nine
  traceability rows and five unique anchors. A pair without an order yields
  two traceability rows.
- Per-association completion and earliest completion per unique anchor remain
  separate from the retrospective anchor timestamp.

Focused validation: 67 suspected-infection and Sepsis 1/2/3 tests passed.
Coverage includes same-time order/admin anchors, repeated doses sharing an
order, duplicate input rows, input-order independence, later-dose-only culture
qualification, missing orders/IDs, shared cultures, and a Sepsis 1 case captured
only by the administration anchor's existing +/-24-hour overlap window.
The lactate/culture tests remain unchanged and pass. `git diff --check` passed.
Patient data was not inspected or processed. Regenerate infection evidence and
downstream classification/analysis artifacts together; historical `iv_dt`
fallback rows must not be mixed with the new evidence grain.

Final full-suite validation: 349 passed, with the same six pre-existing failures
listed above (loader filename contract, three encounter-exclusion expectations,
run-identity expectation, and SIRS filter default). No new failures remain.

## 2026-12-14 shareable encounter outcome export

Owner request: move the notebook's encounter-level outcome CSV into the active
Phase 4 pipeline, adding independent evidence columns for first onset and
maximum severity. Reviewed only notebook code cells, not cached patient outputs.

Clarifications explicitly answered "Yes" before implementation authorization:

1. POA/NPOA uses earliest sepsis onset across all severities. Arrival +48 hours
   is primary, and inpatient-admission-based status is retained separately.
2. Maximum-severity evidence comes from the earliest occurrence of that maximum
   severity, retaining all supporting associations tied at that onset.

Implementation:

- Reuse `df_sepsis_encounters` for maximum severity, earliest-evidence onset,
  and primary categorization; no clinical classification/window logic changes.
- Build one report row per included encounter, including no-sepsis encounters.
  Encounters removed by the upstream approved exclusions remain excluded.
- Keep `EncounterEpicCsn` and `sepsis_categorization` from the notebook's export
  contract; add `sepsis_score`, `sepsis_dt`, `max_severity_dt`, arrival/admission
  timestamps, billed `Sepsis_Category`, `poa_status_arrival_48h`, and
  `poa_status_admission`. Both POA boundaries are inclusive. No-sepsis rows have
  score 0, category `No Sepsis`, and null onset/evidence/POA statuses. Missing
  admission leaves admission-based POA null rather than guessing NPOA.
- Add `first_onset_suspected_infection_criteria`, `first_onset_sepsis_criteria`,
  `max_severity_suspected_infection_criteria`, and `max_severity_sepsis_criteria`.
  First-onset ties across severities are retained; maximum-severity columns
  exclude lower-severity and later maximum-severity associations.
- Include `first_onset_evidence_json` and `max_severity_evidence_json` as JSON
  arrays in CSV cells to preserve each tied infection/clinical association,
  anchor identity, timestamps, and available source evidence without a Cartesian
  product of independent criteria lists. Details reference the saved anchor and
  infection evidence tables. Association details describe evidence supporting
  retrospective onset, not necessarily abnormalities simultaneous at onset.
- For Sepsis 1, attach SIRS component flags/score at its contributing episode
  start from `df_sirs`. An absent exact-time observation is explicitly labeled
  as unavailable; no stale observation or clinical state is inferred.
- Save `sepsis_outcome.csv` and `df_sepsis_outcome.parquet` in the versioned run
  directory, include both in the manifest, and validate CSV round-trip before
  publication. Keep development-mode clinical output saving disabled.
- Require summary severity/onset to agree with associations and require all
  association anchors to exist. Deterministic sorting/deduplication preserves
  all distinct tied evidence while avoiding identical repeated references.

Files: new `src_strategy/events/sepsis/outcome_export.py`, package exports,
`main_strategy_phase4.py`, and `tests/test_sepsis_outcome_export.py`.
Initial synthetic tests cover independent first/max onset, tied shock pathways,
ties across severities, inclusive primary/admission POA boundaries, missing
admission, no-sepsis/empty cohorts, duplicate/input-order independence, missing
anchors, inconsistent summaries, and JSON/CSV round-trip. Notebook unchanged;
no patient-data pipeline was run. Reports remain sensitive encounter-level
artifacts and should be shared only through approved channels.

Final validation: 352 tests passed; the same six pre-existing failures remain
(loader filename contract, three encounter-exclusion tests, run-identity
expectation, SIRS filter default). All new export tests passed. Python
compilation and `git diff --check` passed. No patient outputs generated.

## 2026-12-14 memory-bounded temporal joins

The Phase 5 versioned run was killed after reaching about 246 GiB resident
memory. Code review found several encounter-only many-to-many joins that
created all within-encounter pairs and filtered by time afterward. The owner
authorized behavior-preserving optimization after reviewing the affected joins
and the parity-testing plan.

Implemented a shared DuckDB temporal hash join that keeps encounter equality
and range predicates inside the join plan. It rejects ambiguous overlapping
payload columns and restores source Polars dtypes, including empty Null-typed
pathways. Replaced join-then-filter patterns for organ episode evidence,
Sepsis 1 SIRS overlap, Sepsis 2 organ overlap, all three Sepsis 3 pathways,
P/F PaO2-FiO2 pairing, and the currently inactive septic-shock interval
episode adapter. Clinical boundary semantics are unchanged: episode overlap is
half-open while shock point windows and the two-hour P/F boundary are inclusive.

Pulmonary segment construction now accepts the already-built state timeline,
avoiding a duplicate reconstruction in `main_strategy_phase4.py`. Outcome
export now validates summaries and anchor references using narrow keys, selects
first-onset and earliest-maximum-severity ties, and only then joins detailed
evidence and serializes JSON. All distinct selected evidence remains retained.
The active script also releases persisted preparation-only frames immediately
after their final consumer (`df_all`, backbone, organ input, collision-free
events, and the base aggregate), reducing simultaneous references to large
tables without changing any saved output.

Validation used synthetic data only. New temporal-join tests compare optimized
output exactly with legacy join/filter results at lower, upper, inside, and
outside boundaries; they also cover empty-schema preservation and ambiguous
columns. Existing focused tests cover evidence provenance, first-per-organ
selection, three shock pathways, P/F nearest/tie rules, pulmonary state reuse,
and outcome ties. Focused optimization suite: 87 passed. Full suite: 355 passed
with the same six pre-existing failures. `git diff --check` passed. The patient
pipeline was not rerun, so full-cohort peak-memory reduction is not yet measured.

During editing, the project filesystem intermittently returned ENOSPC for
larger patch writes even though filesystem-level capacity appeared available.
Two affected tracked files were immediately restored byte-for-byte from HEAD in
small patch chunks before their intended edits were reapplied. Tests were run
with bytecode/cache writes disabled and temporary test files under `/tmp`.

## 2026-12-15 Sepsis 3 association OOM and approved redesign

The manual Phase 5 run was confirmed by the Linux kernel log to have been
terminated by the global OOM killer while writing
`df_sepsis3_associations.parquet`. The killed Python process had
`anon-rss:256140336kB` (approximately 256.1 GB / 244.3 GiB). The partial
11.63-GB file has no closing Parquet footer and is unusable; the bundle
correctly remains `.incomplete` because publication/finalization was never
reached.

Aggregate, identifier-free inspection found 1,271,337 infection anchors and
1,243,621 qualifying vasopressor points. Pairing every anchor with every
vasopressor administration in the same encounter and inclusive +/-48-hour
window produces 65,880,437 Pathway 3 pairs. These are evidence combinations,
not distinct Sepsis 3 cases, and the wide association schema repeats both
sides' payload across those combinations.

Owner approval: redesign Pathway 3 at one classification row per infection
anchor. Continue evaluating every infection anchor and retain every qualifying
vasopressor administration in its independent evidence table. For each
positive anchor, retain the earliest qualifying vasopressor that completes the
criterion, its shock-point ID, administration time, anchor ID, and pathway,
using deterministic tie-breaking. Preserve full raw evidence separately rather
than materializing all possible anchor-event pairs. Before implementation,
validate encounter flags and earliest onset against a count/existence-based
oracle and add row-grain, window-boundary, provenance, tie, and memory/cardinality
regression tests.

This approval resolves the output-grain question as one Pathway 3 result per
infection anchor, not one per suspected-infection episode. Approval of the
design was not treated as separate authorization to implement it.

Implementation was explicitly authorized on 2026-12-15. Pathway 3 now builds
a combined, time-sorted anchor/vasopressor query table and uses an inclusive
fixed rolling window per encounter. It selects the earliest qualifying
administration per infection anchor, breaking equal-administration ties by the
lowest shock-point ID. The independent vasopressor evidence table remains
unchanged and continues to retain every qualifying event.

To avoid silently changing downstream onset or POA results, each reduced row
also retains the minimum earliest-evidence timestamp and minimum
criterion-completion timestamp across all qualifying vasopressors. A separate
`vasopressor_earliest_evidence_shock_point_id` identifies the event producing
the former when it differs from the selected earliest administration. Runtime
validation requires no more than one vasopressor Pathway 3 association per
infection anchor and non-null selected/earliest-evidence shock-point IDs.

An initial DuckDB grouped range-join implementation was rejected during
full-cohort validation because its internal join state still exhausted the
interactive environment at about 20 GB. The rolling implementation completed
the same read-only full-cohort check in about 3.2 seconds with a measured peak
RSS of 18,991,372 kB (about 18.1 GiB), no swap, and no output writes. It reduced
65,880,437 qualifying pairs to 511,824 rows for 511,824 positive infection
anchors. Synthetic regression tests compare timestamp minima against the old
all-pairs oracle and cover inclusive boundaries, deterministic ties, provenance,
one-row-per-anchor validation, and all three pathways.

Validation: 37 focused tests passed; the complete `tests/` suite had 358
passes and the same six documented unrelated failures. Python compilation and
`git diff --check` passed. The entire patient pipeline was not rerun, and the
existing `.incomplete` bundle was not modified.

## 2026-12-15 determining-evidence outcome export correction

The completed rerun produced a 15.54-GB `sepsis_outcome.csv` despite having the
correct grain of 15,040 rows for 15,040 encounters. Aggregate-only inspection
showed that `first_onset_evidence_json` and `max_severity_evidence_json`
contained 2.63 GB and 2.82 GB of unescaped JSON respectively, with one cell as
large as 163 MB. CSV quote escaping expanded these payloads further. The cause
was the prior approved implementation retaining every distinct association
tied at the first/max onset timestamp; the owner clarified that the intended
output is the single association that determined each onset, not all timestamp
ties.

Implementation now selects one first-onset association and one earliest
maximum-severity association per encounter. Candidates must match the relevant
onset timestamp and are ordered by earliest criterion-completion time, lowest
infection-anchor ID, lowest clinical-evidence identifier, and severity as a
final deterministic fallback. Sepsis 1 completion uses the later of infection
criterion completion and SIRS episode start; Sepsis 2 uses the later of
infection criterion completion and organ-episode start; Sepsis 3 uses its
explicit criterion-completion timestamp. Selection occurs before SIRS detail
attachment and JSON encoding, so every positive encounter has exactly one JSON
object in each evidence array. Independent association Parquets remain the
complete audit trail.

Synthetic tests now cover one-object first/max payloads, different
criterion-completion times, exact completion ties resolved by anchor/evidence
ID, input-order and duplicate independence, CSV round-trip, negative/empty
cohorts, missing anchors, and inconsistent summaries. Focused tests: 32 passed.
Complete `tests/` suite: 359 passed with the same six documented unrelated
failures. Compilation and `git diff --check` passed. Patient outputs were not
rewritten and the pipeline was not rerun for this correction.
