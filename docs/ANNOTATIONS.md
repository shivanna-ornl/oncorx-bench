# Annotation guide

[Regimen events](../regimen_events.py) render literal names, identifiers and attributes from the same treatment event. Each identifier must match a release-unique terminal acronym and its source components. All 20 supported identifiers resolve to two drugs. Inference covers only unnamed components. Full expansions suppress redundant parenthetical aliases.

[Medication templates](../generate_dataset.py) keep repeated occurrences and separate orders, active therapy and prior use. C4.4 uses ten templates, each rendered five times. Three positive and five control templates enter training. One positive and one control template enter testing. All five test positives are tentative starts. Unconfirmed past use occurs only in training. No other subcategory has positive uncertainty labels.

| Case | Expected behavior | Regression coverage |
| --- | --- | --- |
| Lists and full expansions | The worked example has four literal objects, two historical and two current, with no regimen object. | [List and expansion tests](../tests/test_regimen_events.py) |
| Acronym only or partially expanded | Only missing components use the alias span. An administration statement about one drug does not establish administration of the other. | [Alias and partial expansion tests](../tests/test_regimen_events.py) |
| Repeated drugs | Retain distinct offsets, status and dose for each occurrence. Reject a copied status or dose. | [Occurrence checks](../tests/test_semantic_checks.py) |
| Induction, consolidation and maintenance | Keep equal or unequal counts with their own events. Leave unstated maintenance counts empty. Check intervals and intent locally. | [Cycle tests](../tests/test_regimen_events.py) |
| Dexamethasone taper | The first mention owns the 40, 20 and 10 mg steps even when the preceding treatment was also dexamethasone. | [Taper tests](../tests/test_medication_orders.py) |
| Scheduled, tentative and current starts | Mark definite starts planned, tentative starts planned and uncertain, and current starts current. | [Orders](../tests/test_medication_orders.py) and [uncertainty](../tests/test_semantic_checks.py) |
| Negation, allergy, adverse reactions, holds and stops | Keep each flag local. A conditional hold leaves ongoing therapy current. | [Safety checks](../tests/test_semantic_checks.py) |
| Disease stages | Omit stage when there is no verified scheme. No condition-specific stage mapping is enabled. Reject generic stage labels. | [Stage tests](../tests/test_semantic_checks.py) |

The [semantic checks](../semantic_checks.py) read serialized records using a separate vocabulary and context rules. They cover the English constructions in this benchmark. The [validation report](../output/validation_report.json) records the results.
