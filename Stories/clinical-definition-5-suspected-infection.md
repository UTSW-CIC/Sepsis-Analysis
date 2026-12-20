Title: Enhance Clinical Definition 5 suspected-infection classification

Description: As a clinical billing reviewer, I want suspected infection identified from the approved Clinical Definition 5 evidence and IV-antibiotic rules, so that every infection anchor is clinically relevant, complete, and traceable to its source association.

Acceptance criteria:
- The antibiotic-plus-culture pathway considers only the approved IV-antibiotic groupers and excludes the general `Antibiotics` and `Sepsis Antibiotics Ordered Event` groupers.
- An `Indication of Use` event qualifies as suspected infection when its value is `Empiric Therapy` or `Culture-Driven Therapy`.
- Each qualifying Indication of Use event uses its event timestamp as both the infection anchor and criterion-completion timestamp.
- Every eligible IV-antibiotic/culture and lactate/culture association is retained instead of reducing the evidence to the earliest association.
- Antibiotic orders and qualifying administrations create separate infection anchors, while shared order and culture anchors are deduplicated downstream.
- A qualifying antibiotic administration without a linked order timestamp remains an administration anchor with explicit fallback provenance.
- The lactate/culture pathway requires at least two distinct qualifying culture orders within the inclusive six-hour window.
- Each source-event anchor and evidence association has a deterministic identifier and retains its criterion, event identifier, timestamps, and completion time.
- Exact duplicate evidence is removed without losing valid one-to-many, many-to-one, or many-to-many associations.
- Focused tests cover qualifying values, grouper restrictions, missing order times, repeated administrations, shared cultures, cardinality, deterministic ordering, and exact time-window boundaries.

Story hours: 26

title: Restrict antibiotic evidence to approved IV groupers

Description: Update suspected-infection configuration to retain the five approved IV-antibiotic groupers and remove non-IV antibiotic groupers from qualification.

working hours: 2

Priority: 1

title: Add the Indication of Use criterion

Description: Register and implement the new direct-event criterion for Empiric Therapy and Culture-Driven Therapy with auditable anchor and completion timestamps.

working hours: 3

Priority: 1

title: Retain all qualifying paired-event associations

Description: Preserve every eligible antibiotic/culture and lactate/culture relationship with deterministic association identifiers and long-form evidence provenance.

working hours: 7

Priority: 1

title: Create independent source-event infection anchors

Description: Create unique downstream anchors for qualifying orders, administrations, cultures, and lactate orders while deduplicating only repeated representations of the same source anchor.

working hours: 5

Priority: 1

title: Integrate the expanded evidence grain

Description: Update the active suspected-infection pipeline and downstream Sepsis consumers to use the expanded association and anchor contracts without losing traceability.

working hours: 3

Priority: 1

title: Validate suspected-infection criteria and provenance

Description: Add synthetic boundary, cardinality, duplicate, missing-identifier, fallback, and input-order regression tests for the updated criteria and evidence grain.

working hours: 6

Priority: 2
