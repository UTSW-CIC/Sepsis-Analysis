Title: Implement approved Clinical Definition 5 classification updates

Description: As a clinical billing reviewer, I want the approved Clinical Definition 5 SIRS, pulmonary-dysfunction, and Sepsis 3 rules applied consistently, so that calculated severity reflects the revised clinical criteria and retains pathway-specific evidence.

Acceptance criteria:
- Respiratory rate contributes to SIRS at `>=22` breaths per minute; 21 is negative and 22 is positive.
- The five approved high-flow oxygen values independently start pulmonary dysfunction and no longer act as termination evidence.
- BiPAP and CPAP documented from 08:00 through 19:59:59.999999 start pulmonary dysfunction immediately.
- A nighttime BiPAP/CPAP event starts pulmonary dysfunction after 24 uninterrupted hours; termination before or at the boundary prevents or supersedes the delayed start according to the approved transition precedence.
- NPPV/NIV, ventilator, and mechanical-ventilator starts remain independent of time of day.
- Sepsis 3 uses three independent pathways, and every pathway remains associated with a specific suspected-infection anchor inside its inclusive plus/minus 48-hour window.
- The hypotension pathway requires Sepsis 2 plus qualifying hypotension and does not require elevated lactate.
- The lactate pathway requires lactate greater than 2 plus Sepsis 2 established by a non-cardiovascular organ; cardiovascular dysfunction alone cannot establish this pathway.
- The vasopressor pathway requires a qualifying administration and suspected infection but does not require Sepsis 2.
- Every Sepsis 3 association retains its pathway, infection anchor, contributing clinical evidence, retrospective onset, and criterion-completion timestamp.
- Run validation and aggregate analysis recognize all mutually exclusive combinations of the three Sepsis 3 pathways.
- Focused tests cover clinical thresholds, time boundaries, pulmonary transition precedence, all five non-cardiovascular organs, cardiovascular-only rejection, pathway independence, and infection-anchor linkage.

Story hours: 32

title: Update the SIRS respiratory-rate criterion

Description: Change the respiratory-rate threshold to inclusive 22 breaths per minute while preserving the existing validity, aggregation, and episode-filter behavior.

working hours: 3

Priority: 1

title: Update high-flow pulmonary starts

Description: Configure the five approved high-flow oxygen values as independent pulmonary starts and remove them from pulmonary termination evidence.

working hours: 4

Priority: 1

title: Implement time-dependent BiPAP and CPAP transitions

Description: Add immediate daytime starts and delayed nighttime starts after 24 uninterrupted hours while preserving source provenance and termination-wins behavior.

working hours: 6

Priority: 1

title: Implement the three Sepsis 3 pathways

Description: Separate hypotension plus Sepsis 2, lactate plus non-cardiovascular Sepsis 2, and infection plus vasopressor into independent, infection-anchored pathways.

working hours: 8

Priority: 1

title: Update validation and downstream pathway analysis

Description: Replace the active global Sepsis-3-subset rule with pathway-aware validation and update aggregate analysis to distinguish all pathway combinations.

working hours: 4

Priority: 2

title: Add Clinical Definition 5 regression coverage

Description: Test exact SIRS and pulmonary boundaries, delayed transitions, clinical exclusions, organ restrictions, pathway independence, provenance, and output invariants.

working hours: 7

Priority: 2
