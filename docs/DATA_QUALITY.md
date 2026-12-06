# Data quality

The [validation report](../output/validation_report.json) covers all 2,000 notes.
The validator checks sample IDs, category counts, field types, character offsets,
drug names and regimen components. It also checks that doses, cycle counts and
other attributes belong to the treatment described. The build fails if a check
finds an error.

The training set contains 1,600 notes and the test set contains 400. Each of
the 20 subcategories follows the same 80/20 split. A source template appears
in at most one split. The same drugs and regimens can appear in both.

## Clinical scope

The notes are synthetic. Clinical reviewers have not independently assessed
each indication, drug combination, dose or schedule. Performance on these
notes does not establish performance on patient records.

The generator uses a subset of the configured dose and frequency pairs. Timed infusions use three drug-specific constraints based on the prescribing information for [pembrolizumab](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=9333c79b-d487-4538-a9f0-71b91a02b287), [nivolumab](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=f570b9c4-6846-4de2-abfa-4d0a4ae4e394) and [docetaxel](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=2992d633-08fa-44f3-b14d-41700f24686b). These constraints do not validate patient-specific dosing.

The generator omits stage. A shared pool of solid-tumor stages would be inappropriate for [acute myeloid leukemia](https://www.cancer.gov/types/leukemia/patient/adult-aml-treatment-pdq) and [graft-versus-host disease](https://www.cancer.gov/types/childhood-cancers/hp-stem-cell-transplant/gvhd).

Only source-backed terminal aliases can produce regimen records. Twenty aliases remain available, all for two-component combinations. The [annotation guide](ANNOTATIONS.md) describes how the generator handles partial lists and uncertainty.
