Title: Improve clinical pipeline scalability without changing classification

Description: As a data scientist, I want memory-bounded temporal processing and evidence reduction, so that the full encounter cohort can complete without out-of-memory termination while preserving clinical results and auditability.

Acceptance criteria:
- Encounter and temporal range predicates are evaluated inside the join operation instead of materializing every within-encounter pair and filtering afterward.
- Optimized joins preserve source Polars data types, reject ambiguous overlapping payload columns, and support empty input pathways.
- Organ evidence, Sepsis 1, Sepsis 2, all Sepsis 3 pathways, P/F pairing, and shock episode processing use the shared temporal-join behavior where applicable.
- Existing boundary semantics remain unchanged, including half-open episode overlap and inclusive shock and P/F point windows.
- Pulmonary segments reuse the existing state timeline instead of reconstructing it a second time.
- Large preparation-only dataframes are released after their final consumer.
- The Sepsis 3 vasopressor pathway emits no more than one classification association per positive infection anchor.
- Each positive vasopressor-pathway anchor retains the earliest qualifying administration, deterministic shock-point tie-breaking, minimum earliest-evidence time, and minimum criterion-completion time.
- The complete vasopressor evidence table remains available separately so classification reduction does not discard the audit trail.
- Parity tests show that optimized outputs match the prior clinical behavior at lower, upper, inside, and outside time boundaries.
- Full-cohort read-only validation reduces the vasopressor pathway from 65,880,437 qualifying pairs to 511,824 anchor-level rows and completes within available memory.

Story hours: 27

title: Build a shared temporal range join

Description: Implement a DuckDB-backed temporal join with encounter equality, range predicates, schema validation, dtype restoration, and empty-input handling.

working hours: 6

Priority: 1

title: Replace join-then-filter operations

Description: Apply the shared temporal join to organ evidence, Sepsis associations, P/F pairing, and shock processing while preserving each consumer's boundary rules.

working hours: 7

Priority: 1

title: Reduce duplicate state and dataframe retention

Description: Reuse the pulmonary state timeline and release large intermediate frames immediately after their final pipeline consumer.

working hours: 3

Priority: 2

title: Redesign the vasopressor pathway grain

Description: Select one deterministic determining vasopressor association per infection anchor while retaining minimum evidence timestamps and the complete independent event evidence.

working hours: 6

Priority: 1

title: Validate parity, cardinality, and memory use

Description: Add temporal-boundary and old-versus-new parity tests, validate anchor-level cardinality and provenance, and run a read-only full-cohort memory check.

working hours: 5

Priority: 1
