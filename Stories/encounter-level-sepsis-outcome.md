Title: Create and refine the encounter-level sepsis outcome

Description: As a clinical billing reviewer, I want one concise encounter-level outcome with determining evidence for first onset and maximum severity, so that calculated classification can be compared with billing while the complete audit trail remains available in supporting tables.

Acceptance criteria:
- The pipeline publishes one outcome row per included encounter, including encounters classified as `No Sepsis`.
- The outcome includes calculated severity, earliest sepsis onset, earliest maximum-severity occurrence, arrival and admission timestamps, billed category, and calculated category.
- Arrival-plus-48-hours is the primary POA reference and inpatient admission is retained as an independent secondary POA reference; both boundaries are inclusive.
- No-sepsis encounters have severity zero, category `No Sepsis`, null onset and maximum-severity timestamps, and null POA statuses.
- A missing inpatient admission timestamp leaves admission-based POA status null rather than inferring NPOA.
- First-onset evidence and maximum-severity evidence are selected independently.
- Each positive encounter retains exactly one determining association for first onset and one for the earliest occurrence of maximum severity.
- Determining associations are selected by criterion-completion time, infection-anchor identifier, clinical-evidence identifier, and severity as a deterministic final fallback.
- The outcome retains concise suspected-infection and clinical-criteria summaries plus structured JSON evidence for each determining association.
- Complete associations and source evidence remain in independent Parquet tables rather than being duplicated into the encounter CSV.
- `sepsis_outcome.csv` and `df_sepsis_outcome.parquet` are declared, validated, hashed, and published in the versioned clinical run.
- Focused tests cover independent first and maximum evidence, ties, duplicates, input-order independence, both POA boundaries, missing admission, no-sepsis encounters, invalid summaries, missing anchors, and CSV round-trip.

Story hours: 25

title: Define the encounter outcome contract

Description: Specify the one-row-per-encounter fields, first-onset and maximum-severity semantics, both POA references, no-sepsis behavior, and evidence-linkage requirements.

working hours: 3

Priority: 1

title: Build the encounter-level outcome

Description: Combine encounter classification, severity associations, suspected-infection anchors, and approved encounter fields into the CSV and Parquet output schema.

working hours: 6

Priority: 1

title: Attach auditable first-onset and maximum-severity evidence

Description: Add clinical-criteria summaries and structured evidence that preserve infection anchors, source references, timestamps, pathway details, and available SIRS components.

working hours: 5

Priority: 1

title: Select only the determining associations

Description: Replace all tied associations in the encounter export with one deterministic first-onset association and one deterministic earliest maximum-severity association.

working hours: 4

Priority: 1

title: Publish and validate the versioned outputs

Description: Register both files in the clinical manifest, validate uniqueness and CSV round-trip, and require summary and anchor consistency before publication.

working hours: 3

Priority: 1

title: Add outcome-export regression tests

Description: Cover POA boundaries, missing values, no-sepsis and empty cohorts, evidence ties, deterministic selection, duplicates, invalid references, and JSON/CSV serialization.

working hours: 4

Priority: 2
