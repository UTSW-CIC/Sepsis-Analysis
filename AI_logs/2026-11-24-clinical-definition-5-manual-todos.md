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
4. For Sepsis 3, does lactate `>2` no longer need simultaneous/occurrence-only
   hypotension, with hypotension + Sepsis 2 now a separate pathway?
5. Does any positive administered dose of the five listed vasopressors qualify,
   including dopamine, and do the current order/administration-link and missing-
   order fallback rules remain unchanged?
6. How are `daytime hours` defined for BiPAP and CPAP, and does the qualifier
   apply to both values but not NPPV/NIV?
7. Does definition 5 intentionally make Tier 3 high-flow and P/F `<300`
   classification-active? This conflicts with the prior approved decision that
   only Tier 1 and Tier 2 evidence starts the single pulmonary state and that
   high-flow terminates it.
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
- [ ] New Sepsis 3 pathway/composition implemented.
- [ ] SIRS respiratory-rate threshold updated.
- [ ] Pulmonary-dysfunction criteria updated.
- [ ] Organ-start-within-window rule implemented.
- [ ] All eligible suspected-infection associations and per-event anchors
      implemented.
- [ ] Focused tests added and passing.
- [ ] Assistant review completed.
